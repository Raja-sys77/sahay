"""tests/test_config.py - Tests for schemas, IPC contracts, and Stage 3 configuration loaders"""

import os
import pytest
from common.schemas import (
    LocatedEvent,
    ActionPlan,
    ConfirmResult,
    AuditRecord,
    ALLOWED_TIERS,
    EVENT_TYPES,
    COMMAND_TYPES,
    make_event,
    validate_event,
    make_command,
    validate_command,
)
from common.config import (
    load_policy_yaml,
    load_zones_yaml,
    load_enrolled_yaml,
    load_spill_yaml,
    load_vision_yaml,
    load_commands_yaml,
    load_prompts_yaml,
    load_audio_yaml,
    load_io_yaml,
    load_all_configs,
    ConfigValidationError,
)
from board.actuation.authz import TokenAuthority, serialize_token


def test_located_event_validation():
    evt = LocatedEvent(
        event_id="evt_01",
        ts="2026-12-03T12:00:00Z",
        type="floor_hazard",
        subtype="liquid",
        confidence=0.9,
        bbox=(10, 20, 100, 200),
        zone="near_door",
        zone_confidence=0.95,
        area_est_cm2=350.0,
    )
    assert evt.event_id == "evt_01"
    evt2 = LocatedEvent.from_json(evt.to_json())
    assert evt == evt2

    with pytest.raises(ValueError, match="event_id must not be empty"):
        LocatedEvent("", "2026-12-03T12:00:00Z", "floor_hazard", "liquid", 0.9, (10, 20, 100, 200), "near_door", 0.95, 350.0)

    with pytest.raises(ValueError, match="confidence must be between 0 and 1"):
        LocatedEvent("evt_02", "2026-12-03T12:00:00Z", "floor_hazard", "liquid", 1.5, (10, 20, 100, 200), "near_door", 0.95, 350.0)

    with pytest.raises(ValueError, match="zone must not be empty"):
        LocatedEvent("evt_03", "2026-12-03T12:00:00Z", "floor_hazard", "liquid", 0.9, (10, 20, 100, 200), "   ", 0.95, 350.0)


def test_action_plan_validation():
    plan = ActionPlan(
        plan_id="pln_01",
        event_id="evt_01",
        tier=1,
        action="lamp_on",
        prompt_text="Water near the door. Turn light on?",
        requires_confirmation=True,
        confirm_channels=["voice", "gesture"],
        timeout_s=20.0,
        max_reprompts=1,
        reason="Rule 7",
        action_args={"on": True},
        prompt_id="spill_ask",
    )
    assert plan.tier == 1
    assert ActionPlan.from_json(plan.to_json()) == plan

    # Tier 1 self-confirmed (Rule 5) is allowed
    plan_sc = ActionPlan(
        plan_id="pln_sc",
        event_id="evt_02",
        tier=1,
        action="ir_send",
        prompt_text="Setting AC to 24.",
        requires_confirmation=False,
        self_confirmed=True,
        confirm_channels=[],
        timeout_s=0.0,
        max_reprompts=0,
        reason="Rule 5",
        action_args={"code": "ac_24"},
        prompt_id="ac_set_done",
    )
    assert plan_sc.self_confirmed is True
    assert ActionPlan.from_json(plan_sc.to_json()) == plan_sc

    # Tier 1 without requires_confirmation and without self_confirmed must fail
    with pytest.raises(ValueError, match="Tier 1 action plan must require confirmation"):
        ActionPlan("pln_02", "evt_01", 1, "lamp_on", "Prompt?", False, ["voice"], 20.0, 1, "Invalid T1")

    with pytest.raises(ValueError, match="Tier 2 action plan cannot require confirmation"):
        ActionPlan("pln_03", "evt_01", 2, "lamp_on", None, True, [], 0.0, 0, "Invalid T2")

    with pytest.raises(ValueError, match="timeout_s cannot be negative"):
        ActionPlan("pln_04", "evt_01", 1, "lamp_on", "Prompt?", True, ["voice"], -5.0, 1, "Invalid timeout")


def test_stage3_ipc_envelopes():
    sample_events = {
        "person_present": {"count": 1, "boxes": [[10, 20, 100, 200]], "zone": "near_door", "conf": [0.9]},
        "person_absent": {"since_s": 3.2},
        "face_result": {"label": "resident", "person_id": "person_01", "name": "Kamala", "score": 0.55, "zone": "near_door", "checks": 1},
        "floor_hazard": {"zone": "near_door", "area_cm2": 500.0, "kind": "liquid", "conf": 0.85, "bbox": [10, 20, 30, 40], "persist_s": 3.1, "hazard_id": "hz_1"},
        "voice_command": {"intent": "ac_set", "slots": {"temp": 24}, "text": "set ac to twenty four", "conf": 0.9},
        "confirm_input": {"channel": "gesture", "value": "yes", "conf": 0.9},
        "say_done": {"prompt_id": "spill_ask", "ok": True, "duration_ms": 1200.0},
        "temp_reading": {"celsius": 31.2, "humidity": 55.0},
        "lidar_presence": {"present": True, "nearest_mm": 1500.0, "angle_deg": 10.0, "clusters": 1},
        "lidar_obstacle": {"zone": "walkway", "size_mm": 150.0, "distance_mm": 1200.0, "angle_deg": 5.0, "obstacle_id": "ob_1"},
        "override": {"pressed": True},
        "io_ack": {"cmd": "lamp", "ok": True, "cmd_id": 1},
        "heartbeat": {"proc": "p_vision", "loop_hz": 10.0},
        "fault": {"proc": "p_capture", "what": "no_frames", "detail": "5.0s"},
        "self_test": {"proc": "p_io", "check": "esp32_pong", "ok": True, "detail": "ESP32 answered ping"},
    }
    assert set(sample_events.keys()) == EVENT_TYPES
    for idx, (etype, data) in enumerate(sample_events.items()):
        msg = make_event(etype, data, source="test", seq=idx, ts=1764917000.0)
        ok, reason = validate_event(msg)
        assert ok, f"{etype} failed: {reason}"

    ok, _ = validate_event({"type": "floor_hazard", "ts": 1.0, "source": "x", "seq": 0, "data": {"zone": "a"}})
    assert ok is False

    auth = TokenAuthority()
    for ctype, data, needs_tok in [
        ("say", {"text": "Hello", "prompt_id": "ok"}, True),
        ("lamp", {"on": True}, True),
        ("ir_send", {"code": "ac_24"}, True),
        ("gesture_enable", {"on": True}, True),
        ("ring", {"state": "idle"}, False),
        ("asr_mode", {"mode": "wake"}, False),
    ]:
        tok = serialize_token(auth.issue_token("pln_1", ctype, 1)) if needs_tok else None
        cmd = make_command(ctype, data, cmd_id=1, token=tok)
        ok, reason = validate_command(cmd)
        assert ok, f"{ctype} failed: {reason}"

    assert set(COMMAND_TYPES) == {"say", "lamp", "ir_send", "gesture_enable", "ring", "asr_mode"}
    ok, _ = validate_command({"type": "lamp", "cmd_id": 1, "data": {"on": True}, "token": None})
    assert ok is False


def test_test_config_07_invalid_configs_rejected():
    """TEST-CONFIG-07: invalid configs are rejected with a clear message."""
    with pytest.raises(ConfigValidationError, match="missing required section"):
        load_policy_yaml("version: 1.1.0\ntimings:\n  T_CONFIRM: 20\n", is_content=True)

    negative_timing_yaml = """
    version: 1.1.0
    timings:
      T_CONFIRM: -10
      MAX_REPROMPT: 1
      T_SUPPRESS: 900
      T_VACANCY: 1200
    thresholds:
      AREA_MIN: 100
      AREA_HUMAN_ONLY: 2000
      TEMP_HIGH: 30
      TEMP_DWELL: 600
    limits:
      PROMPT_CAP_PER_HOUR: 6
    quiet_hours: off
    """
    with pytest.raises(ConfigValidationError, match="must be non-negative"):
        load_policy_yaml(negative_timing_yaml, is_content=True)

    invalid_zones_yaml = """
    calibration_id: calib_01
    homography: [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    zones:
      - name: invalid_poly
        spoken_as: "corridor"
        polygon_mm: [[0, 0], [100, 100]]
        exclusion: false
    """
    with pytest.raises(ConfigValidationError, match="polygon must have at least 3 vertices"):
        load_zones_yaml(invalid_zones_yaml, is_content=True)


def test_valid_config_files():
    policy = load_policy_yaml("config/policy.yaml")
    assert policy.version == "1.1.0"
    assert policy.profile == "prod"
    assert policy.timings.T_CONFIRM == 20.0
    assert policy.thresholds.AREA_MIN == 100.0
    assert policy.quiet_hours.enabled is True

    demo = load_policy_yaml("config/policy.demo.yaml")
    assert demo.profile == "demo"
    assert demo.timings.T_CONFIRM == 10.0
    assert demo.timings.T_SUPPRESS == 60.0
    assert demo.quiet_hours.enabled is False


def test_load_all_configs_with_fallback(tmp_path):
    # Populate a temp config dir with all 10 Stage 3 YAMLs (using enrolled.example.yaml fallback)
    with open("config/policy.yaml", "r", encoding="utf-8") as f:
        (tmp_path / "policy.yaml").write_text(f.read(), encoding="utf-8")
    with open("config/policy.demo.yaml", "r", encoding="utf-8") as f:
        (tmp_path / "policy.demo.yaml").write_text(f.read(), encoding="utf-8")

    (tmp_path / "zones.yaml").write_text(
        """
calibration_id: calib_test
image_size: [640, 480]
floor_markers_mm: [[0,0],[1500,0],[1500,1500],[0,1500]]
homography: [[1,0,0],[0,1,0],[0,0,1]]
reprojection_mm: {mean: 1.0, max: 2.0}
zones:
  - name: near_door
    spoken_as: "near the door"
    polygon_mm: [[0,0],[750,0],[750,750],[0,750]]
    walkway: true
    exclusion: false
  - name: private
    spoken_as: ""
    polygon_mm: [[2000,0],[2500,0],[2500,500],[2000,500]]
    walkway: false
    exclusion: true
""",
        encoding="utf-8",
    )
    (tmp_path / "spill.yaml").write_text(
        """
SPILL_FPS: 4
REF_FRAMES: 30
REF_REFRESH_S: 120
DIFF_T: 18
W_L: 1.0
W_AB: 1.5
W_GRAD: 1.0
GLOBAL_CHANGE_FRAC: 0.35
PERSIST_S: 3
PERSON_MASK_EXPAND: 0.15
classifier:
  enabled: true
  backend: tensorrt
  engine: models/spill/spill_cls_fp16.engine
  onnx: models/spill/spill_cls.onnx
  input: 128
  CLS_MIN_CONF: 0.6
  classes: [liquid, object, shadow_light]
""",
        encoding="utf-8",
    )
    (tmp_path / "vision.yaml").write_text(
        """
person:
  backend: tensorrt
  engine: models/yolox/yolox_nano_416_fp16.engine
  PERSON_FPS: 10
  PERSON_CONF: 0.45
  PERSON_NMS: 0.45
  T_ABSENT: 3
  COUNT_MEDIAN_N: 5
face:
  detector: models/face/face_detection_yunet_2022mar.onnx
  recognizer: models/face/face_recognition_sface_2021dec.onnx
  backend: cpu
  DET_SCORE: 0.8
  FACE_MIN_PX: 60
  DET_MIN_INPUT_PX: 64
  FACE_THRESH: 0.363
  FACE_RECHECK_S: 1
  FACE_MAX_CHECKS: 10
  UNKNOWN_CONFIRM_N: 3
""",
        encoding="utf-8",
    )
    (tmp_path / "enrolled.example.yaml").write_text(
        """
enrolled:
  - id: person_01
    name: "Kamala"
    role: resident
    embedding_file: emb/person_01.npy
    consented_on: "2026-12-02"
    consent_ref: "C-001"
""",
        encoding="utf-8",
    )
    (tmp_path / "commands.yaml").write_text(
        """
wake: ["sahay"]
confirm_yes: ["yes", "haan"]
confirm_no: ["no", "nahi"]
commands:
  - phrases: ["lights on"]
    intent: lamp
    slots: {on: true}
  - pattern: "set (ac|a c) to {temp}"
    intent: ac_set
    slots: {temp: number_18_28}
""",
        encoding="utf-8",
    )
    (tmp_path / "prompts.yaml").write_text(
        """
spill_ask: "There may be water {zone}. Shall I turn the light on?"
ok: "Okay."
""",
        encoding="utf-8",
    )
    (tmp_path / "audio.yaml").write_text(
        """
asr:
  model: models/vosk/vosk-model-small-en-us-0.15
  WAKE_MIN_CONF: 0.7
  ASR_MIN_CONF: 0.6
  CMD_WINDOW_S: 5
  MUTE_TAIL_MS: 300
tts:
  engine: piper
  voice: models/piper/en_US-lessac-medium.onnx
  volume: 0.9
gesture:
  model: models/gesture/gesture_recognizer.task
  input_width: 320
  GESTURE_STABLE_N: 5
  GESTURE_MIN_SCORE: 0.6
  HAND_MIN_PX: 40
""",
        encoding="utf-8",
    )
    (tmp_path / "io.yaml").write_text(
        """
camera: {device: /dev/video0, width: 640, height: 480, fps: 30, fourcc: MJPG}
audio_in: {device: default, rate: 16000, chunk: 512}
audio_out: {device: default}
esp32: {port: /dev/ttyUSB0, baud: 115200, ping_s: 1, ack_timeout_s: 1}
lidar: {enabled: true, port: /dev/ttyUSB1, LIDAR_RANGE_MM: 4000, LIDAR_DIFF_MM: 150, OBSTACLE_MIN_MM: 80, OBSTACLE_PERSIST_S: 5}
ir_codes: [ac_on, ac_off, ac_25]
ring: {leds: 12, brightness: 0.3, idle_glow: false}
""",
        encoding="utf-8",
    )

    prod_cfg = load_all_configs(profile="prod", config_dir=str(tmp_path))
    demo_cfg = load_all_configs(profile="demo", config_dir=str(tmp_path))
    assert prod_cfg.policy.profile == "prod"
    assert demo_cfg.policy.profile == "demo"
    assert prod_cfg.enrolled.enrolled[0].name == "Kamala"
    assert prod_cfg.zones.zones["near_door"].walkway is True


def test_conflict_window_comes_from_policy_config():
    """#10: the yes/no conflict window (§8.3) is read from policy.yaml, not hard-coded."""
    from board.brain.adapter import BrainAdapter

    for path in ("config/policy.yaml", "config/policy.demo.yaml"):
        assert load_policy_yaml(path).timings.CONFLICT_WINDOW_S == 0.5

    base = open("config/policy.demo.yaml", encoding="utf-8").read()
    changed = load_policy_yaml(base.replace("CONFLICT_WINDOW_S: 0.5", "CONFLICT_WINDOW_S: 1.25"), is_content=True)
    adapter = BrainAdapter(policy_cfg=changed)
    assert adapter.fsm._conflict_window_s == 1.25

    with pytest.raises(ConfigValidationError, match="CONFLICT_WINDOW_S"):
        load_policy_yaml(base.replace("  CONFLICT_WINDOW_S: 0.5\n", ""), is_content=True)
    with pytest.raises(ConfigValidationError, match="must be > 0"):
        load_policy_yaml(base.replace("CONFLICT_WINDOW_S: 0.5", "CONFLICT_WINDOW_S: 0"), is_content=True)


def test_run_brain_uses_configured_conflict_window(monkeypatch, tmp_path):
    """The real runtime wiring (procs.run_brain) passes CONFLICT_WINDOW_S to the brain adapter."""
    import dataclasses
    import queue
    import threading

    from board.brain import adapter as adapter_mod
    from board.runtime import procs
    from common.config import load_all_configs

    cfg = load_all_configs("demo", "config")
    timings = dataclasses.replace(cfg.policy.timings, CONFLICT_WINDOW_S=1.75)
    cfg = dataclasses.replace(cfg, policy=dataclasses.replace(cfg.policy, timings=timings))

    seen = []
    orig_init = adapter_mod.BrainAdapter.__init__

    def _spy(self, *a, **k):
        orig_init(self, *a, **k)
        seen.append(self.fsm._conflict_window_s)

    monkeypatch.setattr(adapter_mod.BrainAdapter, "__init__", _spy)
    stop = threading.Event()
    stop.set()  # run_brain builds the adapter, then exits its loop at once
    procs.run_brain(cfg, queue.Queue(), queue.Queue(), queue.Queue(), queue.Queue(), b"k" * 32, stop, [], str(tmp_path))
    assert seen == [1.75]
