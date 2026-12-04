"""tests/test_a2_safe_idle_recovery.py - SAFE-IDLE cause tracking & recovery tests (§9.4, Issue #2).

Covers every SAFE-IDLE cause across ContextTracker, BrainAdapter, run_brain, and
consumer-side verify_output_command:
- booting -> clears after T_BOOT_STABLE with all processes alive
- override_pressed -> stays SAFE-IDLE while pressed, waits T_BOOT_STABLE after release, then clears
- fault:p_capture:no_frames -> stays SAFE-IDLE until a vision event or a p_vision heartbeat with
  loop_hz > 0 (frames processed; works in an empty room) + T_BOOT_STABLE
- fault:p_io:esp32_disconnect -> stays SAFE-IDLE until temp_reading/io_ack ok/override(False) + T_BOOT_STABLE;
  with --no-esp32 (esp32_connected=False) nothing clears it
- fault:*:fatal -> never auto-clears without restart
- watchdog_dead:* -> permanent latch (never clears even after heartbeats resume and T_BOOT_STABLE passes)
- Consumer-side in_safe_idle clears when brain broadcasts ring: idle across all output queues
"""

from __future__ import annotations

import dataclasses
import queue
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

import pytest

from board.actuation.authz import TokenAuthority, serialize_token
from board.audit.log import AuditLogger
from board.brain.adapter import BrainAdapter
from board.brain.context import ContextTracker
from board.interaction.confirm_fsm import FSMState
from board.runtime import procs
from board.runtime.selftest import BOOT_CHECKS
from common.config import load_all_configs
from common.schemas import make_command, make_event

SECRET = b"a2-safe-idle-test-secret-0123456"
WALL_OFFSET = 1_790_000_000.0


def _drain(q: queue.Queue) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    while True:
        try:
            items.append(q.get_nowait())
        except queue.Empty:
            break
    return items


def _wait_until(predicate, timeout: float = 4.0) -> None:
    deadline = time.monotonic() + timeout
    ev = threading.Event()
    while time.monotonic() < deadline:
        if predicate():
            return
        ev.wait(0.01)
    assert predicate(), "Timed out waiting for condition"


def _make_rig(tmp_path: Path, t_boot_stable: float = 5.0, boot_stable: bool = True):
    cfg = load_all_configs("demo", "config")
    timings = dataclasses.replace(cfg.policy.timings, T_BOOT_STABLE=t_boot_stable)
    policy_cfg = dataclasses.replace(cfg.policy, timings=timings)
    clock = {"mono": 1000.0}
    io_q: queue.Queue = queue.Queue()
    audio_q: queue.Queue = queue.Queue()
    gesture_q: queue.Queue = queue.Queue()
    audit = AuditLogger(str(tmp_path / "audit.jsonl"))
    adapter = BrainAdapter(
        policy_cfg=policy_cfg,
        zones_cfg=cfg.zones,
        prompts_cfg=cfg.prompts,
        audit_logger=audit,
        token_authority=TokenAuthority(secret_key=SECRET, default_ttl_s=timings.TOKEN_TTL_S),
        clock_fn=lambda: clock["mono"],
        wall_clock_fn=lambda: clock["mono"] + WALL_OFFSET,
        audio_cmd_q=audio_q,
        io_cmd_q=io_q,
        gesture_cmd_q=gesture_q,
        boot_stable=boot_stable,
    )
    return adapter, clock, io_q, audio_q, gesture_q, audit


def _wall(clock: Dict[str, float]) -> float:
    return clock["mono"] + WALL_OFFSET


def test_booting_clears_after_t_boot_stable_and_resets_if_proc_unhealthy(tmp_path: Path):
    adapter, clock, io_q, _, _, audit = _make_rig(tmp_path, t_boot_stable=5.0, boot_stable=False)
    adapter.context.enter_safe_idle("booting", now=clock["mono"])
    assert adapter.context.safe_idle is True
    assert adapter.context.safe_idle_cause == "booting"

    # Before T_BOOT_STABLE -> stays SAFE-IDLE
    clock["mono"] += 3.0
    adapter.tick(all_procs_alive=True)
    assert adapter.context.safe_idle is True

    # Process goes unhealthy before T_BOOT_STABLE -> resets stability timer
    clock["mono"] += 1.0  # t = 1004.0
    adapter.tick(all_procs_alive=False)
    assert adapter.context.safe_idle is True

    # Process becomes healthy again at t = 1005.0 -> stability timer starts at 1005.0
    clock["mono"] += 1.0  # t = 1005.0
    adapter.tick(all_procs_alive=True)
    assert adapter.context.safe_idle is True

    clock["mono"] += 4.9  # t = 1009.9 (4.9s since healthy, 9.9s since boot)
    adapter.tick(all_procs_alive=True)
    assert adapter.context.safe_idle is True

    clock["mono"] += 0.2  # t = 1010.1 (> 5.0s since healthy at 1005.0)
    adapter.tick(all_procs_alive=True)
    assert adapter.context.safe_idle is False
    assert adapter.context.safe_idle_cause is None
    assert adapter.context.boot_stable is True

    io_cmds = _drain(io_q)
    assert any(c["type"] == "ring" and c["data"]["state"] == "idle" for c in io_cmds)
    entries = audit.read_raw_dicts()
    assert any(e.get("action") == "safe_idle_cleared" and e.get("result") == "booting" for e in entries)


def test_override_pressed_recovery_waits_for_release_and_t_boot_stable(tmp_path: Path):
    adapter, clock, io_q, _, _, audit = _make_rig(tmp_path, t_boot_stable=5.0, boot_stable=True)
    # Advance well past initial boot_start_s so naive (now - boot_start_s) would wrongly pass
    clock["mono"] += 100.0
    _drain(io_q)

    # Press override -> immediate SAFE-IDLE
    plan = adapter.handle_event(
        make_event("override", {"pressed": True}, source="io.esp32", ts=_wall(clock))
    )
    assert plan is not None and plan.action == "enter_safe_idle"
    assert adapter.context.safe_idle is True
    assert adapter.context.safe_idle_cause == "override_pressed"
    assert any(c["type"] == "ring" and c["data"]["state"] == "safe_idle" for c in _drain(io_q))

    # Wait 20s while still pressed -> must stay SAFE-IDLE
    clock["mono"] += 20.0
    adapter.tick()
    assert adapter.context.safe_idle is True

    # Voice commands blocked while in SAFE-IDLE
    blocked_plan = adapter.handle_event(
        make_event("voice_command", {"intent": "lamp", "slots": {"on": True}, "text": "lights on", "conf": 0.95},
                   source="p_audio", ts=_wall(clock))
    )
    assert blocked_plan is None

    # Release override at t = 1120.0 -> STILL SAFE-IDLE until T_BOOT_STABLE (5.0s) passes
    adapter.handle_event(
        make_event("override", {"pressed": False}, source="io.esp32", ts=_wall(clock))
    )
    assert adapter.context.safe_idle is True
    assert _drain(io_q) == []

    clock["mono"] += 4.9
    adapter.tick()
    assert adapter.context.safe_idle is True
    assert _drain(io_q) == []

    # Re-press before T_BOOT_STABLE finishes -> resets timer
    adapter.handle_event(
        make_event("override", {"pressed": True}, source="io.esp32", ts=_wall(clock))
    )
    clock["mono"] += 1.0
    adapter.handle_event(
        make_event("override", {"pressed": False}, source="io.esp32", ts=_wall(clock))
    )
    clock["mono"] += 3.0
    adapter.tick()
    assert adapter.context.safe_idle is True

    clock["mono"] += 2.0  # full 5.0s after second release
    adapter.tick()
    assert adapter.context.safe_idle is False
    assert adapter.context.safe_idle_cause is None

    io_cmds = _drain(io_q)
    assert any(c["type"] == "ring" and c["data"]["state"] == "idle" for c in io_cmds)
    entries = audit.read_raw_dicts()
    assert any(e.get("action") == "safe_idle_cleared" and e.get("result") == "override_pressed" for e in entries)

    # Normal voice actuation works again after recovery
    ok_plan = adapter.handle_event(
        make_event("voice_command", {"intent": "lamp", "slots": {"on": True}, "text": "lights on", "conf": 0.95},
                   source="p_audio", ts=_wall(clock))
    )
    assert ok_plan is not None and ok_plan.action == "lamp_on"


@pytest.mark.parametrize("recovery_type", ["person_present", "person_absent", "floor_hazard", "vision_heartbeat"])
def test_fault_no_frames_recovers_only_on_frame_event_plus_t_boot_stable(tmp_path: Path, recovery_type: str):
    adapter, clock, io_q, _, _, audit = _make_rig(tmp_path, t_boot_stable=5.0, boot_stable=True)
    clock["mono"] += 50.0
    _drain(io_q)

    adapter.handle_event(
        make_event("fault", {"proc": "p_capture", "what": "no_frames", "detail": "5.0s"},
                   source="capture.service", ts=_wall(clock))
    )
    assert adapter.context.safe_idle is True
    assert adapter.context.safe_idle_cause == "fault:p_capture:no_frames"
    assert any(c["type"] == "ring" and c["data"]["state"] == "safe_idle" for c in _drain(io_q))

    # Unrelated events (heartbeat, temp_reading) must NOT clear no_frames
    clock["mono"] += 10.0
    adapter.handle_event(make_event("heartbeat", {"proc": "p_capture", "loop_hz": 10.0}, source="p_capture", ts=_wall(clock)))
    adapter.handle_event(make_event("temp_reading", {"celsius": 26.0, "humidity": 50.0}, source="io.esp32", ts=_wall(clock)))
    adapter.tick()
    assert adapter.context.safe_idle is True

    # A p_vision heartbeat with loop_hz 0 means no frames processed: must NOT clear
    adapter.handle_event(make_event("heartbeat", {"proc": "p_vision", "loop_hz": 0.0}, source="p_vision", ts=_wall(clock)))
    adapter.tick()
    assert "fault:p_capture:no_frames" in adapter.context.active_faults

    # Emit frame-resumed evidence
    def _send_recovery():
        if recovery_type == "vision_heartbeat":
            adapter.handle_event(
                make_event("heartbeat", {"proc": "p_vision", "loop_hz": 4.8}, source="p_vision", ts=_wall(clock))
            )
        elif recovery_type == "person_present":
            adapter.handle_event(
                make_event("person_present", {"count": 1, "boxes": [[10, 10, 40, 80]], "zone": "desk", "conf": [0.9]},
                           source="p_vision", ts=_wall(clock))
            )
        elif recovery_type == "person_absent":
            adapter.handle_event(
                make_event("person_absent", {"since_s": 1.0}, source="p_vision", ts=_wall(clock))
            )
        else:
            adapter.handle_event(
                make_event(
                    "floor_hazard",
                    {"zone": "desk", "area_cm2": 100.0, "kind": "liquid", "conf": 0.9,
                     "bbox": [0, 0, 10, 10], "persist_s": 0.0, "hazard_id": "hz_rec", "cleared": True},
                    source="p_vision",
                    ts=_wall(clock),
                )
            )

    _send_recovery()
    assert adapter.context.safe_idle is True  # T_BOOT_STABLE hasn't passed yet

    # Subsequent frame events while waiting out T_BOOT_STABLE must NOT reset/push back the timer
    clock["mono"] += 2.0
    _send_recovery()
    adapter.tick()
    assert adapter.context.safe_idle is True

    clock["mono"] += 2.9  # 4.9s total since first recovery event
    adapter.tick()
    assert adapter.context.safe_idle is True

    clock["mono"] += 0.2  # 5.1s total since first recovery event
    adapter.tick()
    assert adapter.context.safe_idle is False
    assert adapter.context.safe_idle_cause is None
    assert any(c["type"] == "ring" and c["data"]["state"] == "idle" for c in _drain(io_q))
    entries = audit.read_raw_dicts()
    assert any(e.get("action") == "safe_idle_cleared" and e.get("result") == "fault:p_capture:no_frames" for e in entries)


@pytest.mark.parametrize("recovery_kind", ["temp_reading", "io_ack_ok", "override_released"])
def test_fault_esp32_disconnect_recovers_on_valid_io_recovery(tmp_path: Path, recovery_kind: str):
    adapter, clock, io_q, _, _, audit = _make_rig(tmp_path, t_boot_stable=5.0, boot_stable=True)
    clock["mono"] += 50.0
    _drain(io_q)

    adapter.handle_event(
        make_event("fault", {"proc": "p_io", "what": "esp32_disconnect", "detail": "serial disconnected"},
                   source="io.esp32", ts=_wall(clock))
    )
    assert adapter.context.safe_idle is True
    assert adapter.context.safe_idle_cause == "fault:p_io:esp32_disconnect"
    _drain(io_q)

    # Local failed io_ack (not_connected / safe_idle) and vision events must NOT clear esp32_disconnect
    clock["mono"] += 10.0
    adapter.handle_event(
        make_event("io_ack", {"cmd": "lamp", "ok": False, "cmd_id": 1, "err": "not_connected"},
                   source="io.esp32", ts=_wall(clock))
    )
    adapter.handle_event(
        make_event("person_present", {"count": 1, "boxes": [[10, 10, 40, 80]], "zone": "desk", "conf": [0.9]},
                   source="p_vision", ts=_wall(clock))
    )
    adapter.tick()
    assert adapter.context.safe_idle is True

    # Send valid ESP32 recovery event
    if recovery_kind == "temp_reading":
        adapter.handle_event(
            make_event("temp_reading", {"celsius": 25.0, "humidity": 45.0}, source="io.esp32", ts=_wall(clock))
        )
    elif recovery_kind == "io_ack_ok":
        adapter.handle_event(
            make_event("io_ack", {"cmd": "ping", "ok": True, "cmd_id": 2}, source="io.esp32", ts=_wall(clock))
        )
    elif recovery_kind == "override_released":
        adapter.handle_event(
            make_event("override", {"pressed": False}, source="io.esp32", ts=_wall(clock))
        )

    assert adapter.context.safe_idle is True  # must wait T_BOOT_STABLE
    clock["mono"] += 4.9
    adapter.tick()
    assert adapter.context.safe_idle is True

    clock["mono"] += 0.2
    adapter.tick()
    assert adapter.context.safe_idle is False
    assert any(c["type"] == "ring" and c["data"]["state"] == "idle" for c in _drain(io_q))
    entries = audit.read_raw_dicts()
    assert any(e.get("action") == "safe_idle_cleared" and e.get("result") == "fault:p_io:esp32_disconnect" for e in entries)


def test_no_esp32_disables_esp32_recovery(tmp_path: Path):
    """With --no-esp32 the brain is built with esp32_connected=False: no event counts as ESP32 recovery."""
    adapter, clock, io_q, _, _, _ = _make_rig(tmp_path, t_boot_stable=1.0, boot_stable=True)
    adapter.context.esp32_connected = False
    clock["mono"] += 50.0
    adapter.handle_event(
        make_event("fault", {"proc": "p_io", "what": "esp32_disconnect", "detail": "x"}, source="io.esp32", ts=_wall(clock))
    )
    for ev in (
        make_event("temp_reading", {"celsius": 25.0, "humidity": 45.0}, source="io.esp32", ts=_wall(clock)),
        make_event("io_ack", {"cmd": "ping", "ok": True, "cmd_id": 2}, source="io.esp32", ts=_wall(clock)),
        make_event("override", {"pressed": False}, source="io.esp32", ts=_wall(clock)),
    ):
        adapter.handle_event(ev)
    clock["mono"] += 5.0
    adapter.tick()
    assert adapter.context.safe_idle is True
    assert "fault:p_io:esp32_disconnect" in adapter.context.active_faults


def test_fatal_fault_never_clears_without_restart(tmp_path: Path):
    adapter, clock, io_q, _, _, _ = _make_rig(tmp_path, t_boot_stable=5.0, boot_stable=True)
    clock["mono"] += 20.0
    adapter.handle_event(
        make_event("fault", {"proc": "p_io", "what": "fatal", "detail": "hardware fault"},
                   source="p_io", ts=_wall(clock))
    )
    assert adapter.context.safe_idle is True
    _drain(io_q)

    # Throw every recovery event at it + wait 100s
    adapter.handle_event(make_event("person_present", {"count": 1, "boxes": [], "zone": "desk", "conf": []}, source="p_vision", ts=_wall(clock)))
    adapter.handle_event(make_event("temp_reading", {"celsius": 25.0, "humidity": 50.0}, source="io.esp32", ts=_wall(clock)))
    adapter.handle_event(make_event("io_ack", {"cmd": "ring", "ok": True, "cmd_id": 1}, source="io.esp32", ts=_wall(clock)))
    adapter.handle_event(make_event("override", {"pressed": False}, source="io.esp32", ts=_wall(clock)))
    adapter.handle_event(make_event("fault", {"proc": "p_io", "what": "recovered", "detail": "all"}, source="p_io", ts=_wall(clock)))
    clock["mono"] += 100.0
    adapter.tick(all_procs_alive=True)

    assert adapter.context.safe_idle is True
    assert adapter.context.safe_idle_cause == "fault:p_io:fatal"
    assert _drain(io_q) == []


def test_overlapping_causes_require_all_causes_cleared_before_timer_starts(tmp_path: Path):
    adapter, clock, io_q, _, _, _ = _make_rig(tmp_path, t_boot_stable=5.0, boot_stable=True)
    clock["mono"] += 20.0

    adapter.handle_event(
        make_event("fault", {"proc": "p_capture", "what": "no_frames", "detail": "5.0s"},
                   source="capture.service", ts=_wall(clock))
    )
    adapter.handle_event(
        make_event("override", {"pressed": True}, source="io.esp32", ts=_wall(clock))
    )
    assert adapter.context.safe_idle is True

    # Frames resume at t=1025, but override is still pressed
    clock["mono"] += 5.0
    adapter.handle_event(
        make_event("person_present", {"count": 1, "boxes": [[10, 10, 30, 60]], "zone": "desk", "conf": [0.9]},
                   source="p_vision", ts=_wall(clock))
    )
    clock["mono"] += 10.0  # 10s after frames resumed, override STILL pressed
    adapter.tick()
    assert adapter.context.safe_idle is True
    assert adapter.context.safe_idle_cause == "override_pressed"

    # Release override at t=1035 -> T_BOOT_STABLE (5.0s) starts NOW
    adapter.handle_event(
        make_event("override", {"pressed": False}, source="io.esp32", ts=_wall(clock))
    )
    clock["mono"] += 4.5
    adapter.tick()
    assert adapter.context.safe_idle is True

    clock["mono"] += 0.6
    adapter.tick()
    assert adapter.context.safe_idle is False


def test_watchdog_dead_is_permanent_latch_in_context_and_adapter(tmp_path: Path):
    adapter, clock, io_q, _, _, _ = _make_rig(tmp_path, t_boot_stable=5.0, boot_stable=True)
    clock["mono"] += 20.0
    adapter.enter_safe_idle("watchdog_dead:p_audio", now=clock["mono"])
    assert adapter.context.safe_idle is True
    assert adapter.context.watchdog_dead is True
    _drain(io_q)

    # Even after all procs report alive and 100s pass, watchdog_dead never clears
    clock["mono"] += 100.0
    adapter.handle_event(make_event("override", {"pressed": False}, source="io.esp32", ts=_wall(clock)))
    adapter.tick(all_procs_alive=True)

    assert adapter.context.safe_idle is True
    assert adapter.context.safe_idle_cause == "watchdog_dead:p_audio"
    assert _drain(io_q) == []


def test_run_brain_recovery_and_consumer_in_safe_idle_clearing(tmp_path: Path):
    """Integration test: run_brain -> override & faults -> ring:idle -> consumer verify_output_command clears."""
    cfg = load_all_configs("demo", "config")
    fast_timings = dataclasses.replace(
        cfg.policy.timings,
        T_BOOT_STABLE=0.15,
        DEAD_AFTER_S=2.0,
        HEARTBEAT_S=0.1,
    )
    fast_policy = dataclasses.replace(cfg.policy, timings=fast_timings)
    fast_cfg = dataclasses.replace(cfg, policy=fast_policy)

    events_q: queue.Queue = queue.Queue()
    audio_cmd_q: queue.Queue = queue.Queue()
    io_cmd_q: queue.Queue = queue.Queue()
    gesture_cmd_q: queue.Queue = queue.Queue()
    stop_event = threading.Event()
    watched = ["p_io", "p_audio", "p_capture"]

    consumer_safe_idle = {"io": True, "audio": True, "gesture": True}
    consumer_auth = {
        "io": TokenAuthority(secret_key=SECRET, default_ttl_s=fast_timings.TOKEN_TTL_S),
        "audio": TokenAuthority(secret_key=SECRET, default_ttl_s=fast_timings.TOKEN_TTL_S),
        "gesture": TokenAuthority(secret_key=SECRET, default_ttl_s=fast_timings.TOKEN_TTL_S),
    }

    def _pump_consumers():
        for name, q in (("io", io_cmd_q), ("audio", audio_cmd_q), ("gesture", gesture_cmd_q)):
            for cmd in _drain(q):
                _ok, _why, consumer_safe_idle[name] = procs.verify_output_command(
                    cmd, consumer_auth[name], consumer_safe_idle[name]
                )

    def _pulse_all():
        for p in watched:
            events_q.put(make_event("heartbeat", {"proc": p, "loop_hz": 20.0}, source=p, seq=1))

    t = threading.Thread(
        target=procs.run_brain,
        args=(fast_cfg, events_q, audio_cmd_q, io_cmd_q, gesture_cmd_q, SECRET, stop_event, watched, str(tmp_path)),
        daemon=True,
    )
    t.start()
    for check, proc in BOOT_CHECKS.items():
        events_q.put(make_event("self_test", {"proc": proc, "check": check, "ok": True, "detail": ""}, source=proc, seq=0))
    try:
        # 1. Boot SAFE-IDLE -> clears after T_BOOT_STABLE
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            _pulse_all()
            _pump_consumers()
            if all(v is False for v in consumer_safe_idle.values()):
                break
            threading.Event().wait(0.05)
        assert all(v is False for v in consumer_safe_idle.values()), consumer_safe_idle

        # 2. Override pressed -> consumers enter safe_idle -> released -> consumers exit safe_idle
        events_q.put(make_event("override", {"pressed": True}, source="io.esp32", seq=2))
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            _pulse_all()
            _pump_consumers()
            if all(v is True for v in consumer_safe_idle.values()):
                break
            threading.Event().wait(0.05)
        assert all(v is True for v in consumer_safe_idle.values()), consumer_safe_idle

        # Consumer rejects actuation while in_safe_idle is True
        test_tok = serialize_token(
            TokenAuthority(secret_key=SECRET, default_ttl_s=5.0).issue_token(
                plan_id="pln_test", action="lamp", tier=1, current_time=time.time()
            )
        )
        ok_blocked, why_blocked, _ = procs.verify_output_command(
            make_command("lamp", {"on": True}, cmd_id=900, token=test_tok),
            consumer_auth["io"],
            consumer_safe_idle["io"],
        )
        assert not ok_blocked and why_blocked == "rejected_in_safe_idle"

        # Release override and keep heartbeats alive -> clears after T_BOOT_STABLE
        events_q.put(make_event("override", {"pressed": False}, source="io.esp32", seq=3))
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            _pulse_all()
            _pump_consumers()
            if all(v is False for v in consumer_safe_idle.values()):
                break
            threading.Event().wait(0.05)
        assert all(v is False for v in consumer_safe_idle.values()), consumer_safe_idle

        # 3. fault:p_capture:no_frames -> consumers enter safe_idle -> person_present -> consumers exit safe_idle
        events_q.put(make_event("fault", {"proc": "p_capture", "what": "no_frames", "detail": "5.0s"}, source="capture.service", seq=4))
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            _pulse_all()
            _pump_consumers()
            if all(v is True for v in consumer_safe_idle.values()):
                break
            threading.Event().wait(0.05)
        assert all(v is True for v in consumer_safe_idle.values())

        events_q.put(make_event("person_present", {"count": 1, "boxes": [[10, 10, 40, 80]], "zone": "desk", "conf": [0.9]}, source="p_vision", seq=5))
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            _pulse_all()
            _pump_consumers()
            if all(v is False for v in consumer_safe_idle.values()):
                break
            threading.Event().wait(0.05)
        assert all(v is False for v in consumer_safe_idle.values())

        # 4. fault:p_io:esp32_disconnect -> consumers enter safe_idle -> temp_reading -> consumers exit safe_idle
        events_q.put(make_event("fault", {"proc": "p_io", "what": "esp32_disconnect", "detail": "usb unplugged"}, source="io.esp32", seq=6))
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            _pulse_all()
            _pump_consumers()
            if all(v is True for v in consumer_safe_idle.values()):
                break
            threading.Event().wait(0.05)
        assert all(v is True for v in consumer_safe_idle.values())

        events_q.put(make_event("temp_reading", {"celsius": 25.5, "humidity": 50.0}, source="io.esp32", seq=7))
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            _pulse_all()
            _pump_consumers()
            if all(v is False for v in consumer_safe_idle.values()):
                break
            threading.Event().wait(0.05)
        assert all(v is False for v in consumer_safe_idle.values())
    finally:
        stop_event.set()
        t.join(timeout=2.0)


def test_run_brain_watchdog_dead_never_clears_even_after_heartbeats_resume(tmp_path: Path):
    """Integration test: watchdog_dead:* stays latched permanently even when delayed heartbeats arrive."""
    cfg = load_all_configs("demo", "config")
    fast_timings = dataclasses.replace(
        cfg.policy.timings,
        T_BOOT_STABLE=0.1,
        DEAD_AFTER_S=0.35,
        HEARTBEAT_S=0.05,
    )
    fast_policy = dataclasses.replace(cfg.policy, timings=fast_timings)
    fast_cfg = dataclasses.replace(cfg, policy=fast_policy)

    events_q: queue.Queue = queue.Queue()
    audio_cmd_q: queue.Queue = queue.Queue()
    io_cmd_q: queue.Queue = queue.Queue()
    gesture_cmd_q: queue.Queue = queue.Queue()
    stop_event = threading.Event()
    watched = ["p_io", "p_audio"]

    consumer_safe_idle = {"io": True, "audio": True, "gesture": True}
    consumer_auth = {
        "io": TokenAuthority(secret_key=SECRET, default_ttl_s=fast_timings.TOKEN_TTL_S),
        "audio": TokenAuthority(secret_key=SECRET, default_ttl_s=fast_timings.TOKEN_TTL_S),
        "gesture": TokenAuthority(secret_key=SECRET, default_ttl_s=fast_timings.TOKEN_TTL_S),
    }

    def _pump_consumers():
        for name, q in (("io", io_cmd_q), ("audio", audio_cmd_q), ("gesture", gesture_cmd_q)):
            for cmd in _drain(q):
                _ok, _why, consumer_safe_idle[name] = procs.verify_output_command(
                    cmd, consumer_auth[name], consumer_safe_idle[name]
                )

    t = threading.Thread(
        target=procs.run_brain,
        args=(fast_cfg, events_q, audio_cmd_q, io_cmd_q, gesture_cmd_q, SECRET, stop_event, watched, str(tmp_path)),
        daemon=True,
    )
    t.start()
    for check, proc in BOOT_CHECKS.items():
        events_q.put(make_event("self_test", {"proc": proc, "check": check, "ok": True, "detail": ""}, source=proc, seq=0))
    try:
        # 1. Boot clears first
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            for p in watched:
                events_q.put(make_event("heartbeat", {"proc": p, "loop_hz": 20.0}, source=p, seq=1))
            _pump_consumers()
            if all(v is False for v in consumer_safe_idle.values()):
                break
            threading.Event().wait(0.04)
        assert all(v is False for v in consumer_safe_idle.values())

        # 2. Silence p_audio (> DEAD_AFTER_S=0.35s) while p_io keeps sending heartbeats
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            events_q.put(make_event("heartbeat", {"proc": "p_io", "loop_hz": 20.0}, source="p_io", seq=2))
            _pump_consumers()
            if all(v is True for v in consumer_safe_idle.values()):
                break
            threading.Event().wait(0.05)
        assert all(v is True for v in consumer_safe_idle.values())

        # 3. Resume heartbeats for BOTH procs for > 5 * T_BOOT_STABLE -> must NEVER clear!
        resume_until = time.monotonic() + 0.8
        while time.monotonic() < resume_until:
            for p in watched:
                events_q.put(make_event("heartbeat", {"proc": p, "loop_hz": 20.0}, source=p, seq=3))
            _pump_consumers()
            assert all(v is True for v in consumer_safe_idle.values())
            threading.Event().wait(0.05)

        # Audit log confirms enter_safe_idle with watchdog_dead and no safe_idle_cleared afterwards
        audit_files = list(tmp_path.glob("audit_*.jsonl"))
        assert len(audit_files) == 1
        entries = AuditLogger(str(audit_files[0])).read_raw_dicts()
        wd_idx = next(
            i for i, e in enumerate(entries)
            if e.get("action") == "enter_safe_idle" and str(e.get("result", "")).startswith("watchdog_dead:")
        )
        assert not any(e.get("action") == "safe_idle_cleared" for e in entries[wd_idx:])
    finally:
        stop_event.set()
        t.join(timeout=2.0)
