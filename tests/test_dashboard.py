"""Live dashboard: the brain's picture file and the local-only viewer."""

from __future__ import annotations

import json
import os
import queue
import threading
import time
from http.client import HTTPConnection

import numpy as np

from common.config import load_all_configs
from common.schemas import make_event
from board.capture.frame_source import FrameSharedMemoryWriter
from board.runtime import procs
from board.runtime.livestate import FILE_NAME
from tools import dashboard


def _wait(predicate, timeout_s=5.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return
        threading.Event().wait(0.05)
    raise AssertionError("condition not reached")


def test_brain_writes_what_it_sees_and_marks_itself_stopped(tmp_path):
    cfg = load_all_configs("demo", "config")
    events_q, stop = queue.Queue(), threading.Event()
    t = threading.Thread(
        target=procs.run_brain,
        args=(cfg, events_q, queue.Queue(), queue.Queue(), queue.Queue(), b"k" * 32, stop,
              ["p_capture"], str(tmp_path), False),
        daemon=True,
    )
    t.start()
    try:
        events_q.put(make_event("person_present", {"count": 1, "boxes": [[1, 2, 3, 4]], "zone": "walkway",
                                                    "conf": [0.9]}, source="t", seq=1))
        _wait(lambda: dashboard.read_state(tmp_path).get("persons") is not None)
        state = dashboard.read_state(tmp_path)
        assert state["live"] is True
        assert state["brain"]["safe_idle"] is True and state["brain"]["safe_idle_cause"] == "booting"
        assert state["persons"]["boxes"] == [[1, 2, 3, 4]]
    finally:
        stop.set()
        t.join(timeout=5)
    state = dashboard.read_state(tmp_path)
    assert state["live"] is False and state["reason"] == "runtime stopped"


def test_old_state_is_not_shown_as_live(tmp_path):
    (tmp_path / FILE_NAME).write_text(json.dumps({"written_at": 100.0, "running": True}))
    assert dashboard.read_state(tmp_path, now=101.0)["live"] is True
    assert dashboard.read_state(tmp_path, now=160.0)["live"] is False


def test_server_is_loopback_only_read_only_and_leaves_the_frame_memory(tmp_path):
    name = f"sahay_dash_{os.getpid()}"
    writer = FrameSharedMemoryWriter(shm_name=name, width=64, height=48)
    writer.write(np.full((48, 64, 3), 200, dtype=np.uint8))
    feed = dashboard.FrameFeed(name)
    server = dashboard.make_server(tmp_path, feed, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        host, port = server.server_address
        assert host == "127.0.0.1"

        def get(path, headers=None, method="GET"):
            conn = HTTPConnection(host, port, timeout=5)
            conn.request(method, path, headers=headers or {})
            res = conn.getresponse()
            body = res.read(4000) if path == "/video" else res.read()
            conn.close()
            return res.status, body

        assert get("/")[0] == 200
        status, body = get("/state")
        assert status == 200 and json.loads(body)["live"] is False
        assert get("/state", {"Host": "attacker.example"})[0] == 403
        assert get("/state", method="POST")[0] == 501
        status, body = get("/video")
        assert status == 200 and b"image/jpeg" in body
    finally:
        server.shutdown()
        server.server_close()
        feed.close()
    again = dashboard.FrameFeed(name)
    assert again.read().shape == (48, 64, 3)
    again.close()
    writer.close(unlink=True)
