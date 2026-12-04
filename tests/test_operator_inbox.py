"""Web-app requests reach the runtime only through the operator inbox, as ordinary events
that pass the same validation, policy and confirm-before-act path as speech."""

from __future__ import annotations

import dataclasses
import json
import queue
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

import pytest

from board.runtime import operator_inbox as ob
from board.runtime import procs
from board.runtime.selftest import BOOT_CHECKS
from common.config import load_all_configs
from common.schemas import make_event, validate_event

SECRET = b"test-secret-key-32-bytes-long-00"


def test_requests_are_checked_on_submit(tmp_path):
    with pytest.raises(ob.OperatorRequestError):
        ob.submit(tmp_path, {"action": "confirm", "value": "yes"})  # no way to answer a prompt
    with pytest.raises(ob.OperatorRequestError):
        ob.submit(tmp_path, {"action": "command", "text": "x" * 200})
    ob.submit(tmp_path, {"action": "stop"})
    drained = ob.drain(tmp_path)
    assert [r["action"] for _, r in drained] == ["stop"]
    assert ob.drain(tmp_path) == []  # files are removed


def test_command_uses_the_speech_grammar():
    cfg = load_all_configs("demo", "config")
    ev, audit = ob.to_event({"action": "command", "text": "Lights  ON"}, cfg.commands)
    assert ev is not None and validate_event(ev)[0]
    assert ev["type"] == "voice_command" and ev["source"] == "dashboard"
    assert ev["data"]["intent"] == "lamp" and ev["data"]["slots"] == {"on": True}
    assert audit["accepted"] is True
    ev, audit = ob.to_event({"action": "command", "text": "open the door"}, cfg.commands)
    assert ev is None and audit["accepted"] is False


def test_bad_file_is_dropped_not_stuck(tmp_path):
    folder = ob.inbox_dir(tmp_path)
    folder.mkdir(parents=True)
    (folder / "0001.json").write_text("{not json")
    out = ob.drain(tmp_path)
    assert len(out) == 1 and isinstance(out[0][1], str)
    ev, audit = ob.to_event(out[0][1], None)
    assert ev is None and audit["accepted"] is False
    assert list(folder.iterdir()) == []


def _fast_cfg():
    cfg = load_all_configs("demo", "config")
    timings = dataclasses.replace(cfg.policy.timings, T_BOOT_STABLE=0.1, DEAD_AFTER_S=5.0, HEARTBEAT_S=0.1)
    return dataclasses.replace(cfg, policy=dataclasses.replace(cfg.policy, timings=timings))


def _audit(tmp_path: Path) -> List[Dict[str, Any]]:
    return [json.loads(line) for f in tmp_path.glob("audit_*.jsonl") for line in f.read_text().splitlines() if line]


def test_stop_from_the_web_app_puts_the_brain_in_safe_idle(tmp_path):
    cfg = _fast_cfg()
    events_q: "queue.Queue" = queue.Queue()
    io_q: "queue.Queue" = queue.Queue()
    stop = threading.Event()
    watched = ["p_io", "p_audio"]
    t = threading.Thread(target=procs.run_brain,
                         args=(cfg, events_q, queue.Queue(), io_q, queue.Queue(), SECRET, stop, watched, str(tmp_path)),
                         daemon=True)
    t.start()
    rings: List[str] = []
    tick = threading.Event()
    try:
        for check, proc in BOOT_CHECKS.items():
            events_q.put(make_event("self_test", {"proc": proc, "check": check, "ok": True, "detail": ""}, source=proc))
        end = time.monotonic() + 2.5
        stopped = False
        while time.monotonic() < end:
            for p in watched:
                events_q.put(make_event("heartbeat", {"proc": p, "loop_hz": 20.0}, source=p))
            while not io_q.empty():
                c = io_q.get()
                if c["type"] == "ring":
                    rings.append(c["data"]["state"])
            if not stopped and "idle" in rings:
                stopped = True
                ob.submit(tmp_path, {"action": "stop"})
                ob.submit(tmp_path, {"action": "command", "text": "make tea"})
            tick.wait(0.05)
    finally:
        stop.set()
        t.join(timeout=3.0)
    assert "idle" in rings and rings[-1] == "safe_idle", rings
    rows = _audit(tmp_path)
    ops = [r for r in rows if r.get("event") == "operator_request"]
    assert [(r.get("action"), r["accepted"]) for r in ops] == [("stop", True), ("command", False)]
    assert any(r.get("action") == "enter_safe_idle" and r.get("result") == "override_pressed" for r in rows)
