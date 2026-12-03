"""board/capture/audio_source.py - Audio capture source (16 kHz mono int16 512-sample chunks)

Implements Stage 3 §11.2:
- mode='shared': reads (ts, bytes) from multiprocessing audio_q
- mode='file': reads PCM WAV files via stdlib wave (no optional dependencies)
- mode='device': lazily opens sounddevice or pyaudio with BOARD_LOCK protection
"""

from __future__ import annotations
import logging
import queue
import time
import wave
from typing import Any, Optional, Tuple
import numpy as np
from board.capture.frame_source import BoardLock, DEFAULT_LOCK_PATH

logger = logging.getLogger("sahay.capture.audio")


class AudioSource:
    """Unified audio reader yielding (int16[chunk_size], ts) tuples."""

    def __init__(
        self,
        mode: str = "shared",
        audio_q: Optional[Any] = None,
        path: Optional[str] = None,
        device: Optional[str | int] = None,
        rate: int = 16000,
        chunk: int = 512,
        timeout_s: float = 0.05,
        lock_path: str = DEFAULT_LOCK_PATH,
        acquire_lock: bool = True,
    ):
        if mode not in ("shared", "device", "file"):
            raise ValueError(f"Unsupported AudioSource mode: '{mode}'")
        self.mode = mode
        self.audio_q = audio_q
        self.path = path
        self.device = device
        self.rate = int(rate)
        self.chunk = int(chunk)
        self.timeout_s = float(timeout_s)
        self.lock_path = lock_path
        self.acquire_lock = acquire_lock

        self._wav: Optional[wave.Wave_read] = None
        self._stream: Any = None
        self._pa: Any = None
        self._lock: Optional[BoardLock] = None
        self._backend: Optional[str] = None

        self._init_source()

    def _init_source(self) -> None:
        if self.mode == "shared":
            if self.audio_q is None:
                raise ValueError("AudioSource(mode='shared') requires audio_q")
            return

        if self.mode == "file":
            if not self.path:
                raise ValueError("AudioSource(mode='file') requires path")
            wf = wave.open(self.path, "rb")
            if wf.getsampwidth() != 2 or wf.getnchannels() != 1:
                # We support mono 16-bit PCM directly; multi-channel downmix handled in read()
                pass
            self._wav = wf
            return

        # mode == "device"
        if self.acquire_lock:
            self._lock = BoardLock(self.lock_path, owner="AudioSource.device")
            self._lock.acquire()

        try:
            import sounddevice as sd
            dev = None if (not self.device or str(self.device).startswith("<")) else self.device
            stream = sd.InputStream(
                samplerate=self.rate,
                channels=1,
                dtype="int16",
                blocksize=self.chunk,
                device=dev,
            )
            stream.start()
            self._stream = stream
            self._backend = "sounddevice"
            return
        except ImportError:
            pass
        except Exception as exc:
            if self._lock:
                self._lock.release()
            raise RuntimeError(f"Failed to open sounddevice input: {exc}") from exc

        try:
            import pyaudio
            pa = pyaudio.PyAudio()
            stream = pa.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=self.rate,
                input=True,
                frames_per_buffer=self.chunk,
            )
            self._pa = pa
            self._stream = stream
            self._backend = "pyaudio"
            return
        except ImportError as exc:
            if self._lock:
                self._lock.release()
            raise RuntimeError("Neither sounddevice nor pyaudio is installed for device audio capture") from exc
        except Exception as exc:
            if self._lock:
                self._lock.release()
            raise RuntimeError(f"Failed to open pyaudio input: {exc}") from exc

    def read(self) -> Tuple[Optional[np.ndarray], float]:
        """Return (samples_int16, ts) or (None, 0.0) if queue empty / EOF."""
        if self.mode == "shared":
            try:
                ts, raw = self.audio_q.get(timeout=self.timeout_s)
            except queue.Empty:
                return None, 0.0
            arr = np.frombuffer(raw, dtype=np.int16).copy()
            return arr, float(ts)

        if self.mode == "file":
            if self._wav is None:
                return None, 0.0
            nch = self._wav.getnchannels()
            sw = self._wav.getsampwidth()
            raw = self._wav.readframes(self.chunk)
            if not raw:
                return None, 0.0
            if sw != 2:
                raise RuntimeError(f"Unsupported WAV sample width {sw} bytes; expected 16-bit PCM")
            samples = np.frombuffer(raw, dtype=np.int16)
            if nch > 1:
                samples = samples.reshape(-1, nch)[:, 0]
            if len(samples) < self.chunk:
                padded = np.zeros(self.chunk, dtype=np.int16)
                padded[: len(samples)] = samples
                samples = padded
            return samples.copy(), time.time()

        # mode == "device"
        if self._backend == "sounddevice":
            data, overflowed = self._stream.read(self.chunk)
            if overflowed:
                logger.warning("Audio input overflow detected")
            return np.asarray(data, dtype=np.int16).reshape(-1).copy(), time.time()
        if self._backend == "pyaudio":
            raw = self._stream.read(self.chunk, exception_on_overflow=False)
            return np.frombuffer(raw, dtype=np.int16).copy(), time.time()
        return None, 0.0

    def close(self) -> None:
        if self._wav is not None:
            try:
                self._wav.close()
            except Exception:
                pass
            self._wav = None
        if self._stream is not None:
            try:
                if self._backend == "sounddevice":
                    self._stream.stop()
                    self._stream.close()
                elif self._backend == "pyaudio":
                    self._stream.stop_stream()
                    self._stream.close()
            except Exception:
                pass
            self._stream = None
        if self._pa is not None:
            try:
                self._pa.terminate()
            except Exception:
                pass
            self._pa = None
        if self._lock is not None:
            self._lock.release()
            self._lock = None

    def __enter__(self) -> "AudioSource":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
