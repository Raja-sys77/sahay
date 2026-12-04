"""Web app: the brain's picture file, the local-only server, its controls and runtime manager."""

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
from board.runtime import operator_inbox
from webapp import server as dashboard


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


def _serve(tmp_path, shm_name="sahay_unused_test", access_key=None):
    feed = dashboard.FrameFeed(shm_name)
    runtime = dashboard.RuntimeManager(tmp_path)
    server = dashboard.make_server(tmp_path, dashboard.ROOT / "config", feed, runtime, port=0, access_key=access_key,
                                   host="127.0.0.1")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, feed, runtime


def _req(server, path, method="GET", body=None, headers=None, read=None):
    host, port = server.server_address
    conn = HTTPConnection(host, port, timeout=5)
    data = None if body is None else json.dumps(body)
    hdrs = {"Content-Type": "application/json", **(headers or {})}
    conn.request(method, path, body=data, headers=hdrs)
    res = conn.getresponse()
    out = res.read(read) if read else res.read()
    conn.close()
    return res.status, out


def test_server_is_loopback_only_and_leaves_the_frame_memory(tmp_path):
    name = f"sahay_dash_{os.getpid()}"
    writer = FrameSharedMemoryWriter(shm_name=name, width=64, height=48)
    writer.write(np.full((48, 64, 3), 200, dtype=np.uint8))
    server, feed, _ = _serve(tmp_path, name)
    try:
        assert server.server_address[0] == "127.0.0.1"
        status, page = _req(server, "/")
        assert status == 200 and server.page_token.encode() in page
        status, body = _req(server, "/api/state")
        assert status == 200 and json.loads(body)["state"]["live"] is False
        assert _req(server, "/api/state", headers={"Host": "attacker.example"})[0] == 403
        asset = next((dashboard.DIST / "assets").glob("*.js")).name
        assert _req(server, f"/assets/{asset}")[0] == 200
        assert _req(server, "/assets/../server.py")[0] == 404
        assert _req(server, "/assets/..%2fserver.py")[0] == 404
        status, body = _req(server, "/api/info")
        assert status == 200 and json.loads(body)["platform"] in ("lab-pc", "jetson")
        status, body = _req(server, "/api/people")
        assert status == 200 and all("embedding" not in json.dumps(p).replace("has_embedding", "") for p in json.loads(body))
        status, body = _req(server, "/api/config")
        assert status == 200 and "Timings" in json.loads(body)
        status, body = _req(server, "/video", read=4000)
        assert status == 200 and b"image/jpeg" in body
        status, body = _req(server, "/api/commands")
        assert "lights on" in json.loads(body)["phrases"]
    finally:
        server.shutdown()
        server.server_close()
        feed.close()
    again = dashboard.FrameFeed(name)
    assert again.read().shape == (48, 64, 3)
    again.close()
    writer.close(unlink=True)


def test_controls_need_the_page_token_and_go_through_the_operator_inbox(tmp_path):
    server, feed, _ = _serve(tmp_path)
    try:
        assert _req(server, "/api/control", "POST", {"action": "stop"})[0] == 403  # no token: cross-site
        tok = {"X-Sahay-Token": server.page_token}
        status, body = _req(server, "/api/control", "POST", {"action": "stop"}, tok)
        assert status == 202 and "not running" in json.loads(body)["note"]
        status, body = _req(server, "/api/control", "POST", {"action": "confirm", "value": "yes"}, tok)
        assert status == 400  # the web app can never answer a Tier 1 prompt
        drained = operator_inbox.drain(tmp_path)
        assert [r["action"] for _, r in drained] == ["stop"]
    finally:
        server.shutdown()
        server.server_close()
        feed.close()


def test_lan_mode_needs_the_access_key(tmp_path):
    server, feed, _ = _serve(tmp_path, access_key="k3y")
    try:
        assert _req(server, "/api/state")[0] == 401
        assert _req(server, "/api/state?key=wrong")[0] == 401
        status, _ = _req(server, "/?key=k3y")
        assert status == 200
        assert _req(server, "/api/state", headers={"Cookie": "sahay_key=k3y"})[0] == 200
    finally:
        server.shutdown()
        server.server_close()
        feed.close()


def test_runtime_manager_checks_options_and_builds_the_command(tmp_path):
    rm = dashboard.RuntimeManager(tmp_path, python="python3")
    opts = rm.check_options({"profile": "demo", "no_esp32": True, "no_lidar": True})
    assert rm.command(opts) == ["python3", "-m", "board.runtime.main", "--profile", "demo", "--no-esp32", "--no-lidar"]
    opts = rm.check_options({"person_backend": "onnxruntime", "loop_file": True, "source": "file", "path": "README.md"})
    assert rm.command(opts)[-5:] == ["--path", "README.md", "--loop-file", "--person-backend", "onnxruntime"]
    for bad in ({"profile": "x"}, {"source": "rtsp"}, {"source": "file", "path": "/etc/passwd"}, {"person_backend": "cuda"},
                {"audio_path": "/etc/hosts"},
                {"source": "file", "path": "../outside.mp4"}):
        try:
            rm.check_options(bad)
        except ValueError:
            continue
        raise AssertionError(f"accepted {bad}")
