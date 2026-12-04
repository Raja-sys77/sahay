"""Start-up of the runtime processes with the engines' real start() methods.

Found on the first Jetson boot (2026-12-04): p_audio died with "AudioSource(mode='shared')
requires audio_q", p_gesture died opening shared memory before p_capture had created it, and
Ctrl+C hung the shutdown. The wiring tests replaced start() and could not see any of these.
Here only the third-party libraries (vosk, mediapipe) are stand-ins.
"""

from __future__ import annotations

import dataclasses
import multiprocessing as mp
import os
import queue
import signal
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import numpy as np

from common.config import load_all_configs
from board.runtime import main as runtime_main
from board.runtime import procs


def _wait_for_event(events_q, match, timeout_s=5.0):
    deadline = time.monotonic() + timeout_s
    seen = []
    while time.monotonic() < deadline:
        try:
            ev = events_q.get(timeout=0.1)
        except queue.Empty:
            continue
        seen.append(ev)
        if match(ev):
            return ev
    raise AssertionError(f"event not seen; got {[(e['type'], e['data']) for e in seen][:10]}")


def test_run_audio_starts_with_the_real_asr_start(monkeypatch, tmp_path):
    class _Rec:
        def __init__(self, *args):
            pass

        def SetWords(self, on):
            pass

        def Reset(self):
            pass

        def FinalResult(self):
            return '{"text": ""}'

    vosk = types.ModuleType("vosk")
    class _Model:
        def __init__(self, path):
            pass

        def vosk_model_find_word(self, word):
            return 1  # every grammar word known; the vocabulary check itself is tested elsewhere

    vosk.Model = _Model
    vosk.KaldiRecognizer = _Rec
    monkeypatch.setitem(sys.modules, "vosk", vosk)

    cfg = load_all_configs("demo", "config")
    audio = dataclasses.replace(cfg.audio, asr=dataclasses.replace(cfg.audio.asr, model=str(tmp_path)))
    cfg = dataclasses.replace(cfg, audio=audio)

    events_q, audio_q, cmd_q, stop = queue.Queue(), queue.Queue(), queue.Queue(), threading.Event()
    t = threading.Thread(target=procs.run_audio, args=(cfg, events_q, audio_q, cmd_q, b"k" * 32, stop), daemon=True)
    t.start()
    try:
        ev = _wait_for_event(
            events_q, lambda e: e["type"] == "self_test" and e["data"]["check"] == "vosk_loaded"
        )
        assert ev["data"]["ok"] is True, ev["data"]["detail"]
    finally:
        stop.set()
        t.join(timeout=3.0)


def test_run_gesture_starts_before_any_camera_frame_exists(monkeypatch, tmp_path):
    class _Options:
        def __init__(self, **kwargs):
            pass

    class _Recognizer:
        @staticmethod
        def create_from_options(options):
            return _Recognizer()

        def close(self):
            pass

    vision = types.ModuleType("mediapipe.tasks.python.vision")
    vision.GestureRecognizerOptions = _Options
    vision.GestureRecognizer = _Recognizer
    vision.RunningMode = types.SimpleNamespace(VIDEO=1)
    python = types.ModuleType("mediapipe.tasks.python")
    python.BaseOptions = _Options
    python.vision = vision
    tasks = types.ModuleType("mediapipe.tasks")
    tasks.python = python
    mediapipe = types.ModuleType("mediapipe")
    mediapipe.tasks = tasks
    for mod in (mediapipe, tasks, python, vision):
        monkeypatch.setitem(sys.modules, mod.__name__, mod)

    model = tmp_path / "gesture_recognizer.task"
    model.write_bytes(b"x")
    cfg = load_all_configs("demo", "config")
    audio = dataclasses.replace(cfg.audio, gesture=dataclasses.replace(cfg.audio.gesture, model=str(model)))
    cfg = dataclasses.replace(cfg, audio=audio)

    events_q, cmd_q, stop = queue.Queue(), queue.Queue(), threading.Event()
    t = threading.Thread(
        target=procs.run_gesture,
        args=(cfg, events_q, cmd_q, b"k" * 32, stop, f"sahay_absent_{os.getpid()}"),
        daemon=True,
    )
    t.start()
    try:
        _wait_for_event(events_q, lambda e: e["type"] == "heartbeat")
        assert t.is_alive()
    finally:
        stop.set()
        t.join(timeout=3.0)


def _idle_until_stopped(ready, stop):
    ready.set()
    while not stop.is_set():
        stop.wait(0.05)


def test_child_ignores_ctrl_c_and_stops_through_the_event():
    ctx = mp.get_context("spawn")
    ready, stop = ctx.Event(), ctx.Event()
    p = ctx.Process(target=runtime_main._child_entry, args=(_idle_until_stopped, (ready, stop)))
    p.start()
    try:
        assert ready.wait(30)
        os.kill(p.pid, signal.SIGINT)
        p.join(timeout=0.5)
        assert p.is_alive(), "SIGINT must not kill a child"
        stop.set()
        p.join(timeout=10)
        assert p.exitcode == 0
    finally:
        if p.is_alive():
            p.kill()


def _idle_child(*args):
    stop = next(a for a in args if hasattr(a, "is_set"))
    while not stop.is_set():
        stop.wait(0.05)


_LAUNCH = """
import sys
from board.runtime import main as m
from tests import test_runtime_startup as t
for name in ("run_audio", "run_brain", "run_capture", "run_gesture", "run_io", "run_vision"):
    setattr(m, name, t._idle_child)
m.logging.basicConfig(level=20, stream=sys.stdout, format="%(message)s")
sys.exit(m.launch_runtime(profile="demo", lock_path=sys.argv[1]))
"""


def test_ctrl_c_on_the_whole_process_group_shuts_the_runtime_down(tmp_path):
    root = Path(__file__).resolve().parents[1]
    proc = subprocess.Popen(
        [sys.executable, "-u", "-c", _LAUNCH, str(tmp_path / "lock")],
        cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True,
    )
    try:
        for line in proc.stdout:
            if "Spawned p_gesture" in line:
                break
        threading.Event().wait(2.0)  # let the children reach their loops
        os.killpg(proc.pid, signal.SIGINT)
        out, _ = proc.communicate(timeout=20)
        assert proc.returncode == 0, out
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


def test_capture_scales_a_frame_of_another_size(tmp_path):
    import cv2

    from board.capture.service import CaptureService

    image = tmp_path / "big.png"
    cv2.imwrite(str(image), np.zeros((1080, 1920, 3), dtype=np.uint8))
    svc = CaptureService(
        {"frame_mode": "file", "frame_path": str(image), "enable_audio": False,
         "shm_name": f"sahay_test_{os.getpid()}", "camera": {"width": 640, "height": 480}}
    )
    svc.start()
    try:
        svc.step()
        assert svc.frames_written == 1
    finally:
        svc.stop()


def test_asr_refuses_grammar_words_missing_from_the_vosk_model(monkeypatch, tmp_path):
    """Vosk silently drops unknown grammar words, so a wake word like "sahay" could never fire.
    ASREngine.start() must fail loudly instead (p_audio then reports init_failed)."""
    import types

    import pytest

    from board.audio.asr import ASREngine

    class _Model:
        def __init__(self, path):
            pass

        def vosk_model_find_word(self, word):
            return -1 if word == "sahay" else 1

    vosk = types.ModuleType("vosk")
    vosk.Model = _Model
    vosk.KaldiRecognizer = lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not get this far"))
    monkeypatch.setitem(sys.modules, "vosk", vosk)
    asr = ASREngine({"audio": {"asr": {"model": str(tmp_path), "rate": 16000}},
                     "commands": {"wake": ["sahay"], "confirm_yes": ["yes"], "confirm_no": ["no"], "commands": []}},
                    source_mode="none")
    with pytest.raises(RuntimeError, match=r"not in the Vosk model vocabulary.*sahay"):
        asr.start()
