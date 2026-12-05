"""--no-esp32: the ESP32 hub is Phase 2. The runtime must boot without it, and every command
meant for it is answered and audited as "device not connected", never recorded as done."""

from __future__ import annotations

import dataclasses
import json
import queue
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

from board.actuation.authz import TokenAuthority, serialize_token
from board.io.esp32_link import ESP32Link
from board.runtime import procs
from board.runtime.selftest import BOOT_CHECKS
from common.config import load_all_configs
from common.schemas import make_command, make_event

SECRET = b"test-secret-key-32-bytes-long-00"


def _drain(q: "queue.Queue[Dict[str, Any]]") -> List[Dict[str, Any]]:
    out = []
    while True:
        try:
            out.append(q.get_nowait())
        except queue.Empty:
            return out


def _wait_for(q, pred, timeout_s=3.0):
    got: List[Dict[str, Any]] = []
    end = time.monotonic() + timeout_s
    tick = threading.Event()
    while time.monotonic() < end:
        got += _drain(q)
        if any(pred(e) for e in got):
            return got
        tick.wait(0.02)
    return got


def test_run_io_without_esp32_acks_commands_as_not_connected(monkeypatch):
    def _no_open(self, *a, **k):
        raise AssertionError("ESP32Link must not be created with --no-esp32")

    monkeypatch.setattr(ESP32Link, "__init__", _no_open)
    cfg = load_all_configs("demo", "config")
    auth = TokenAuthority(secret_key=SECRET, default_ttl_s=10.0)
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    io_cmd_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    stop = threading.Event()
    t = threading.Thread(target=procs.run_io, args=(cfg, events_q, io_cmd_q, SECRET, stop, False, False), daemon=True)
    t.start()
    try:
        io_cmd_q.put(make_command("ring", {"state": "idle"}, cmd_id=1))  # brain cleared SAFE-IDLE
        tok = serialize_token(auth.issue_token(plan_id="pln_t", action="lamp", tier=1, current_time=time.time(), ttl_s=10.0))
        io_cmd_q.put(make_command("lamp", {"on": True}, cmd_id=7, token=tok))
        out = _wait_for(events_q, lambda e: e["type"] == "io_ack")
        out += _wait_for(events_q, lambda e: e["type"] == "heartbeat", timeout_s=2.0)
    finally:
        stop.set()
        t.join(timeout=3.0)
    acks = [e["data"] for e in out if e["type"] == "io_ack"]
    assert acks == [{"cmd": "lamp", "ok": False, "cmd_id": 7, "err": "device not connected"}]
    assert "heartbeat" in [e["type"] for e in out]
    assert "fault" not in [e["type"] for e in out]


def _fast_cfg():
    cfg = load_all_configs("demo", "config")
    timings = dataclasses.replace(cfg.policy.timings, T_BOOT_STABLE=0.1, DEAD_AFTER_S=5.0, HEARTBEAT_S=0.1)
    return dataclasses.replace(cfg, policy=dataclasses.replace(cfg.policy, timings=timings))


def test_brain_boots_without_esp32_pong_and_audits_undelivered_commands(tmp_path: Path):
    cfg = _fast_cfg()
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    audio_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    io_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    stop = threading.Event()
    watched = ["p_io", "p_audio"]
    t = threading.Thread(
        target=procs.run_brain,
        args=(cfg, events_q, audio_q, io_q, queue.Queue(), SECRET, stop, watched, str(tmp_path), False),
        daemon=True,
    )
    t.start()
    io_cmds: List[Dict[str, Any]] = []
    try:
        for check, proc in BOOT_CHECKS.items():
            if check != "esp32_pong":
                events_q.put(make_event("self_test", {"proc": proc, "check": check, "ok": True, "detail": ""},
                                        source=proc, seq=0))
        end = time.monotonic() + 1.5
        tick = threading.Event()
        while time.monotonic() < end:
            for p in watched:
                events_q.put(make_event("heartbeat", {"proc": p, "loop_hz": 20.0}, source=p, seq=1))
            io_cmds += _drain(io_q)
            tick.wait(0.05)
        events_q.put(make_event("io_ack", {"cmd": "lamp", "ok": False, "cmd_id": 3, "err": "device not connected"},
                                source="p_io", seq=2))
        tick.wait(0.3)
    finally:
        stop.set()
        t.join(timeout=3.0)
    rings = [c["data"]["state"] for c in io_cmds if c["type"] == "ring"]
    assert "idle" in rings, "boot SAFE-IDLE must clear without esp32_pong when --no-esp32"
    rows = [json.loads(line) for f in tmp_path.glob("audit_*.jsonl") for line in f.read_text().splitlines() if line]
    assert {"event": "boot_check_skipped", "check": "esp32_pong"}.items() <= next(
        r for r in rows if r.get("event") == "boot_check_skipped").items()
    nx = [r for r in rows if r.get("event") == "io_not_executed"]
    assert nx and nx[0]["result"] == "device not connected" and nx[0]["cmd"] == "lamp"


def _adapter(tmp_path, esp32_connected):
    from board.audit.log import AuditLogger
    from board.brain.adapter import BrainAdapter

    cfg = load_all_configs("demo", "config")
    clock = {"t": 1000.0}
    audio_q: "queue.Queue" = queue.Queue()
    io_q: "queue.Queue" = queue.Queue()
    audit = AuditLogger(str(tmp_path / "audit.jsonl"))
    adapter = BrainAdapter(policy_cfg=cfg.policy, zones_cfg=cfg.zones, prompts_cfg=cfg.prompts, audit_logger=audit,
                           token_authority=TokenAuthority(secret_key=SECRET, default_ttl_s=10.0),
                           clock_fn=lambda: clock["t"], wall_clock_fn=lambda: clock["t"] + 1.79e9,
                           audio_cmd_q=audio_q, io_cmd_q=io_q, gesture_cmd_q=queue.Queue(),
                           boot_stable=True, esp32_connected=esp32_connected)
    return adapter, audit, audio_q, io_q


def test_a_device_command_is_never_audited_as_done_before_the_device_answers(tmp_path):
    from board.brain.adapter import SENT_AWAITING_ACK

    for connected in (False, True):
        adapter, audit, audio_q, io_q = _adapter(tmp_path / str(connected), connected)
        adapter.handle_event(make_event("voice_command", {"intent": "lamp", "slots": {"on": True},
                                                          "text": "lights on", "conf": 0.95}, source="p_audio"))
        rows = audit.read_raw_dicts()
        lamp = [r for r in rows if r.get("action") == "lamp_on"]
        assert lamp and lamp[0]["executed"] is False and lamp[0]["result"] == SENT_AWAITING_ACK
        said = [c["data"]["text"] for c in _drain(audio_q) if c["type"] == "say"]
        cid = next(c["cmd_id"] for c in _drain(io_q) if c["type"] == "lamp")
        if not connected:
            # Nothing will happen without the ESP32, so SAHAY must not say it is turning the light on.
            assert said == [adapter.prompts.render("failed")]
            adapter.handle_event(make_event("io_ack", {"cmd": "lamp", "ok": False, "cmd_id": cid,
                                                       "err": "device not connected"}, source="p_io"))
            assert any(r.get("event") == "io_not_executed" for r in audit.read_raw_dicts())
            assert adapter.context.lamp_state is False
        else:
            adapter.handle_event(make_event("io_ack", {"cmd": "lamp", "ok": True, "cmd_id": cid}, source="p_io"))
            assert any(r.get("event") == "io_executed" and r.get("cmd_id") == cid for r in audit.read_raw_dicts())


def test_confirmed_action_without_esp32_never_says_turning_on(tmp_path):
    """Heard on the Jetson after a spoken yes: 'Turning on the light.' then the failure reply."""
    from board.brain.adapter import BrainAdapter

    said: List[str] = []

    class _Context:
        esp32_connected = False

    class _Prompts:
        def render(self, prompt_id, **fields):
            return prompt_id

    class _Brain:
        context, prompts = _Context(), _Prompts()

        def _send_say(self, text, **kwargs):
            said.append(text)

    BrainAdapter._say_device_done(_Brain(), "lamp_on_done", "pln", 1.0)
    assert said == []
    _Brain.context.esp32_connected = True
    BrainAdapter._say_device_done(_Brain(), "lamp_on_done", "pln", 1.0)
    assert said == ["lamp_on_done"]
