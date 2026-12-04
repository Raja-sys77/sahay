"""Boot self-test (spec §9.5 step 4) and loud module init failures.

- The brain leaves the boot SAFE-IDLE only after every self-test check passed.
- A failed check keeps SAFE-IDLE (cause self_test_failed:<check>) and is logged as a boot record.
- A process whose module fails to load emits fault init_failed + a failed self_test and exits
  without heartbeating, so the watchdog declares it dead.
"""

from __future__ import annotations

import dataclasses
import json
import queue
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

import pytest

from common.config import load_all_configs
from common.schemas import make_event, validate_event
from board.runtime import procs
from board.runtime.selftest import BOOT_CHECKS, BootSelfTest

SECRET = b"test-secret-key-32-bytes-long-00"


def _fast_cfg():
    cfg = load_all_configs("demo", "config")
    timings = dataclasses.replace(cfg.policy.timings, T_BOOT_STABLE=0.1, DEAD_AFTER_S=5.0, HEARTBEAT_S=0.1)
    return dataclasses.replace(cfg, policy=dataclasses.replace(cfg.policy, timings=timings))


def _drain(q: "queue.Queue[Dict[str, Any]]") -> List[Dict[str, Any]]:
    out = []
    while True:
        try:
            out.append(q.get_nowait())
        except queue.Empty:
            return out


def _audit(tmp_path: Path) -> List[Dict[str, Any]]:
    rows = []
    for f in tmp_path.glob("audit_*.jsonl"):
        rows += [json.loads(line) for line in f.read_text().splitlines() if line.strip()]
    return rows


def _self_test(check: str, ok: bool, detail: str = "") -> Dict[str, Any]:
    proc = BOOT_CHECKS[check]
    return make_event("self_test", {"proc": proc, "check": check, "ok": ok, "detail": detail}, source=proc, seq=0)


def _run_brain(tmp_path: Path, feed, duration_s: float = 1.6):
    """Run run_brain in a thread, call feed(events_q) every 50 ms.

    Returns (audio commands sent while running, audit rows). Commands sent by the clean shutdown
    (ring idle, §9.6) after stop are left out on purpose."""
    cfg = _fast_cfg()
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    audio_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    io_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    gest_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    stop = threading.Event()
    watched = ["p_io", "p_audio"]
    t = threading.Thread(
        target=procs.run_brain,
        args=(cfg, events_q, audio_q, io_q, gest_q, SECRET, stop, watched, str(tmp_path)),
        daemon=True,
    )
    t.start()
    audio_cmds: List[Dict[str, Any]] = []
    try:
        end = time.monotonic() + duration_s
        tick = threading.Event()
        while time.monotonic() < end:
            for p in watched:
                events_q.put(make_event("heartbeat", {"proc": p, "loop_hz": 20.0}, source=p, seq=1))
            feed(events_q)
            audio_cmds += _drain(audio_q)
            tick.wait(0.05)
    finally:
        stop.set()
        t.join(timeout=3.0)
    return audio_cmds, _audit(tmp_path)


def _rings(cmds: List[Dict[str, Any]]) -> List[str]:
    return [c["data"]["state"] for c in cmds if c["type"] == "ring"]


def test_boot_selftest_unit():
    b = BootSelfTest()
    assert not b.passed and b.pending == list(BOOT_CHECKS)
    for check in BOOT_CHECKS:
        assert b.record({"proc": BOOT_CHECKS[check], "check": check, "ok": True, "detail": ""})
    assert b.passed
    assert b.record({"proc": "p_io", "check": "esp32_pong", "ok": False, "detail": "x"})
    assert b.failed == ["esp32_pong"] and not b.passed


def test_self_test_event_schema():
    assert validate_event(_self_test("frame", True))[0]
    bad = _self_test("frame", True)
    bad["data"]["ok"] = "yes"
    assert validate_event(bad) == (False, "self_test.ok must be bool")


def test_brain_stays_safe_idle_until_every_check_passes(tmp_path):
    cmds, audit = _run_brain(tmp_path, feed=lambda q: None)
    assert "idle" not in _rings(cmds)  # heartbeats alone are not enough
    waiting = [r for r in audit if r.get("event") == "boot_waiting"]
    assert waiting and waiting[0]["pending"] == list(BOOT_CHECKS)


def test_brain_goes_active_after_all_checks_and_logs_boot_records(tmp_path):
    sent = {"done": False}

    def feed(q):
        if not sent["done"]:
            sent["done"] = True
            for check in BOOT_CHECKS:
                q.put(_self_test(check, True, f"{check} ok"))

    cmds, audit = _run_brain(tmp_path, feed)
    assert "idle" in _rings(cmds)
    records = {r["check"]: r for r in audit if r.get("event") == "boot_check"}
    assert set(records) == set(BOOT_CHECKS)
    assert all(r["ok"] is True for r in records.values())


def test_failed_check_keeps_safe_idle_even_if_rest_pass(tmp_path):
    sent = {"done": False}

    def feed(q):
        if not sent["done"]:
            sent["done"] = True
            for check in BOOT_CHECKS:
                q.put(_self_test(check, check != "esp32_pong", "serial port not open" if check == "esp32_pong" else ""))

    cmds, audit = _run_brain(tmp_path, feed)
    assert "idle" not in _rings(cmds)
    failed = [r for r in audit if r.get("event") == "boot_check" and r["ok"] is False]
    assert [r["check"] for r in failed] == ["esp32_pong"]
    assert failed[0]["detail"] == "serial port not open"


def _collect_until_done(target, args, timeout_s: float = 5.0) -> List[Dict[str, Any]]:
    t = threading.Thread(target=target, args=args, daemon=True)
    t.start()
    t.join(timeout=timeout_s)
    assert not t.is_alive(), "process function must return after an init failure"
    return _drain(args[1])


def test_vision_init_failure_is_loud_and_stops_heartbeats(monkeypatch):
    def _boom(self):
        raise RuntimeError("Person detector TensorRT backend failed: engine not found")

    monkeypatch.setattr("board.vision.person.PersonDetector.start", _boom)
    cfg = _fast_cfg()
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    out = _collect_until_done(procs.run_vision, (cfg, events_q, threading.Event()))
    types = [e["type"] for e in out]
    assert "heartbeat" not in types
    fault = next(e for e in out if e["type"] == "fault")
    assert fault["data"]["what"] == "init_failed" and "TensorRT" in fault["data"]["detail"]
    st = next(e for e in out if e["type"] == "self_test")
    assert st["data"]["check"] == "engines_loaded" and st["data"]["ok"] is False


@pytest.mark.parametrize("missing", ["board.vision.face", "board.vision.spill.detector"])
def test_vision_import_failure_is_loud(monkeypatch, missing):
    import builtins

    real_import = builtins.__import__

    def _imp(name, *a, **k):
        if name == missing:
            raise ImportError(f"No module named {name!r}")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", _imp)
    cfg = _fast_cfg()
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    out = _collect_until_done(procs.run_vision, (cfg, events_q, threading.Event()))
    assert [e["type"] for e in out] == ["fault", "self_test"]
    assert out[0]["data"]["what"] == "init_failed"


def test_audio_init_failure_is_loud_and_stops_heartbeats(monkeypatch):
    def _boom(self):
        raise RuntimeError("vosk package is required for live ASR recognition")

    monkeypatch.setattr("board.audio.asr.ASREngine.start", _boom)
    cfg = _fast_cfg()
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    out = _collect_until_done(
        procs.run_audio, (cfg, events_q, queue.Queue(), queue.Queue(), SECRET, threading.Event())
    )
    assert "heartbeat" not in [e["type"] for e in out]
    checks = {e["data"]["check"]: e["data"]["ok"] for e in out if e["type"] == "self_test"}
    assert checks == {"vosk_loaded": False, "prompts_rendered": False}


def test_brain_enters_safe_idle_on_init_failed_fault(tmp_path):
    from board.brain.adapter import BrainAdapter

    cfg = _fast_cfg()
    adapter = BrainAdapter(policy_cfg=cfg.policy, zones_cfg=cfg.zones, prompts_cfg=cfg.prompts)
    adapter.context.safe_idle = False
    adapter.handle_event(
        make_event("fault", {"proc": "p_vision", "what": "init_failed", "detail": "x"}, source="p_vision", seq=0),
        now=1.0,
    )
    assert adapter.context.safe_idle and adapter.context.safe_idle_cause == "fault:p_vision:init_failed"
