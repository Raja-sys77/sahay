"""p_capture: the microphone is read on its own thread at its full rate (31.25 chunks/s at
16 kHz / 512), independent of the camera loop, and a failing microphone is a loud error."""

from __future__ import annotations

import queue
import threading
import time

import numpy as np
import pytest

from board.capture import service as svc_mod
from board.capture.service import CaptureService


class _Frames:
    """Camera stand-in whose read blocks for one frame period (30 fps)."""

    def __init__(self, **kw):
        self._tick = threading.Event()

    def read(self):
        self._tick.wait(1 / 30)
        return np.zeros((480, 640, 3), np.uint8), time.time(), 0

    def close(self):
        pass


class _Mic:
    """Device-mode stand-in: each read blocks for one 512-sample chunk (32 ms), like PortAudio."""

    mode = "device"

    def __init__(self, fail_after=None, **kw):
        self._tick = threading.Event()
        self.reads = 0
        self.fail_after = fail_after

    def read(self):
        self._tick.wait(0.032)
        self.reads += 1
        if self.fail_after is not None and self.reads > self.fail_after:
            raise OSError("device unplugged")
        return np.zeros(512, np.int16), time.time()

    def close(self):
        pass


class _Shm:
    def __init__(self, **kw):
        pass

    def write(self, frame, ts=None):
        pass

    def close(self, unlink=False):
        pass


def _service(monkeypatch, mic):
    monkeypatch.setattr(svc_mod, "FrameSource", _Frames)
    monkeypatch.setattr(svc_mod, "FrameSharedMemoryWriter", _Shm)
    monkeypatch.setattr(svc_mod, "AudioSource", lambda **kw: mic)
    q: "queue.Queue" = queue.Queue(maxsize=1000)
    svc = CaptureService({"enable_audio": True, "audio_mode": "device"}, audio_q=q)
    svc.start()
    return svc, q


def test_microphone_keeps_its_rate_while_the_camera_loop_runs(monkeypatch):
    mic = _Mic()
    svc, q = _service(monkeypatch, mic)
    end = time.monotonic() + 1.5
    try:
        while time.monotonic() < end:
            svc.step()  # camera read blocks ~33 ms per call
    finally:
        svc.stop()
    rate = q.qsize() / 1.5
    assert rate > 25, f"only {rate:.1f} chunks/s reached audio_q (mic gives 31.25)"


def test_a_failing_microphone_makes_capture_fail_loudly(monkeypatch):
    svc, _ = _service(monkeypatch, _Mic(fail_after=2))
    try:
        with pytest.raises(RuntimeError, match="microphone read failed"):
            end = time.monotonic() + 2.0
            while time.monotonic() < end:
                svc.step()
    finally:
        svc.stop()
