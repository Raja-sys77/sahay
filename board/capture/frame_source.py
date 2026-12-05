"""board/capture/frame_source.py - Lock-free shared-memory and hardware/file frame source

Implements Stage 3 §11.2:
- Shared memory block `sahay_frame` with 64-byte header:
  offset 0: seq (uint64; odd while writing, even when complete)
  offset 8: ts (float64)
  offset 16: width, height, channels (3 x uint32)
  offset 28..63: zero padding
  offset 64+: BGR pixels (width * height * channels bytes)
- Lock-free odd/even seq anti-tear protocol (at most 3 reader retries)
- Lazy cv2 imports so pure-Python/NumPy shared-memory and .npy file modes work everywhere
"""

from __future__ import annotations
import fcntl
import logging
import os
import struct
import threading
import time
import multiprocessing
from multiprocessing import resource_tracker, shared_memory
from typing import Optional, Tuple
import numpy as np

logger = logging.getLogger("sahay.capture.frame")

HEADER_SIZE = 64
DEFAULT_SHM_NAME = "sahay_frame"
# Inside this checkout, so the Stage 3 copy on the board never writes into any other folder.
DEFAULT_LOCK_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "BOARD_LOCK"
)


class BoardLockError(RuntimeError):
    """Raised when BOARD_LOCK cannot be acquired."""
    pass


class BoardLock:
    """Advisory file lock (BOARD_LOCK in the checkout root) against concurrent camera/mic access."""

    def __init__(self, lock_path: str = DEFAULT_LOCK_PATH, owner: str = "standalone"):
        self.lock_path = lock_path
        self.owner = owner
        self._fd: Optional[int] = None

    def acquire(self) -> None:
        parent = os.path.dirname(os.path.abspath(self.lock_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR, 0o664)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            existing = ""
            try:
                existing = os.read(fd, 128).decode("utf-8", errors="ignore").strip()
            except OSError:
                pass
            os.close(fd)
            raise BoardLockError(
                f"BOARD_LOCK ({self.lock_path}) is held by '{existing or 'another process'}'"
            ) from exc
        os.ftruncate(fd, 0)
        os.write(fd, f"{self.owner} pid={os.getpid()} ts={time.time():.3f}\n".encode("utf-8"))
        os.fsync(fd)
        self._fd = fd

    def release(self) -> None:
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None

    def __enter__(self) -> "BoardLock":
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.release()


_RETRY = threading.Event()  # never set: a short pause between read attempts
_OWNED_HERE: set = set()  # segments this process writes


class FrameSharedMemoryWriter:
    """Single-writer lock-free shared-memory frame publisher."""

    def __init__(
        self,
        shm_name: str = DEFAULT_SHM_NAME,
        width: int = 640,
        height: int = 480,
        channels: int = 3,
    ):
        self.shm_name = shm_name
        self.width = int(width)
        self.height = int(height)
        self.channels = int(channels)
        self.frame_bytes = self.width * self.height * self.channels
        self.total_bytes = HEADER_SIZE + self.frame_bytes
        self._seq = 0
        self._shm: Optional[shared_memory.SharedMemory] = None
        self._open_shm()

    def _open_shm(self) -> None:
        _OWNED_HERE.add(self.shm_name)
        try:
            existing = shared_memory.SharedMemory(name=self.shm_name, create=False)
            if existing.size >= self.total_bytes:
                self._shm = existing
            else:
                existing.close()
                existing.unlink()
                self._shm = shared_memory.SharedMemory(
                    name=self.shm_name, create=True, size=self.total_bytes
                )
        except FileNotFoundError:
            self._shm = shared_memory.SharedMemory(
                name=self.shm_name, create=True, size=self.total_bytes
            )
        # Initialize header with seq=0, dims
        assert self._shm is not None
        self._shm.buf[:HEADER_SIZE] = b"\x00" * HEADER_SIZE
        struct.pack_into("<III", self._shm.buf, 16, self.width, self.height, self.channels)

    def write(self, frame: np.ndarray, ts: Optional[float] = None) -> int:
        """Write a BGR frame atomically using odd/even seq anti-tear protocol."""
        if self._shm is None:
            raise RuntimeError("SharedMemory writer is closed")
        arr = np.ascontiguousarray(frame, dtype=np.uint8)
        if arr.ndim != 3:
            raise ValueError(f"Expected HxWxC frame, got shape {arr.shape}")
        h, w, c = arr.shape
        if (w, h, c) != (self.width, self.height, self.channels):
            raise ValueError(
                f"Frame shape {(h, w, c)} does not match shm {(self.height, self.width, self.channels)}"
            )

        stamp = time.time() if ts is None else float(ts)
        buf = self._shm.buf

        odd_seq = self._seq + 1
        even_seq = self._seq + 2

        # 1. Mark odd (write in progress)
        struct.pack_into("<Q", buf, 0, odd_seq)
        # 2. Copy payload and metadata
        buf[HEADER_SIZE : HEADER_SIZE + self.frame_bytes] = arr.tobytes()
        struct.pack_into("<dIII", buf, 8, stamp, w, h, c)
        # 3. Mark even (write complete)
        struct.pack_into("<Q", buf, 0, even_seq)

        self._seq = even_seq
        return even_seq

    def close(self, unlink: bool = True) -> None:
        if self._shm is not None:
            try:
                self._shm.close()
            except OSError:
                pass
            if unlink:
                try:
                    self._shm.unlink()
                except FileNotFoundError:
                    pass
                except OSError:
                    pass
            self._shm = None


class FrameSource:
    """Unified frame reader for 'shared', 'camera', and 'file' modes (§11.2)."""

    def __init__(
        self,
        mode: str = "shared",
        path: Optional[str] = None,
        device: str | int = "/dev/video0",
        width: int = 640,
        height: int = 480,
        fps: int = 30,
        fourcc: str = "MJPG",
        shm_name: str = DEFAULT_SHM_NAME,
        lock_path: str = DEFAULT_LOCK_PATH,
        acquire_lock: bool = True,
        loop: bool = False,
    ):
        if mode not in ("shared", "camera", "file"):
            raise ValueError(f"Unsupported FrameSource mode: '{mode}'")
        self.mode = mode
        self.path = path
        self.device = device
        self.width = int(width)
        self.height = int(height)
        self.fps = int(fps)
        self.fourcc = fourcc
        self.shm_name = shm_name
        self.lock_path = lock_path
        self.acquire_lock = acquire_lock
        self.loop = loop

        self._shm: Optional[shared_memory.SharedMemory] = None
        self._cap: object = None
        self._lock: Optional[BoardLock] = None
        self._file_items: list[str] = []
        self._npy_stack: Optional[np.ndarray] = None
        self._file_idx = 0
        self._seq = 0

        self._init_source()

    def _init_source(self) -> None:
        if self.mode == "shared":
            self._shm = shared_memory.SharedMemory(name=self.shm_name, create=False)
            # Python 3.10 also registers readers with the resource tracker, so a separate program
            # (a tool, the web app) would delete the live segment when it exits. The runtime's own
            # child processes share the writer's tracker and must keep the registration.
            if multiprocessing.parent_process() is None and self.shm_name not in _OWNED_HERE:
                resource_tracker.unregister(self._shm._name, "shared_memory")
            return

        if self.mode == "camera":
            if self.acquire_lock:
                self._lock = BoardLock(self.lock_path, owner="FrameSource.camera")
                self._lock.acquire()
            try:
                import cv2  # lazy import so pure-Python hosts do not fail on import
            except ImportError as exc:
                if self._lock:
                    self._lock.release()
                raise RuntimeError("OpenCV (cv2) is required for FrameSource(mode='camera')") from exc

            cap = cv2.VideoCapture(self.device)
            if not cap.isOpened():
                cap.release()
                if self._lock:
                    self._lock.release()
                raise RuntimeError(f"Failed to open camera device: {self.device}")
            if self.fourcc and len(self.fourcc) == 4:
                cap.set(cv2.VideoCaptureProperties.CAP_PROP_FOURCC if hasattr(cv2, "VideoCaptureProperties") else cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*self.fourcc))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
            cap.set(cv2.CAP_PROP_FPS, self.fps)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            self._cap = cap
            return

        # mode == "file"
        if not self.path or not os.path.exists(self.path):
            raise FileNotFoundError(f"FrameSource file/dir not found: {self.path}")
        if os.path.isdir(self.path):
            exts = (".png", ".jpg", ".jpeg", ".bmp", ".npy")
            self._file_items = sorted(
                os.path.join(self.path, fn)
                for fn in os.listdir(self.path)
                if fn.lower().endswith(exts)
            )
            if not self._file_items:
                raise ValueError(f"No image/npy frames found in directory: {self.path}")
        elif self.path.lower().endswith(".npy"):
            arr = np.load(self.path)
            if arr.ndim == 3:
                arr = arr[np.newaxis, ...]
            self._npy_stack = arr
        else:
            try:
                import cv2
            except ImportError as exc:
                raise RuntimeError("OpenCV (cv2) is required to read video/image files") from exc
            if self.path.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
                self._file_items = [self.path]
            else:
                cap = cv2.VideoCapture(self.path)
                if not cap.isOpened():
                    cap.release()
                    raise RuntimeError(f"Failed to open video file: {self.path}")
                self._cap = cap

    def read(self) -> Tuple[Optional[np.ndarray], float, int]:
        """Return (frame_bgr, ts, seq) or (None, 0.0, 0) if unavailable/EOF."""
        if self.mode == "shared":
            return self._read_shared()
        if self.mode == "camera":
            return self._read_cv2_cap()
        return self._read_file()

    def _read_shared(self) -> Tuple[Optional[np.ndarray], float, int]:
        if self._shm is None:
            return None, 0.0, 0
        buf = self._shm.buf
        # A 1280x720 write takes a few ms: retrying without waiting often gave up mid-write.
        for attempt in range(25):
            if attempt:
                _RETRY.wait(0.001)
            seq1 = struct.unpack_from("<Q", buf, 0)[0]
            if seq1 == 0:
                break
            if (seq1 % 2) != 0:
                continue
            ts, w, h, c = struct.unpack_from("<dIII", buf, 8)
            nbytes = int(w) * int(h) * int(c)
            if nbytes <= 0 or (HEADER_SIZE + nbytes) > self._shm.size:
                continue
            raw = bytes(buf[HEADER_SIZE : HEADER_SIZE + nbytes])
            seq2 = struct.unpack_from("<Q", buf, 0)[0]
            if seq2 != seq1 or (seq2 % 2) != 0:
                continue
            frame = np.frombuffer(raw, dtype=np.uint8).reshape((int(h), int(w), int(c))).copy()
            return frame, float(ts), int(seq2)
        return None, 0.0, 0

    def _read_cv2_cap(self) -> Tuple[Optional[np.ndarray], float, int]:
        if self._cap is None:
            return None, 0.0, 0
        ok, frame = self._cap.read()  # type: ignore[attr-defined]
        if not ok or frame is None:
            if self.mode == "file" and self.loop:
                import cv2
                self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)  # type: ignore[attr-defined]
                ok, frame = self._cap.read()  # type: ignore[attr-defined]
            if not ok or frame is None:
                return None, 0.0, 0
        self._seq += 1
        return frame, time.time(), self._seq

    def _read_file(self) -> Tuple[Optional[np.ndarray], float, int]:
        if self._cap is not None:
            return self._read_cv2_cap()
        if self._npy_stack is not None:
            if self._file_idx >= len(self._npy_stack):
                if not self.loop:
                    return None, 0.0, 0
                self._file_idx = 0
            frame = self._npy_stack[self._file_idx].copy()
            self._file_idx += 1
            self._seq += 1
            return frame, time.time(), self._seq
        if self._file_items:
            if self._file_idx >= len(self._file_items):
                if not self.loop:
                    return None, 0.0, 0
                self._file_idx = 0
            fpath = self._file_items[self._file_idx]
            self._file_idx += 1
            if fpath.lower().endswith(".npy"):
                frame = np.load(fpath)
            else:
                import cv2
                frame = cv2.imread(fpath)
                if frame is None:
                    return None, 0.0, 0
            self._seq += 1
            return frame, time.time(), self._seq
        return None, 0.0, 0

    def close(self) -> None:
        if self._shm is not None:
            try:
                self._shm.close()
            except OSError:
                pass
            self._shm = None
        if self._cap is not None:
            try:
                self._cap.release()  # type: ignore[attr-defined]
            except Exception:
                pass
            self._cap = None
        if self._lock is not None:
            self._lock.release()
            self._lock = None

    def __enter__(self) -> "FrameSource":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
