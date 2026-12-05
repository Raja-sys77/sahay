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


def test_separate_reader_process_does_not_delete_the_frame_buffer():
    """Seen on the Jetson: a one-off script that read camera frames removed /dev/shm/sahay_frame on exit."""
    import subprocess
    import sys
    import uuid
    from multiprocessing import shared_memory

    from board.capture.frame_source import FrameSharedMemoryWriter

    name = f"sahay_test_{uuid.uuid4().hex[:8]}"
    writer = FrameSharedMemoryWriter(shm_name=name, width=8, height=8)
    try:
        code = f"from board.capture.frame_source import FrameSource; FrameSource(mode='shared', shm_name='{name}').close()"
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr
        shared_memory.SharedMemory(name=name, create=False).close()  # still there
    finally:
        writer.close()


def test_frame_read_waits_out_a_write_in_progress():
    """Seen on the Jetson at 1280x720: reads during a write returned no frame."""
    import struct
    import threading
    import uuid

    import numpy as np

    from board.capture.frame_source import FrameSharedMemoryWriter, FrameSource

    name = f"sahay_test_{uuid.uuid4().hex[:8]}"
    writer = FrameSharedMemoryWriter(shm_name=name, width=8, height=8)
    try:
        writer.write(np.zeros((8, 8, 3), dtype=np.uint8))
        reader = FrameSource(mode="shared", shm_name=name)
        buf = writer._shm.buf
        struct.pack_into("<Q", buf, 0, 3)  # odd: write in progress
        threading.Timer(0.005, lambda: struct.pack_into("<Q", buf, 0, 4)).start()
        frame, _ts, seq = reader.read()
        assert frame is not None and seq == 4
        del buf
        reader.close()
    finally:
        writer.close()
