"""board/capture/service.py - Capture process service for SAHAY (p_capture)

Owns camera and microphone devices, publishes latest BGR frame to `sahay_frame`
shared memory, pushes 512-sample int16 audio chunks onto `audio_q` (max 64,
dropping oldest when full), and emits heartbeats / no_frames faults (§9.1-9.3, §11.2).
"""

from __future__ import annotations
import argparse
import logging
import queue
import threading
import time
from typing import Any, Dict, List, Optional
import numpy as np

from common.schemas import make_event
from board.capture.frame_source import (
    DEFAULT_SHM_NAME,
    FrameSharedMemoryWriter,
    FrameSource,
)
from board.capture.audio_source import AudioSource

logger = logging.getLogger("sahay.capture.service")

NO_FRAMES_FAULT_S = 5.0


def push_audio_chunk(audio_q: Any, ts: float, samples: np.ndarray) -> bool:
    """Put (ts, bytes) on bounded audio_q, dropping oldest chunk if full (§9.2)."""
    payload = (float(ts), np.asarray(samples, dtype=np.int16).tobytes())
    try:
        audio_q.put_nowait(payload)
        return True
    except queue.Full:
        try:
            audio_q.get_nowait()
        except queue.Empty:
            pass
        try:
            audio_q.put_nowait(payload)
            return True
        except queue.Full:
            return False


class CaptureService:
    """Modular capture service conforming to §18.3 lifecycle interface."""

    def __init__(self, cfg: Dict[str, Any], audio_q: Optional[Any] = None):
        self.cfg = dict(cfg)
        self.audio_q = audio_q
        self._frame_mode = str(self.cfg.get("frame_mode", "camera"))
        self._frame_path = self.cfg.get("frame_path")
        self._audio_mode = str(self.cfg.get("audio_mode", "device"))
        self._audio_path = self.cfg.get("audio_path")
        self._shm_name = str(self.cfg.get("shm_name", DEFAULT_SHM_NAME))
        self._acquire_lock = bool(self.cfg.get("acquire_lock", False))
        self._enable_audio = bool(self.cfg.get("enable_audio", True))

        cam_cfg = self.cfg.get("camera", {})
        self._width = int(cam_cfg.get("width", 640))
        self._height = int(cam_cfg.get("height", 480))
        self._fps = int(cam_cfg.get("fps", 30))
        self._device = cam_cfg.get("device", "/dev/video0")
        self._fourcc = str(cam_cfg.get("fourcc", "MJPG"))

        aud_cfg = self.cfg.get("audio_in", {})
        self._audio_rate = int(aud_cfg.get("rate", 16000))
        self._audio_chunk = int(aud_cfg.get("chunk", 512))
        self._audio_device = aud_cfg.get("device")

        self._frame_src: Optional[FrameSource] = None
        self._shm_writer: Optional[FrameSharedMemoryWriter] = None
        self._audio_src: Optional[AudioSource] = None
        self._events: List[Dict[str, Any]] = []
        self._seq = 0
        self._last_frame_mono = 0.0
        self._no_frame_fault_sent = False
        self._started = False
        self._resize_logged = False
        self.frames_written = 0

    def start(self) -> None:
        self._shm_writer = FrameSharedMemoryWriter(
            shm_name=self._shm_name,
            width=self._width,
            height=self._height,
            channels=3,
        )
        self._frame_src = FrameSource(
            mode=self._frame_mode,
            path=self._frame_path,
            device=self._device,
            width=self._width,
            height=self._height,
            fps=self._fps,
            fourcc=self._fourcc,
            acquire_lock=self._acquire_lock,
            loop=bool(self.cfg.get("loop_file", False)),
        )
        if self._enable_audio and self.audio_q is not None:
            try:
                self._audio_src = AudioSource(
                    mode=self._audio_mode,
                    audio_q=self.audio_q if self._audio_mode == "shared" else None,
                    path=self._audio_path,
                    device=self._audio_device,
                    rate=self._audio_rate,
                    chunk=self._audio_chunk,
                    acquire_lock=self._acquire_lock,
                )
            except Exception as exc:
                logger.error("AudioSource init failed: %s", exc)
                self._emit_fault("audio_init", str(exc))
                self._audio_src = None
        self._last_frame_mono = time.monotonic()
        self._no_frame_fault_sent = False
        self._audio_error: Optional[BaseException] = None
        self._audio_stop = threading.Event()
        self._audio_thread: Optional[threading.Thread] = None
        if self._audio_src is not None and self.audio_q is not None:
            # The microphone delivers a 512-sample chunk every 32 ms. Reading it in the camera
            # loop (one chunk per frame) lost about half the audio, so it gets its own thread.
            self._audio_thread = threading.Thread(target=self._audio_loop, name="capture-audio", daemon=True)
            self._audio_thread.start()
        self._started = True

    def _audio_loop(self) -> None:
        src, chunk_s = self._audio_src, self._audio_chunk / float(self._audio_rate)
        try:
            while not self._audio_stop.is_set():
                chunk, ts = src.read()
                if chunk is not None:
                    push_audio_chunk(self.audio_q, ts, chunk)
                if src.mode != "device":
                    # file / shared sources return at once: replay them at the real audio rate
                    self._audio_stop.wait(chunk_s)
        except Exception as exc:
            logger.error("microphone read failed: %s", exc)
            self._audio_error = exc

    @property
    def audio_failed(self) -> bool:
        """Audio capture was requested but the microphone source did not open."""
        return self._enable_audio and self.audio_q is not None and self._audio_src is None

    def _emit_fault(self, what: str, detail: str) -> None:
        evt = make_event(
            "fault",
            {"proc": "p_capture", "what": what, "detail": detail},
            source="capture.service",
            seq=self._seq,
        )
        self._seq += 1
        self._events.append(evt)

    def step(self) -> None:
        if not self._started:
            return
        now_mono = time.monotonic()

        if self._frame_src is not None and self._shm_writer is not None:
            frame, ts, _ = self._frame_src.read()
            if frame is not None:
                self._shm_writer.write(self._fit_frame(frame), ts=ts)
                self.frames_written += 1
                self._last_frame_mono = now_mono
                self._no_frame_fault_sent = False
            elif (now_mono - self._last_frame_mono) >= NO_FRAMES_FAULT_S and not self._no_frame_fault_sent:
                self._no_frame_fault_sent = True
                self._emit_fault(
                    "no_frames",
                    f"{now_mono - self._last_frame_mono:.1f} s without a frame",
                )

        if self._audio_error is not None:
            # A dead microphone is a loud failure, never a silent one (p_capture reports and exits).
            raise RuntimeError(f"microphone read failed: {self._audio_error}")

    def _fit_frame(self, frame):
        """Scale a frame to the configured size. A camera may ignore the requested mode."""
        if frame.shape[:2] == (self._height, self._width):
            return frame
        import cv2  # lazy import so pure-Python hosts do not fail on import

        if not self._resize_logged:
            self._resize_logged = True
            logger.warning(
                "frame is %dx%d, scaling to the configured %dx%d",
                frame.shape[1], frame.shape[0], self._width, self._height,
            )
        return cv2.resize(frame, (self._width, self._height), interpolation=cv2.INTER_AREA)

    def events(self) -> List[Dict[str, Any]]:
        out = list(self._events)
        self._events.clear()
        return out

    def stop(self) -> None:
        self._started = False
        audio_stop = getattr(self, "_audio_stop", None)
        if audio_stop is not None:
            audio_stop.set()
        thread = getattr(self, "_audio_thread", None)
        if thread is not None:
            thread.join(timeout=1.0)  # a device read returns within one 32 ms chunk
            self._audio_thread = None
        if self._audio_src is not None:
            self._audio_src.close()
            self._audio_src = None
        if self._frame_src is not None:
            self._frame_src.close()
            self._frame_src = None
        if self._shm_writer is not None:
            self._shm_writer.close(unlink=True)
            self._shm_writer = None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SAHAY Capture Service standalone probe")
    parser.add_argument("--source", choices=["camera", "file"], default="file")
    parser.add_argument("--path", type=str, default=None)
    parser.add_argument("--frames", type=int, default=5)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    svc = CaptureService(
        {
            "frame_mode": args.source,
            "frame_path": args.path,
            "enable_audio": False,
            "acquire_lock": False,
        }
    )
    svc.start()
    wait_ev = threading.Event()
    try:
        for _ in range(args.frames):
            svc.step()
            for ev in svc.events():
                print(ev)
            wait_ev.wait(0.03)
    finally:
        svc.stop()
