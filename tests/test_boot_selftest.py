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
    for i, check in enumerate(BOOT_CHECKS):
        assert b.record({"proc": BOOT_CHECKS[check], "check": check, "ok": True, "detail": ""}, now=10.0 + i)
    assert b.passed and b.passed_at == 10.0 + len(BOOT_CHECKS) - 1
    assert b.record({"proc": "p_io", "check": "esp32_pong", "ok": False, "detail": "x"}, now=20.0)
    assert b.failed == ["esp32_pong"] and not b.passed
    # A failure is sticky: a later pass is ignored until restart.
    assert not b.record({"proc": "p_io", "check": "esp32_pong", "ok": True, "detail": ""}, now=21.0)
    assert b.failed == ["esp32_pong"]


def test_boot_selftest_accepts_only_owner_process():
    assert BootSelfTest.accepts({"proc": "p_io", "check": "esp32_pong"})
    assert not BootSelfTest.accepts({"proc": "p_audio", "check": "esp32_pong"})
    assert not BootSelfTest.accepts({"proc": "p_io", "check": "made_up"})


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


def _types(out: List[Dict[str, Any]]) -> List[str]:
    return [e["type"] for e in out]


def test_io_without_esp32_port_fails_loudly_and_stops():
    cfg = _fast_cfg()
    esp = dict(cfg.io.esp32, port="/dev/sahay-no-such-port")
    cfg = dataclasses.replace(cfg, io=dataclasses.replace(cfg.io, esp32=esp))
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    out = _collect_until_done(procs.run_io, (cfg, events_q, queue.Queue(), SECRET, threading.Event(), False))
    assert "heartbeat" not in _types(out)
    faults = [e["data"]["what"] for e in out if e["type"] == "fault"]
    assert faults == ["esp32_open_failed", "init_failed"]
    st = [e["data"] for e in out if e["type"] == "self_test"]
    assert st == [{"proc": "p_io", "check": "esp32_pong", "ok": False, "detail": st[0]["detail"]}]
    assert "not open" in st[0]["detail"]


def test_io_with_lidar_enabled_but_not_open_fails_loudly(monkeypatch):
    class _Serial:
        in_waiting = 0

        def write(self, data):
            return len(data)

        def flush(self):
            pass

        def close(self):
            pass

    from board.io.esp32_link import ESP32Link

    orig_init = ESP32Link.__init__
    monkeypatch.setattr(
        ESP32Link, "__init__", lambda self, c=None, serial_port=None, authz=None, clock=None: orig_init(
            self, c, serial_port=_Serial(), authz=authz, clock=clock
        )
    )
    cfg = _fast_cfg()
    lidar = dict(cfg.io.lidar, enabled=True, port="/dev/sahay-no-such-lidar")
    cfg = dataclasses.replace(cfg, io=dataclasses.replace(cfg.io, lidar=lidar))
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    out = _collect_until_done(procs.run_io, (cfg, events_q, queue.Queue(), SECRET, threading.Event(), True))
    assert "heartbeat" not in _types(out)
    assert "init_failed" in [e["data"]["what"] for e in out if e["type"] == "fault"]


def test_gesture_init_failure_is_loud_and_stops_heartbeats(monkeypatch):
    def _boom(self):
        raise RuntimeError("mediapipe gesture model not found")

    monkeypatch.setattr("board.interaction.gesture_live.GestureLive.start", _boom)
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    out = _collect_until_done(procs.run_gesture, (_fast_cfg(), events_q, queue.Queue(), SECRET, threading.Event()))
    assert _types(out) == ["fault"] and out[0]["data"]["what"] == "init_failed"


def test_capture_mic_failure_is_loud_and_stops_heartbeats(monkeypatch):
    monkeypatch.setattr("board.capture.service.CaptureService.start", lambda self: None)
    monkeypatch.setattr("board.capture.service.CaptureService.audio_failed", property(lambda self: True))
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    out = _collect_until_done(
        procs.run_capture, (_fast_cfg(), events_q, queue.Queue(), threading.Event(), "camera", None, "sahay_test_shm")
    )
    assert "heartbeat" not in _types(out)
    st = next(e["data"] for e in out if e["type"] == "self_test")
    assert st["check"] == "frame" and st["ok"] is False and "microphone" in st["detail"]


def test_vision_spill_classifier_load_failure_fails_engines_loaded(monkeypatch):
    def _backend_as_configured(self):
        self._backend = self.backend_choice

    monkeypatch.setattr("board.vision.person.PersonDetector._init_backend", _backend_as_configured)
    monkeypatch.setattr("board.vision.person.PersonDetector._init_source", lambda self: None)
    monkeypatch.setattr("board.vision.face.FaceRecognizer.start", lambda self: None)
    cfg = _fast_cfg()
    cls_cfg = dataclasses.replace(
        cfg.spill.classifier, enabled=True, backend="tensorrt", engine="/nonexistent/spill_cls_fp16.engine"
    )
    cfg = dataclasses.replace(cfg, spill=dataclasses.replace(cfg.spill, classifier=cls_cfg))
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    out = _collect_until_done(procs.run_vision, (cfg, events_q, threading.Event()))
    assert "heartbeat" not in _types(out)
    faults = [e["data"]["what"] for e in out if e["type"] == "fault"]
    assert faults == ["spill_classifier_load_failed", "init_failed"]
    st = next(e["data"] for e in out if e["type"] == "self_test")
    assert st["check"] == "engines_loaded" and st["ok"] is False


def test_boot_stable_window_counts_from_last_passing_check(tmp_path):
    cfg = load_all_configs("demo", "config")
    timings = dataclasses.replace(cfg.policy.timings, T_BOOT_STABLE=0.8, DEAD_AFTER_S=5.0, HEARTBEAT_S=0.1)
    cfg = dataclasses.replace(cfg, policy=dataclasses.replace(cfg.policy, timings=timings))
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    audio_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    stop = threading.Event()
    watched = ["p_io", "p_audio"]
    t = threading.Thread(
        target=procs.run_brain,
        args=(cfg, events_q, audio_q, queue.Queue(), queue.Queue(), SECRET, stop, watched, str(tmp_path)),
        daemon=True,
    )
    t.start()
    t_start = time.monotonic()
    sent_at = None
    idle_at = None
    tick = threading.Event()
    try:
        while time.monotonic() - t_start < 3.5 and idle_at is None:
            for p in watched:
                events_q.put(make_event("heartbeat", {"proc": p, "loop_hz": 20.0}, source=p, seq=1))
            if sent_at is None and time.monotonic() - t_start >= 1.0:  # after T_BOOT_STABLE from start
                sent_at = time.monotonic()
                for check in BOOT_CHECKS:
                    events_q.put(_self_test(check, True))
            if any(c["type"] == "ring" and c["data"]["state"] == "idle" for c in _drain(audio_q)):
                idle_at = time.monotonic()
            tick.wait(0.05)
    finally:
        stop.set()
        t.join(timeout=3.0)
    assert sent_at is not None and idle_at is not None
    assert idle_at - sent_at >= 0.8


def test_self_test_from_wrong_process_is_ignored(tmp_path):
    sent = {"done": False}

    def feed(q):
        if not sent["done"]:
            sent["done"] = True
            for check in BOOT_CHECKS:
                proc = "p_gesture" if check == "esp32_pong" else BOOT_CHECKS[check]
                q.put(make_event("self_test", {"proc": proc, "check": check, "ok": True, "detail": ""},
                                 source=proc, seq=0))

    cmds, audit = _run_brain(tmp_path, feed)
    assert "idle" not in _rings(cmds)
    assert [r["check"] for r in audit if r.get("event") == "bad_self_test"] == ["esp32_pong"]


def _vision_running_stubs(monkeypatch, spill_process):
    """p_vision with stub detectors (no engines on the host) and a fake shared-memory frame source."""
    import numpy as np

    def _backend_as_configured(self):
        self._backend = self.backend_choice

    monkeypatch.setattr("board.vision.person.PersonDetector._init_backend", _backend_as_configured)
    monkeypatch.setattr("board.vision.person.PersonDetector._init_source", lambda self: None)
    monkeypatch.setattr("board.vision.person.PersonDetector.process", lambda self, frame, ts: ([], []))
    monkeypatch.setattr("board.vision.face.FaceRecognizer.start", lambda self: None)
    monkeypatch.setattr("board.vision.spill.detector.SpillDetector.process", spill_process)

    class _Frames:
        def __init__(self, mode, shm_name):
            self.n = 0

        def read(self):
            self.n += 1
            return np.zeros((48, 64, 3), np.uint8), time.time(), self.n

        def close(self):
            pass

    monkeypatch.setattr(procs, "FrameSource", _Frames)
    cfg = _fast_cfg()
    cls_cfg = dataclasses.replace(cfg.spill.classifier, enabled=False)
    return dataclasses.replace(cfg, spill=dataclasses.replace(cfg.spill, classifier=cls_cfg))


def _spill_fault(self, what):
    self._pending_events.append(
        make_event("fault", {"proc": "p_vision", "what": what, "detail": "test"}, source="p_vision", seq=0)
    )


def test_vision_forwards_module_faults_while_running(monkeypatch):
    def _process(self, frame, person_boxes, ts):
        _spill_fault(self, "spill_classifier_infer_failed")
        return []

    cfg = _vision_running_stubs(monkeypatch, _process)
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    stop = threading.Event()
    t = threading.Thread(target=procs.run_vision, args=(cfg, events_q, stop), daemon=True)
    t.start()
    t.join(timeout=1.0)
    stop.set()
    t.join(timeout=3.0)
    out = _drain(events_q)
    assert "heartbeat" in _types(out)
    assert "spill_classifier_infer_failed" in [e["data"]["what"] for e in out if e["type"] == "fault"]


def test_vision_crash_forwards_faults_queued_before_it(monkeypatch):
    def _process(self, frame, person_boxes, ts):
        _spill_fault(self, "spill_classifier_infer_failed")
        raise RuntimeError("boom")

    cfg = _vision_running_stubs(monkeypatch, _process)
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    out = _collect_until_done(procs.run_vision, (cfg, events_q, threading.Event()))
    faults = [e["data"]["what"] for e in out if e["type"] == "fault"]
    assert faults[-2:] == ["spill_classifier_infer_failed", "vision_exception"]


def test_slow_model_load_does_not_latch_watchdog_dead(tmp_path):
    """A process that has not heartbeated yet (still loading models) is not declared dead
    before the boot self-test passes; boot then completes normally."""
    cfg = _fast_cfg()
    timings = dataclasses.replace(cfg.policy.timings, DEAD_AFTER_S=0.3)
    cfg = dataclasses.replace(cfg, policy=dataclasses.replace(cfg.policy, timings=timings))
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    audio_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    io_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    stop = threading.Event()
    watched = ["p_io", "p_audio"]
    t = threading.Thread(
        target=procs.run_brain,
        args=(cfg, events_q, audio_q, io_q, queue.Queue(), SECRET, stop, watched, str(tmp_path)),
        daemon=True,
    )
    t.start()
    rings: List[str] = []
    tick = threading.Event()
    try:
        tick.wait(1.0)  # "loading": no heartbeat for > DEAD_AFTER_S
        rings += _rings(_drain(io_q))
        for check in BOOT_CHECKS:
            events_q.put(_self_test(check, True))
        end = time.monotonic() + 1.0
        while time.monotonic() < end:
            for p in watched:
                events_q.put(make_event("heartbeat", {"proc": p, "loop_hz": 20.0}, source=p, seq=1))
            rings += _rings(_drain(io_q))
            tick.wait(0.05)
    finally:
        stop.set()
        t.join(timeout=3.0)
    assert not any(r.get("action") == "enter_safe_idle" and "watchdog_dead" in str(r.get("result")) for r in _audit(tmp_path))
    assert "idle" in rings


def test_board_lock_stays_inside_this_checkout():
    """Jetson rule: the Stage 3 copy must not create files outside its own folder."""
    from pathlib import Path

    from board.capture.frame_source import DEFAULT_LOCK_PATH

    assert Path(DEFAULT_LOCK_PATH) == Path(__file__).resolve().parents[1] / "BOARD_LOCK"


def test_brain_stall_does_not_declare_healthy_processes_dead(tmp_path, monkeypatch):
    """Heartbeats are timestamped when the brain reads them. A brain stall longer than
    DEAD_AFTER_S (slow audit fsync, CPU starvation) must not latch watchdog_dead for
    processes whose heartbeats were waiting in the queue the whole time."""
    cfg = _fast_cfg()
    timings = dataclasses.replace(cfg.policy.timings, DEAD_AFTER_S=0.4)
    cfg = dataclasses.replace(cfg, policy=dataclasses.replace(cfg.policy, timings=timings))
    stall = threading.Event()
    stalled = threading.Event()
    orig = procs.BrainAdapter.handle_event

    def _handle(self, msg, now=None):
        if msg.get("type") == "temp_reading" and not stalled.is_set():
            stalled.set()
            stall.wait(1.0)  # the brain is stuck for 2.5 x DEAD_AFTER_S
        return orig(self, msg, now=now)

    monkeypatch.setattr(procs.BrainAdapter, "handle_event", _handle)
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    io_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    stop = threading.Event()
    watched = ["p_io", "p_audio"]
    t = threading.Thread(
        target=procs.run_brain,
        args=(cfg, events_q, queue.Queue(), io_q, queue.Queue(), SECRET, stop, watched, str(tmp_path)),
        daemon=True,
    )
    t.start()
    tick = threading.Event()
    try:
        for check in BOOT_CHECKS:
            events_q.put(_self_test(check, True))
        end = time.monotonic() + 3.0
        sent_stall = False
        while time.monotonic() < end:
            for p in watched:  # every process stays healthy throughout
                events_q.put(make_event("heartbeat", {"proc": p, "loop_hz": 20.0}, source=p, seq=1))
            if not sent_stall and time.monotonic() > end - 2.4:
                sent_stall = True
                events_q.put(make_event("temp_reading", {"celsius": 25.0, "humidity": 40.0}, source="p_io", seq=2))
            tick.wait(0.05)
    finally:
        stop.set()
        t.join(timeout=3.0)
    assert stalled.is_set()
    rows = _audit(tmp_path)
    assert any(r.get("event") == "brain_stall" for r in rows)
    assert not any(r.get("action") == "enter_safe_idle" and "watchdog_dead" in str(r.get("result")) for r in rows)


@pytest.mark.parametrize("load_max, expect_dead", [(30.0, False), (0.6, True)])
def test_process_still_loading_after_checks_pass(tmp_path, load_max, expect_dead):
    """Seen on the Jetson: every boot check passed while p_gesture was still loading MediaPipe.
    It is waited for (SAHAY stays in safe idle), and declared dead only after BOOT_LOAD_MAX_S."""
    cfg = _fast_cfg()
    timings = dataclasses.replace(cfg.policy.timings, DEAD_AFTER_S=0.3, BOOT_LOAD_MAX_S=load_max)
    cfg = dataclasses.replace(cfg, policy=dataclasses.replace(cfg.policy, timings=timings))
    events_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    io_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
    stop = threading.Event()
    t = threading.Thread(
        target=procs.run_brain,
        args=(cfg, events_q, queue.Queue(), io_q, queue.Queue(), SECRET, stop, ["p_io", "p_gesture"], str(tmp_path)),
        daemon=True,
    )
    t.start()
    rings: List[str] = []
    tick = threading.Event()

    def _beat(names, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            for p in names:
                events_q.put(make_event("heartbeat", {"proc": p, "loop_hz": 20.0}, source=p, seq=1))
            rings.extend(_rings(_drain(io_q)))
            tick.wait(0.05)

    try:
        for check in BOOT_CHECKS:
            events_q.put(_self_test(check, True))
        _beat(["p_io"], 1.5)
        assert "idle" not in rings  # never active while a process is unheard
        if not expect_dead:
            _beat(["p_io", "p_gesture"], 1.0)
    finally:
        stop.set()
        t.join(timeout=3.0)
    dead = any("watchdog_dead:p_gesture" in str(r.get("result")) for r in _audit(tmp_path))
    assert dead is expect_dead
    assert ("idle" in rings) is (not expect_dead)
