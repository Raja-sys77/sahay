"""tests/test_runtime_wiring.py - Deterministic runtime wiring & AllConfigs integration tests (M-D).

Verifies zero-hardware runtime wiring across p_vision, p_io, p_audio, p_gesture, and p_brain:
- AllConfigs / typed dataclass compatibility across all vision, IO, audio, and gesture modules
- Custom AudioASRConfig / AudioTTSConfig / AudioGestureConfig values respected (no YAML fallback override)
- run_vision passes cfg.zones into SpillDetector(cfg, zones_cfg=cfg.zones)
- run_io uses execute_command(cmd) and syncs set_safe_idle(in_safe_idle) on state changes only
- run_audio wires on_playback=asr_mod.on_tts_playing, tts_mod.process(cmd), and set_safe_idle
- run_gesture propagates gesture_enable via handle_command(cmd) and syncs set_safe_idle
- run_brain broadcasts ring('safe_idle'/'idle') across io_cmd_q, audio_cmd_q, and gesture_cmd_q
"""

from __future__ import annotations

import dataclasses
import json
import os
import queue
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

import numpy as np
import pytest

from common.config import (
    AllConfigs,
    AudioASRConfig,
    AudioConfig,
    AudioGestureConfig,
    AudioTTSConfig,
    load_all_configs,
)
from common.schemas import make_command, make_event
from board.actuation.authz import TokenAuthority, serialize_token
from board.audio.asr import ASREngine, build_grammar_phrases, parse_command_intent
from board.audio.tts import TTSEngine, load_prompts_mapping
from board.interaction.gesture_live import GestureLive
from board.io.esp32_link import ESP32Link
from board.io.lidar import LidarProcessor
from board.runtime import procs
from board.runtime.selftest import BOOT_CHECKS
from board.vision.face import FaceRecognizer
from board.vision.person import PersonDetector
from board.vision.spill.classifier import SpillClassifier
from board.vision.spill.detector import SpillDetector
from board.vision.spill.floor_change import FloorChangeDetector


def _drain_queue(q: queue.Queue) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    while True:
        try:
            items.append(q.get_nowait())
        except queue.Empty:
            break
    return items


def _wait_until(predicate, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    done = threading.Event()
    while time.monotonic() < deadline:
        if predicate():
            return
        done.wait(0.01)
    assert predicate(), "Timed out waiting for condition"


def _make_signed_cmd(
    auth: TokenAuthority,
    ctype: str,
    data: Dict[str, Any],
    cmd_id: int = 1,
    action_override: str | None = None,
) -> Dict[str, Any]:
    tok = serialize_token(
        auth.issue_token(
            plan_id="pln_wiring",
            action=action_override or ctype,
            tier=1,
            current_time=time.time(),
            ttl_s=10.0,
        )
    )
    return make_command(ctype, data, cmd_id=cmd_id, token=tok)


def test_allconfigs_instantiation_and_custom_audio_gesture_configs():
    cfg: AllConfigs = load_all_configs("demo", "config")

    # Vision modules accept AllConfigs & typed sub-configs
    person_det = PersonDetector(cfg)
    face_rec = FaceRecognizer(cfg)
    spill_det = SpillDetector(cfg, zones_cfg=cfg.zones)
    spill_det_inferred = SpillDetector(cfg)
    floor_chg = FloorChangeDetector(cfg.spill, zones_cfg=cfg.zones)
    spill_cls = SpillClassifier(cfg.spill.classifier)

    assert person_det.person_fps == cfg.vision.person.PERSON_FPS
    assert face_rec.face_thresh == cfg.vision.face.FACE_THRESH
    assert spill_det.zones_cfg is cfg.zones
    assert spill_det.layer1.grounding is not None
    assert spill_det.layer1.grounding.homography is not None
    assert spill_det.layer1.area_min == cfg.policy.thresholds.AREA_MIN
    assert spill_det.classifier.min_conf == cfg.spill.classifier.CLS_MIN_CONF
    assert spill_det_inferred.zones_cfg is cfg.zones
    assert floor_chg.grounding is not None
    assert spill_cls.input_size == cfg.spill.classifier.input

    # IO modules accept AllConfigs & IOConfig
    esp_all = ESP32Link(cfg)
    esp_io = ESP32Link(cfg.io)
    lidar_all = LidarProcessor(cfg)
    lidar_io = LidarProcessor(cfg.io)

    assert esp_all.port == cfg.io.esp32["port"]
    assert esp_io.baud == int(cfg.io.esp32["baud"])
    assert lidar_all.lidar_range_mm == float(cfg.io.lidar["LIDAR_RANGE_MM"])
    assert lidar_io.port == cfg.io.lidar["port"]

    # CommandsConfig / VoiceCommandRule dataclass support
    phrases = build_grammar_phrases(cfg.commands)
    assert "sa hay" in phrases
    assert "lights on" in phrases
    assert "set ac to twenty four" in phrases
    assert phrases[-1] == "[unk]"
    assert parse_command_intent("set ac to twenty four", cfg.commands) == ("ac_set", {"temp": 24})
    assert parse_command_intent("lights off", cfg.commands) == ("lamp", {"on": False})
    assert load_prompts_mapping(cfg.prompts)["ready"] == cfg.prompts.prompts["ready"]

    # Custom AudioASRConfig, AudioTTSConfig, AudioGestureConfig MUST NOT fall back to config/audio.yaml
    custom_audio = AudioConfig(
        asr=AudioASRConfig(
            model="/custom/vosk-model",
            WAKE_MIN_CONF=0.91,
            ASR_MIN_CONF=0.83,
            CMD_WINDOW_S=9.5,
            MUTE_TAIL_MS=750.0,
        ),
        tts=AudioTTSConfig(
            engine="piper",
            voice="/custom/voice.onnx",
            volume=0.42,
        ),
        gesture=AudioGestureConfig(
            model="/custom/gesture.task",
            input_width=256,
            GESTURE_STABLE_N=7,
            GESTURE_MIN_SCORE=0.77,
            HAND_MIN_PX=64,
        ),
    )
    custom_cfg = dataclasses.replace(cfg, audio=custom_audio)

    asr = ASREngine(custom_cfg)
    assert asr.model_path == "/custom/vosk-model"
    assert asr.wake_min_conf == pytest.approx(0.91)
    assert asr.asr_min_conf == pytest.approx(0.83)
    assert asr.cmd_window_s == pytest.approx(9.5)
    assert asr.mute_tail_s == pytest.approx(0.75)

    asr_direct = ASREngine(custom_audio.asr)
    assert asr_direct.model_path == "/custom/vosk-model"
    assert asr_direct.mute_tail_s == pytest.approx(0.75)

    tts = TTSEngine(custom_cfg)
    assert tts.voice_path == "/custom/voice.onnx"
    assert tts.volume == pytest.approx(0.42)
    assert tts.templates["ready"] == cfg.prompts.prompts["ready"]

    tts_direct = TTSEngine(custom_audio.tts)
    assert tts_direct.voice_path == "/custom/voice.onnx"
    assert tts_direct.volume == pytest.approx(0.42)

    gest = GestureLive(custom_cfg)
    assert gest.model_path == "/custom/gesture.task"
    assert gest.input_width == 256
    assert gest.stable_n == 7
    assert gest.min_score == pytest.approx(0.77)
    assert gest.hand_min_px == pytest.approx(64.0)

    gest_direct = GestureLive(custom_audio.gesture)
    assert gest_direct.stable_n == 7
    assert gest_direct.hand_min_px == pytest.approx(64.0)


def test_esp32_link_set_safe_idle_zero_serial_when_closed_or_unchanged():
    class _SpySerial:
        def __init__(self):
            self.writes: List[str] = []

        def write(self, data: bytes) -> int:
            self.writes.append(data.decode("utf-8"))
            return len(data)

        def flush(self) -> None:
            pass

    cfg = load_all_configs("demo", "config")

    # Closed serial (_serial=None) -> zero serial traffic or not_connected io_ack spam
    link_closed = ESP32Link(cfg)
    link_closed.set_safe_idle(True)
    assert link_closed.safe_idle is True
    assert link_closed.events() == []

    # Open serial -> sends lamp(False) + ring('safe_idle') once on False->True, nothing when unchanged
    ser = _SpySerial()
    link_open = ESP32Link(cfg, serial_port=ser)
    link_open.set_safe_idle(True)
    assert len(ser.writes) == 2
    assert json.loads(ser.writes[0])["cmd"] == "lamp"
    assert json.loads(ser.writes[0])["on"] is False
    assert json.loads(ser.writes[1])["cmd"] == "ring"
    assert json.loads(ser.writes[1])["state"] == "safe_idle"

    link_open.set_safe_idle(True)  # unchanged -> no new serial traffic
    assert len(ser.writes) == 2

    link_open.set_safe_idle(False)
    assert link_open.safe_idle is False
    assert len(ser.writes) == 2


def test_run_io_command_dispatch_and_safe_idle_sync(monkeypatch: pytest.MonkeyPatch):
    cfg = load_all_configs("demo", "config")
    secret = b"test-secret-key-32-bytes-long-00"
    auth = TokenAuthority(secret_key=secret, default_ttl_s=10.0)

    class _FakeSerial:
        def __init__(self):
            self.frames: List[Dict[str, Any]] = []
            self.in_waiting = 0

        def write(self, data: bytes) -> int:
            self.frames.append(json.loads(data.decode("utf-8")))
            return len(data)

        def flush(self) -> None:
            pass

        def close(self) -> None:
            pass

    fake_ser = _FakeSerial()
    created: List[ESP32Link] = []
    safe_idle_calls: List[bool] = []
    exec_calls: List[str] = []

    orig_init = ESP32Link.__init__

    def _wrapped_init(self, c=None, serial_port=None, authz=None, clock=None):
        orig_init(self, c, serial_port=fake_ser, authz=authz, clock=clock)
        created.append(self)

    orig_set_safe = ESP32Link.set_safe_idle
    orig_exec = ESP32Link.execute_command

    def _spy_safe(self, enabled: bool) -> None:
        safe_idle_calls.append(bool(enabled))
        orig_set_safe(self, enabled)

    def _spy_exec(self, cmd_msg, now=None):
        exec_calls.append(str(cmd_msg.get("type")))
        return orig_exec(self, cmd_msg, now=now)

    monkeypatch.setattr(ESP32Link, "__init__", _wrapped_init)
    monkeypatch.setattr(ESP32Link, "set_safe_idle", _spy_safe)
    monkeypatch.setattr(ESP32Link, "execute_command", _spy_exec)

    events_q: queue.Queue = queue.Queue()
    io_cmd_q: queue.Queue = queue.Queue()
    stop_event = threading.Event()

    t = threading.Thread(
        target=procs.run_io,
        args=(cfg, events_q, io_cmd_q, secret, stop_event, False),
        daemon=True,
    )
    t.start()
    try:
        _wait_until(lambda: len(created) == 1)
        esp = created[0]
        assert esp.safe_idle is True
        assert safe_idle_calls == []  # no redundant serial writes at startup when serial open

        # Rejected in safe_idle
        io_cmd_q.put(_make_signed_cmd(auth, "lamp", {"on": True}, cmd_id=1, action_override="lamp"))
        # Unchanged safe_idle ring -> execute_command called, set_safe_idle NOT called
        io_cmd_q.put(make_command("ring", {"state": "safe_idle"}, cmd_id=2))
        _wait_until(lambda: "ring" in exec_calls)
        assert safe_idle_calls == []

        # Transition safe_idle -> idle
        io_cmd_q.put(make_command("ring", {"state": "idle"}, cmd_id=3))
        _wait_until(lambda: safe_idle_calls == [False])
        assert esp.safe_idle is False

        # Authorized lamp(on=True) and ir_send dispatched via execute_command
        io_cmd_q.put(_make_signed_cmd(auth, "lamp", {"on": True}, cmd_id=4, action_override="lamp"))
        io_cmd_q.put(_make_signed_cmd(auth, "ir_send", {"code": "ac_24"}, cmd_id=5))
        _wait_until(lambda: "ir_send" in exec_calls)

        cmds_sent = [f["cmd"] for f in fake_ser.frames]
        assert "lamp" in cmds_sent
        assert "ir_send" in cmds_sent

        # Transition idle -> safe_idle
        io_cmd_q.put(make_command("ring", {"state": "safe_idle"}, cmd_id=6))
        _wait_until(lambda: safe_idle_calls == [False, True])
        assert esp.safe_idle is True
    finally:
        stop_event.set()
        t.join(timeout=2.0)


def test_run_audio_tts_asr_mute_guard_and_safe_idle(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    cfg = load_all_configs("demo", "config")
    secret = b"test-secret-key-32-bytes-long-00"
    auth = TokenAuthority(secret_key=secret, default_ttl_s=10.0)

    class _FakeRec:
        def __init__(self):
            self.accepted = 0
            self.resets = 0

        def AcceptWaveform(self, pcm: bytes) -> bool:
            self.accepted += 1
            return False

        def Result(self) -> str:
            return '{"text": ""}'

        def FinalResult(self) -> str:
            return '{"text": ""}'

        def Reset(self) -> None:
            self.resets += 1

    fake_rec = _FakeRec()
    created_asr: List[ASREngine] = []
    created_tts: List[TTSEngine] = []
    played: List[str] = []
    mute_seen_during_play: List[bool] = []

    orig_asr_init = ASREngine.__init__
    orig_tts_init = TTSEngine.__init__

    def _fake_asr_init(self, c=None, on_wake=None, source_mode=None):
        orig_asr_init(self, c, on_wake=on_wake, source_mode=source_mode)
        created_asr.append(self)

    def _fake_asr_start(self):
        self._rec = fake_rec
        self._running = True

    def _fake_tts_init(self, c=None, on_playback=None, authz=None):
        orig_tts_init(self, c, on_playback=on_playback, authz=authz)
        created_tts.append(self)

    def _fake_synth(self, text: str, out_wav: Path) -> None:
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        out_wav.write_bytes(b"RIFF")

    def _fake_play(self, wav_path: Path) -> None:
        mute_seen_during_play.append(created_asr[0].is_muted())
        played.append(wav_path.name)

    monkeypatch.setattr(ASREngine, "__init__", _fake_asr_init)
    monkeypatch.setattr(ASREngine, "start", _fake_asr_start)
    monkeypatch.setattr(TTSEngine, "__init__", _fake_tts_init)
    monkeypatch.setattr(TTSEngine, "_synthesize_to_wav", _fake_synth)
    monkeypatch.setattr(TTSEngine, "_play_wav", _fake_play)

    events_q: queue.Queue = queue.Queue()
    audio_q: queue.Queue = queue.Queue()
    audio_cmd_q: queue.Queue = queue.Queue()
    stop_event = threading.Event()

    t = threading.Thread(
        target=procs.run_audio,
        args=(cfg, events_q, audio_q, audio_cmd_q, secret, stop_event),
        daemon=True,
    )
    t.start()
    try:
        _wait_until(lambda: len(created_tts) == 1 and len(created_asr) == 1)
        asr = created_asr[0]
        tts = created_tts[0]
        assert tts._safe_idle is True
        assert tts._on_playback == asr.on_tts_playing

        # say rejected while in safe_idle
        audio_cmd_q.put(_make_signed_cmd(auth, "say", {"text": "Should fail", "prompt_id": "ok"}, cmd_id=1))
        # ring(idle) clears safe_idle
        audio_cmd_q.put(make_command("ring", {"state": "idle"}, cmd_id=2))
        _wait_until(lambda: tts._safe_idle is False)
        assert played == []

        # Set confirm mode + dispatch say
        audio_cmd_q.put(make_command("asr_mode", {"mode": "confirm"}, cmd_id=3))
        audio_cmd_q.put(_make_signed_cmd(auth, "say", {"text": "SAHAY is ready.", "prompt_id": "ready"}, cmd_id=4))

        _wait_until(lambda: len(played) == 1)
        assert mute_seen_during_play == [True]
        assert asr.mode == "confirm"
        assert asr.is_muted() is True  # still within 300 ms MUTE_TAIL_MS

        # Feed audio chunk while muted -> discarded by ASREngine (AcceptWaveform not called)
        pcm = np.ones(512, dtype=np.int16).tobytes()
        audio_q.put((time.time(), pcm))
        _wait_until(lambda: audio_q.empty())
        # Give loop one tick to process chunk
        threading.Event().wait(0.05)
        assert fake_rec.accepted == 0

        # Check say_done event emitted onto events_q
        evs = _drain_queue(events_q)
        say_done_evts = [e for e in evs if e.get("type") == "say_done"]
        assert len(say_done_evts) == 1
        assert say_done_evts[0]["data"]["ok"] is True
        assert say_done_evts[0]["data"]["prompt_id"] == "ready"

        # ring(safe_idle) re-engages tts._safe_idle
        audio_cmd_q.put(make_command("ring", {"state": "safe_idle"}, cmd_id=5))
        _wait_until(lambda: tts._safe_idle is True)
    finally:
        stop_event.set()
        t.join(timeout=2.0)


def test_run_gesture_enable_and_safe_idle_propagation(monkeypatch: pytest.MonkeyPatch):
    cfg = load_all_configs("demo", "config")
    secret = b"test-secret-key-32-bytes-long-00"
    auth = TokenAuthority(secret_key=secret, default_ttl_s=10.0)

    created_gest: List[GestureLive] = []
    processed_frames: List[float] = []

    orig_gest_init = GestureLive.__init__

    def _fake_gest_init(self, c=None, authz=None, source_mode=None):
        orig_gest_init(self, c, authz=authz, source_mode=source_mode)
        created_gest.append(self)

    def _fake_gest_start(self):
        self._running = True

    def _fake_gest_process(self, frame, ts=None):
        processed_frames.append(float(ts or 0.0))
        ev = self.process_recognition("Thumb_Up", 0.9, (10, 10, 60, 60), ts=float(ts or time.time()))
        return [ev] if ev is not None else []

    class _FakeFrameSrc:
        def __init__(self, mode="shared", shm_name="sahay_frame"):
            self._frame = np.zeros((240, 320, 3), dtype=np.uint8)
            self._seq = 0

        def read(self):
            self._seq += 1
            return self._frame, time.time(), self._seq

        def close(self):
            pass

    monkeypatch.setattr(GestureLive, "__init__", _fake_gest_init)
    monkeypatch.setattr(GestureLive, "start", _fake_gest_start)
    monkeypatch.setattr(GestureLive, "process", _fake_gest_process)
    monkeypatch.setattr(procs, "FrameSource", _FakeFrameSrc)

    events_q: queue.Queue = queue.Queue()
    gesture_cmd_q: queue.Queue = queue.Queue()
    stop_event = threading.Event()

    t = threading.Thread(
        target=procs.run_gesture,
        args=(cfg, events_q, gesture_cmd_q, secret, stop_event),
        daemon=True,
    )
    t.start()
    try:
        _wait_until(lambda: len(created_gest) == 1)
        gest = created_gest[0]
        assert gest._safe_idle is True
        assert gest.enabled is False

        # Rejected while in safe_idle
        gesture_cmd_q.put(_make_signed_cmd(auth, "gesture_enable", {"on": True}, cmd_id=1))
        gesture_cmd_q.put(make_command("ring", {"state": "idle"}, cmd_id=2))
        _wait_until(lambda: gest._safe_idle is False)
        assert gest.enabled is False

        # Accepted after ring(idle) -> updates gest.enabled and processes frames into confirm_input
        gesture_cmd_q.put(_make_signed_cmd(auth, "gesture_enable", {"on": True}, cmd_id=3))
        _wait_until(lambda: gest.enabled is True)

        def _has_confirm() -> bool:
            return any(
                e.get("type") == "confirm_input" and e["data"]["value"] == "yes"
                for e in list(events_q.queue)
            )

        _wait_until(_has_confirm)
        assert len(processed_frames) >= cfg.audio.gesture.GESTURE_STABLE_N

        # ring(safe_idle) resets safe_idle and disables gesture recognition
        gesture_cmd_q.put(make_command("ring", {"state": "safe_idle"}, cmd_id=4))
        _wait_until(lambda: gest._safe_idle is True and gest.enabled is False)
    finally:
        stop_event.set()
        t.join(timeout=2.0)


def test_run_vision_passes_zones_cfg_to_spill_detector(monkeypatch: pytest.MonkeyPatch):
    cfg = load_all_configs("demo", "config")
    captured_spill_dets: List[SpillDetector] = []

    orig_spill_init = SpillDetector.__init__

    def _spy_spill_init(self, c=None, zones_cfg=None, source_mode="shared", source_path=None):
        orig_spill_init(self, c, zones_cfg=zones_cfg, source_mode=source_mode, source_path=source_path)
        captured_spill_dets.append(self)

    class _FakeFrameSrc:
        def __init__(self, mode="shared", shm_name="sahay_frame"):
            self._frame = np.zeros((480, 640, 3), dtype=np.uint8)
            self._seq = 0

        def read(self):
            self._seq += 1
            return self._frame, time.time(), self._seq

        def close(self):
            pass

    monkeypatch.setattr("board.vision.spill.detector.SpillDetector.__init__", _spy_spill_init)
    monkeypatch.setattr("board.vision.person.PersonDetector.start", lambda self: None)
    monkeypatch.setattr("board.vision.person.PersonDetector.process", lambda self, f, ts: ([], []))
    monkeypatch.setattr("board.vision.face.FaceRecognizer.start", lambda self: None)
    monkeypatch.setattr("board.vision.spill.detector.SpillDetector.start", lambda self: None)
    monkeypatch.setattr(procs, "FrameSource", _FakeFrameSrc)

    events_q: queue.Queue = queue.Queue()
    stop_event = threading.Event()
    t = threading.Thread(
        target=procs.run_vision,
        args=(cfg, events_q, stop_event),
        daemon=True,
    )
    t.start()
    try:
        _wait_until(lambda: len(captured_spill_dets) == 1)
        det = captured_spill_dets[0]
        assert det.zones_cfg is cfg.zones
        assert det.layer1.grounding is not None
        assert det.layer1.grounding.homography is not None
    finally:
        stop_event.set()
        t.join(timeout=2.0)


def test_run_brain_broadcasts_ring_safe_idle_and_idle_to_all_output_queues(tmp_path: Path):
    cfg = load_all_configs("demo", "config")
    # Shorten boot-stable and dead-after timings in-memory for fast deterministic test
    fast_timings = dataclasses.replace(
        cfg.policy.timings,
        T_BOOT_STABLE=0.1,
        DEAD_AFTER_S=0.6,
        HEARTBEAT_S=0.1,
    )
    fast_policy = dataclasses.replace(cfg.policy, timings=fast_timings)
    fast_cfg = dataclasses.replace(cfg, policy=fast_policy)

    secret = b"test-secret-key-32-bytes-long-00"
    events_q: queue.Queue = queue.Queue()
    audio_cmd_q: queue.Queue = queue.Queue()
    io_cmd_q: queue.Queue = queue.Queue()
    gesture_cmd_q: queue.Queue = queue.Queue()
    stop_event = threading.Event()
    watched = ["p_io", "p_audio"]

    t = threading.Thread(
        target=procs.run_brain,
        args=(fast_cfg, events_q, audio_cmd_q, io_cmd_q, gesture_cmd_q, secret, stop_event, watched, str(tmp_path)),
        daemon=True,
    )
    t.start()
    try:
        # 1. Boot: safe_idle ring broadcast to all 3 output queues
        _wait_until(lambda: not io_cmd_q.empty() and not audio_cmd_q.empty() and not gesture_cmd_q.empty())
        boot_io = _drain_queue(io_cmd_q)
        boot_audio = _drain_queue(audio_cmd_q)
        boot_gest = _drain_queue(gesture_cmd_q)
        assert any(c["type"] == "ring" and c["data"]["state"] == "safe_idle" for c in boot_io)
        assert any(c["type"] == "ring" and c["data"]["state"] == "safe_idle" for c in boot_audio)
        assert any(c["type"] == "ring" and c["data"]["state"] == "safe_idle" for c in boot_gest)

        # 2. All boot self-test checks pass (§9.5 step 4), then keep heartbeats alive until
        #    T_BOOT_STABLE (0.1s) + watchdog check (0.5s) clears safe_idle
        for check, proc in BOOT_CHECKS.items():
            events_q.put(make_event("self_test", {"proc": proc, "check": check, "ok": True, "detail": ""}, source=proc, seq=0))
        cleared = {"done": False}
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and not cleared["done"]:
            for p in watched:
                events_q.put(make_event("heartbeat", {"proc": p, "loop_hz": 20.0}, source=p, seq=1))
            if any(c.get("type") == "ring" and c["data"].get("state") == "idle" for c in list(audio_cmd_q.queue)):
                cleared["done"] = True
                break
            threading.Event().wait(0.08)

        assert cleared["done"] is True
        # the announcement is queued just after the ring: wait for it before draining
        _wait_until(lambda: any(c.get("type") == "say" for c in list(audio_cmd_q.queue)))
        idle_io = _drain_queue(io_cmd_q)
        idle_audio = _drain_queue(audio_cmd_q)
        idle_gest = _drain_queue(gesture_cmd_q)
        assert any(c["type"] == "ring" and c["data"]["state"] == "idle" for c in idle_io)
        assert any(c["type"] == "ring" and c["data"]["state"] == "idle" for c in idle_audio)
        assert any(c["type"] == "ring" and c["data"]["state"] == "idle" for c in idle_gest)
        # boot_announce say command must follow ring(idle)
        say_cmds = [c for c in idle_audio if c["type"] == "say"]
        assert len(say_cmds) >= 1
        assert idle_audio.index(next(c for c in idle_audio if c["type"] == "ring" and c["data"]["state"] == "idle")) < idle_audio.index(say_cmds[0])

        # Verify verify_output_command in p_audio & p_gesture accepts the boot_announce say after ring(idle)
        auth_audio = TokenAuthority(secret_key=secret, default_ttl_s=fast_timings.TOKEN_TTL_S)
        in_safe_idle = True
        allowed_say = False
        for c in idle_audio:
            ok, _reason, in_safe_idle = procs.verify_output_command(c, auth_audio, in_safe_idle)
            if c["type"] == "say":
                allowed_say = ok
        assert in_safe_idle is False
        assert allowed_say is True

        # 3. Physical override pressed -> safe_idle broadcast to all 3 output queues
        events_q.put(make_event("override", {"pressed": True}, source="io.esp32", seq=99))
        _wait_until(
            lambda: any(c["type"] == "ring" and c["data"]["state"] == "safe_idle" for c in list(audio_cmd_q.queue))
            and any(c["type"] == "ring" and c["data"]["state"] == "safe_idle" for c in list(gesture_cmd_q.queue))
            and any(c["type"] == "ring" and c["data"]["state"] == "safe_idle" for c in list(io_cmd_q.queue))
        )
    finally:
        stop_event.set()
        t.join(timeout=2.0)

    # 4. Clean shutdown broadcasts ring('idle') to all 3 queues
    shut_io = _drain_queue(io_cmd_q)
    shut_audio = _drain_queue(audio_cmd_q)
    shut_gest = _drain_queue(gesture_cmd_q)
    assert any(c["type"] == "ring" and c["data"]["state"] == "idle" for c in shut_io)
    assert any(c["type"] == "ring" and c["data"]["state"] == "idle" for c in shut_audio)
    assert any(c["type"] == "ring" and c["data"]["state"] == "idle" for c in shut_gest)
