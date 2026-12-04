"""p_gesture counts each camera frame once: re-reading the same shared-memory frame must not
feed the GESTURE_STABLE_N stability filter again (that would accept a thumbs-up seen in fewer
real frames than configured)."""

from __future__ import annotations

import queue
import threading
import time

import numpy as np

from board.actuation.authz import TokenAuthority, serialize_token
from board.runtime import procs
from common.config import load_all_configs
from common.schemas import make_command

SECRET = b"test-secret-key-32-bytes-long-00"


def test_gesture_processes_each_frame_once(monkeypatch):
    seen = []

    class _Gesture:
        def __init__(self, cfg, source_mode=None):
            pass

        def start(self):
            pass

        def set_safe_idle(self, on):
            pass

        def set_enabled(self, on, prompt_start_ts=None):
            pass

        def process(self, frame, ts):
            seen.append(int(frame[0, 0, 0]))
            return []

        def stop(self):
            pass

    class _Shared:
        """Shared-memory reader: the camera publishes frame n every 0.1 s; reads are fast."""

        def __init__(self, mode=None, shm_name=None):
            self.t0 = time.monotonic()

        def read(self):
            n = int((time.monotonic() - self.t0) / 0.1)
            return np.full((4, 4, 3), n % 250, np.uint8), time.time(), n

        def close(self):
            pass

    import board.interaction.gesture_live as gl

    monkeypatch.setattr(gl, "GestureLive", _Gesture)
    monkeypatch.setattr(procs, "FrameSource", _Shared)
    cfg = load_all_configs("demo", "config")
    auth = TokenAuthority(secret_key=SECRET, default_ttl_s=10.0)
    cmd_q: "queue.Queue" = queue.Queue()
    stop = threading.Event()
    t = threading.Thread(target=procs.run_gesture, args=(cfg, queue.Queue(), cmd_q, SECRET, stop), daemon=True)
    t.start()
    cmd_q.put(make_command("ring", {"state": "idle"}, cmd_id=1))
    tok = serialize_token(auth.issue_token(plan_id="p", action="gesture_enable", tier=1, current_time=time.time(), ttl_s=10.0))
    cmd_q.put(make_command("gesture_enable", {"on": True}, cmd_id=2, token=tok))
    threading.Event().wait(1.0)
    stop.set()
    t.join(timeout=3.0)
    assert seen, "gesture never processed a frame"
    assert len(seen) == len(set(seen)), f"same frame processed more than once: {seen}"
