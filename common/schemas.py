"""common/schemas.py - Data schemas and Stage 3 IPC contracts for SAHAY

Implements:
- LocatedEvent, ActionPlan, ConfirmResult, AuditRecord (backward compatible)
- Stage 3 IPC Event & Command envelopes and validators (Spec §10.1-10.3)
"""

from __future__ import annotations
import json
import time
from dataclasses import dataclass, asdict, field
from typing import Any, Dict, List, Optional, Tuple

CONTRACT_VERSION = "1.1"
ALLOWED_TIERS = {1, 2, 3}
CONFIRM_OUTCOMES = {"confirmed", "declined", "timeout", "abandoned", "cancelled"}
CONFIRM_CHANNELS = {"voice", "gesture", "none"}

EVENT_TYPES = {
    "person_present",
    "person_absent",
    "face_result",
    "floor_hazard",
    "voice_command",
    "confirm_input",
    "say_done",
    "temp_reading",
    "lidar_presence",
    "lidar_obstacle",
    "override",
    "io_ack",
    "heartbeat",
    "fault",
    "self_test",  # boot self-test result (§9.5 step 4). Proposed addition to §10.2; not yet in spec §10.4
}

TOKEN_REQUIRED_COMMANDS = {"say", "lamp", "ir_send", "gesture_enable"}
NO_TOKEN_COMMANDS = {"ring", "asr_mode"}
COMMAND_TYPES = TOKEN_REQUIRED_COMMANDS | NO_TOKEN_COMMANDS

VALID_RING_STATES = {"idle", "listening", "asking", "confirmed", "cancelled", "safe_idle"}
VALID_ASR_MODES = {"wake", "confirm"}
VALID_VOICE_INTENTS = {"lamp", "ac_power", "ac_set", "ask_temp", "stop"}
VALID_FACE_LABELS = {"resident", "helper", "unknown"}
VALID_HAZARD_KINDS = {"liquid", "object", "unknown"}


def _is_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _is_opt_str(val: Any) -> bool:
    return val is None or isinstance(val, str)


def _is_opt_num(val: Any) -> bool:
    return val is None or _is_num(val)


@dataclass(frozen=True)
class LocatedEvent:
    event_id: str
    ts: str
    type: str
    subtype: str
    confidence: float
    bbox: Tuple[int, int, int, int]
    zone: str
    zone_confidence: float
    area_est_cm2: float

    def __post_init__(self):
        if not self.event_id or not self.event_id.strip():
            raise ValueError("event_id must not be empty")
        if not self.zone or not self.zone.strip():
            raise ValueError("zone must not be empty")
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError(f"confidence must be between 0 and 1, got {self.confidence}")
        if not (0.0 <= self.zone_confidence <= 1.0):
            raise ValueError(f"zone_confidence must be between 0 and 1, got {self.zone_confidence}")
        if self.area_est_cm2 < 0:
            raise ValueError(f"area_est_cm2 must be non-negative, got {self.area_est_cm2}")
        if len(self.bbox) != 4:
            raise ValueError(f"bbox must be 4 elements (x, y, w, h), got {self.bbox}")

    def to_dict(self) -> dict:
        d = asdict(self)
        d["bbox"] = list(self.bbox)
        return d

    @classmethod
    def from_dict(cls, data: dict) -> LocatedEvent:
        return cls(
            event_id=str(data["event_id"]),
            ts=str(data["ts"]),
            type=str(data["type"]),
            subtype=str(data.get("subtype", "")),
            confidence=float(data["confidence"]),
            bbox=tuple(int(x) for x in data["bbox"]),  # type: ignore
            zone=str(data["zone"]),
            zone_confidence=float(data["zone_confidence"]),
            area_est_cm2=float(data.get("area_est_cm2", 0.0)),
        )

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_json(cls, json_str: str) -> LocatedEvent:
        return cls.from_dict(json.loads(json_str))


@dataclass(frozen=True)
class ActionPlan:
    plan_id: str
    event_id: str
    tier: int
    action: str
    prompt_text: Optional[str]
    requires_confirmation: bool
    confirm_channels: List[str]
    timeout_s: float
    max_reprompts: int
    reason: str
    action_args: Dict[str, Any] = field(default_factory=dict)
    prompt_id: Optional[str] = None
    policy_version: str = "1.1.0"
    self_confirmed: bool = False

    def __post_init__(self):
        if not self.plan_id or not self.plan_id.strip():
            raise ValueError("plan_id must not be empty")
        if not self.event_id or not self.event_id.strip():
            raise ValueError("event_id must not be empty")
        if self.tier not in ALLOWED_TIERS:
            raise ValueError(f"Invalid tier {self.tier}, must be one of {ALLOWED_TIERS}")
        if self.timeout_s < 0:
            raise ValueError(f"timeout_s cannot be negative, got {self.timeout_s}")
        if self.max_reprompts < 0:
            raise ValueError(f"max_reprompts cannot be negative, got {self.max_reprompts}")
        if self.tier == 1 and not self.requires_confirmation and not self.self_confirmed:
            raise ValueError("Tier 1 action plan must require confirmation")
        if self.tier == 2 and self.requires_confirmation:
            raise ValueError("Tier 2 action plan cannot require confirmation")
        for ch in self.confirm_channels:
            if ch not in CONFIRM_CHANNELS:
                raise ValueError(f"Unknown confirm channel: {ch}")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> ActionPlan:
        return cls(
            plan_id=str(data["plan_id"]),
            event_id=str(data["event_id"]),
            tier=int(data["tier"]),
            action=str(data["action"]),
            prompt_text=data.get("prompt_text"),
            requires_confirmation=bool(data["requires_confirmation"]),
            confirm_channels=list(data.get("confirm_channels", [])),
            timeout_s=float(data.get("timeout_s", 0.0)),
            max_reprompts=int(data.get("max_reprompts", 0)),
            reason=str(data.get("reason", "")),
            action_args=dict(data.get("action_args", {})),
            prompt_id=data.get("prompt_id"),
            policy_version=str(data.get("policy_version", "1.1.0")),
            self_confirmed=bool(data.get("self_confirmed", False)),
        )

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_json(cls, json_str: str) -> ActionPlan:
        return cls.from_dict(json.loads(json_str))


@dataclass(frozen=True)
class ConfirmResult:
    plan_id: str
    outcome: str
    channel: str
    latency_ms: float

    def __post_init__(self):
        if not self.plan_id or not self.plan_id.strip():
            raise ValueError("plan_id must not be empty")
        if self.outcome not in CONFIRM_OUTCOMES:
            raise ValueError(f"Unknown outcome {self.outcome}, must be one of {CONFIRM_OUTCOMES}")
        if self.channel not in CONFIRM_CHANNELS:
            raise ValueError(f"Unknown channel {self.channel}, must be one of {CONFIRM_CHANNELS}")
        if self.latency_ms < 0:
            raise ValueError(f"latency_ms cannot be negative, got {self.latency_ms}")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> ConfirmResult:
        return cls(
            plan_id=str(data["plan_id"]),
            outcome=str(data["outcome"]),
            channel=str(data["channel"]),
            latency_ms=float(data["latency_ms"]),
        )

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_json(cls, json_str: str) -> ConfirmResult:
        return cls.from_dict(json.loads(json_str))


@dataclass(frozen=True)
class AuditRecord:
    ts: str
    event_id: str
    plan_id: str
    tier: int
    action: str
    confirmed_by: str
    executed: bool
    result: str
    policy_version: str
    rule: Optional[int] = None
    zone: Optional[str] = None
    outcome: Optional[str] = None
    reprompts: int = 0
    latency_ms: Optional[Dict[str, float]] = None
    profile: Optional[str] = None

    def __post_init__(self):
        if self.tier not in ALLOWED_TIERS:
            raise ValueError(f"Invalid tier {self.tier}, must be one of {ALLOWED_TIERS}")
        if not self.ts:
            raise ValueError("Timestamp ts cannot be empty")
        if not self.event_id:
            raise ValueError("event_id cannot be empty")
        if not self.plan_id:
            raise ValueError("plan_id cannot be empty")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> AuditRecord:
        lat = data.get("latency_ms")
        lat_dict = {str(k): float(v) for k, v in lat.items()} if isinstance(lat, dict) else None
        rule_val = data.get("rule")
        return cls(
            ts=str(data["ts"]),
            event_id=str(data["event_id"]),
            plan_id=str(data["plan_id"]),
            tier=int(data["tier"]),
            action=str(data["action"]),
            confirmed_by=str(data.get("confirmed_by", "none")),
            executed=bool(data["executed"]),
            result=str(data.get("result", "")),
            policy_version=str(data.get("policy_version", "1.0.0")),
            rule=int(rule_val) if rule_val is not None else None,
            zone=data.get("zone"),
            outcome=data.get("outcome"),
            reprompts=int(data.get("reprompts", 0)),
            latency_ms=lat_dict,
            profile=data.get("profile"),
        )

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_json(cls, json_str: str) -> AuditRecord:
        return cls.from_dict(json.loads(json_str))


def make_event(
    event_type: str,
    data: Dict[str, Any],
    source: str,
    seq: int = 0,
    ts: Optional[float] = None,
) -> Dict[str, Any]:
    """Build a Stage 3 event envelope (§10.1) and validate it."""
    msg = {
        "type": event_type,
        "ts": float(time.time() if ts is None else ts),
        "source": str(source),
        "seq": int(seq),
        "data": dict(data),
    }
    ok, reason = validate_event(msg)
    if not ok:
        raise ValueError(f"Invalid event '{event_type}': {reason}")
    return msg


def validate_event(msg: Any) -> Tuple[bool, str]:
    """Validate a Stage 3 event envelope and type-specific data fields (§10.1-10.2)."""
    if not isinstance(msg, dict):
        return False, "event must be a dict"
    for key in ("type", "ts", "source", "seq", "data"):
        if key not in msg:
            return False, f"missing envelope key '{key}'"

    etype = msg["type"]
    if not isinstance(etype, str) or etype not in EVENT_TYPES:
        return False, f"unknown event type '{etype}'"
    if not _is_num(msg["ts"]):
        return False, "ts must be numeric"
    if not isinstance(msg["source"], str) or not msg["source"].strip():
        return False, "source must be non-empty str"
    if not isinstance(msg["seq"], int) or isinstance(msg["seq"], bool) or msg["seq"] < 0:
        return False, "seq must be non-negative int"
    data = msg["data"]
    if not isinstance(data, dict):
        return False, "data must be a dict"

    if etype == "person_present":
        for k in ("count", "boxes", "zone", "conf"):
            if k not in data:
                return False, f"person_present missing '{k}'"
        if not isinstance(data["count"], int) or isinstance(data["count"], bool) or data["count"] < 0:
            return False, "person_present.count must be non-negative int"
        if not isinstance(data["boxes"], list):
            return False, "person_present.boxes must be a list"
        for b in data["boxes"]:
            if not isinstance(b, (list, tuple)) or len(b) != 4 or not all(_is_num(v) for v in b):
                return False, "person_present.boxes entries must be [x,y,w,h]"
        if not _is_opt_str(data["zone"]):
            return False, "person_present.zone must be str or None"
        if not isinstance(data["conf"], list) or not all(_is_num(c) for c in data["conf"]):
            return False, "person_present.conf must be list[float]"
        return True, "ok"

    if etype == "person_absent":
        if "since_s" not in data or not _is_num(data["since_s"]) or data["since_s"] < 0:
            return False, "person_absent.since_s must be non-negative float"
        return True, "ok"

    if etype == "face_result":
        for k in ("label", "person_id", "name", "score", "zone", "checks"):
            if k not in data:
                return False, f"face_result missing '{k}'"
        if data["label"] not in VALID_FACE_LABELS:
            return False, f"face_result.label invalid: {data['label']}"
        if not _is_opt_str(data["person_id"]) or not _is_opt_str(data["name"]) or not _is_opt_str(data["zone"]):
            return False, "face_result person_id/name/zone must be str or None"
        if not _is_num(data["score"]):
            return False, "face_result.score must be numeric"
        if not isinstance(data["checks"], int) or isinstance(data["checks"], bool) or data["checks"] < 0:
            return False, "face_result.checks must be non-negative int"
        return True, "ok"

    if etype == "floor_hazard":
        for k in ("zone", "area_cm2", "kind", "conf", "bbox", "persist_s", "hazard_id"):
            if k not in data:
                return False, f"floor_hazard missing '{k}'"
        if not _is_opt_str(data["zone"]):
            return False, "floor_hazard.zone must be str or None"
        if not _is_num(data["area_cm2"]) or data["area_cm2"] < 0:
            return False, "floor_hazard.area_cm2 must be non-negative float"
        if data["kind"] not in VALID_HAZARD_KINDS:
            return False, f"floor_hazard.kind invalid: {data['kind']}"
        if not _is_opt_num(data["conf"]):
            return False, "floor_hazard.conf must be float or None"
        bbox = data["bbox"]
        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4 or not all(_is_num(v) for v in bbox):
            return False, "floor_hazard.bbox must be [x,y,w,h]"
        if not _is_num(data["persist_s"]) or data["persist_s"] < 0:
            return False, "floor_hazard.persist_s must be non-negative float"
        if not isinstance(data["hazard_id"], str) or not data["hazard_id"]:
            return False, "floor_hazard.hazard_id must be non-empty str"
        if "cleared" in data and not isinstance(data["cleared"], bool):
            return False, "floor_hazard.cleared must be bool"
        return True, "ok"

    if etype == "voice_command":
        for k in ("intent", "slots", "text", "conf"):
            if k not in data:
                return False, f"voice_command missing '{k}'"
        if data["intent"] not in VALID_VOICE_INTENTS:
            return False, f"voice_command.intent invalid: {data['intent']}"
        if not isinstance(data["slots"], dict):
            return False, "voice_command.slots must be dict"
        if not isinstance(data["text"], str):
            return False, "voice_command.text must be str"
        if not _is_num(data["conf"]):
            return False, "voice_command.conf must be numeric"
        return True, "ok"

    if etype == "confirm_input":
        for k in ("channel", "value", "conf"):
            if k not in data:
                return False, f"confirm_input missing '{k}'"
        if data["channel"] not in {"voice", "gesture"}:
            return False, f"confirm_input.channel invalid: {data['channel']}"
        if data["value"] not in {"yes", "no"}:
            return False, f"confirm_input.value invalid: {data['value']}"
        if not _is_num(data["conf"]):
            return False, "confirm_input.conf must be numeric"
        return True, "ok"

    if etype == "say_done":
        for k in ("prompt_id", "ok", "duration_ms"):
            if k not in data:
                return False, f"say_done missing '{k}'"
        if not _is_opt_str(data["prompt_id"]):
            return False, "say_done.prompt_id must be str or None"
        if not isinstance(data["ok"], bool):
            return False, "say_done.ok must be bool"
        if not _is_num(data["duration_ms"]) or data["duration_ms"] < 0:
            return False, "say_done.duration_ms must be non-negative float"
        return True, "ok"

    if etype == "temp_reading":
        for k in ("celsius", "humidity"):
            if k not in data or not _is_num(data[k]):
                return False, f"temp_reading.{k} must be numeric"
        return True, "ok"

    if etype == "lidar_presence":
        for k in ("present", "nearest_mm", "angle_deg", "clusters"):
            if k not in data:
                return False, f"lidar_presence missing '{k}'"
        if not isinstance(data["present"], bool):
            return False, "lidar_presence.present must be bool"
        if not _is_opt_num(data["nearest_mm"]) or not _is_opt_num(data["angle_deg"]):
            return False, "lidar_presence nearest_mm/angle_deg must be numeric or None"
        if not isinstance(data["clusters"], int) or isinstance(data["clusters"], bool) or data["clusters"] < 0:
            return False, "lidar_presence.clusters must be non-negative int"
        return True, "ok"

    if etype == "lidar_obstacle":
        for k in ("zone", "size_mm", "distance_mm", "angle_deg", "obstacle_id"):
            if k not in data:
                return False, f"lidar_obstacle missing '{k}'"
        if not isinstance(data["zone"], str) or not data["zone"]:
            return False, "lidar_obstacle.zone must be non-empty str"
        for num_k in ("size_mm", "distance_mm", "angle_deg"):
            if not _is_num(data[num_k]):
                return False, f"lidar_obstacle.{num_k} must be numeric"
        if not isinstance(data["obstacle_id"], str) or not data["obstacle_id"]:
            return False, "lidar_obstacle.obstacle_id must be non-empty str"
        if "cleared" in data and not isinstance(data["cleared"], bool):
            return False, "lidar_obstacle.cleared must be bool"
        return True, "ok"

    if etype == "override":
        if "pressed" not in data or not isinstance(data["pressed"], bool):
            return False, "override.pressed must be bool"
        return True, "ok"

    if etype == "io_ack":
        for k in ("cmd", "ok", "cmd_id"):
            if k not in data:
                return False, f"io_ack missing '{k}'"
        if not isinstance(data["cmd"], str) or not data["cmd"]:
            return False, "io_ack.cmd must be non-empty str"
        if not isinstance(data["ok"], bool):
            return False, "io_ack.ok must be bool"
        if not isinstance(data["cmd_id"], int) or isinstance(data["cmd_id"], bool):
            return False, "io_ack.cmd_id must be int"
        if "err" in data and not _is_opt_str(data["err"]):
            return False, "io_ack.err must be str or None"
        return True, "ok"

    if etype == "heartbeat":
        for k in ("proc", "loop_hz"):
            if k not in data:
                return False, f"heartbeat missing '{k}'"
        if not isinstance(data["proc"], str) or not data["proc"]:
            return False, "heartbeat.proc must be non-empty str"
        if not _is_num(data["loop_hz"]) or data["loop_hz"] < 0:
            return False, "heartbeat.loop_hz must be non-negative float"
        return True, "ok"

    if etype == "self_test":
        for k in ("proc", "check", "ok", "detail"):
            if k not in data:
                return False, f"self_test missing '{k}'"
        for str_k in ("proc", "check", "detail"):
            if not isinstance(data[str_k], str):
                return False, f"self_test.{str_k} must be str"
        if not isinstance(data["ok"], bool):
            return False, "self_test.ok must be bool"
        return True, "ok"

    if etype == "fault":
        for k in ("proc", "what", "detail"):
            if k not in data:
                return False, f"fault missing '{k}'"
        for str_k in ("proc", "what", "detail"):
            if not isinstance(data[str_k], str):
                return False, f"fault.{str_k} must be str"
        return True, "ok"

    return False, f"unhandled event type '{etype}'"


def make_command(
    cmd_type: str,
    data: Dict[str, Any],
    cmd_id: int,
    token: Optional[Dict[str, Any]] = None,
    source: str = "brain",
    seq: Optional[int] = None,
    ts: Optional[float] = None,
) -> Dict[str, Any]:
    """Build a Stage 3 command envelope (§10.3) and validate it."""
    msg = {
        "type": cmd_type,
        "ts": float(time.time() if ts is None else ts),
        "source": str(source),
        "seq": int(cmd_id if seq is None else seq),
        "cmd_id": int(cmd_id),
        "data": dict(data),
        "token": token,
    }
    ok, reason = validate_command(msg)
    if not ok:
        raise ValueError(f"Invalid command '{cmd_type}': {reason}")
    return msg


def validate_command(msg: Any) -> Tuple[bool, str]:
    """Validate a Stage 3 command envelope (§10.3)."""
    if not isinstance(msg, dict):
        return False, "command must be a dict"
    for key in ("type", "cmd_id", "data"):
        if key not in msg:
            return False, f"missing command key '{key}'"

    ctype = msg["type"]
    if not isinstance(ctype, str) or ctype not in COMMAND_TYPES:
        return False, f"unknown command type '{ctype}'"
    if not isinstance(msg["cmd_id"], int) or isinstance(msg["cmd_id"], bool) or msg["cmd_id"] < 0:
        return False, "cmd_id must be non-negative int"
    data = msg["data"]
    if not isinstance(data, dict):
        return False, "data must be a dict"

    token = msg.get("token")
    if ctype in TOKEN_REQUIRED_COMMANDS:
        if not isinstance(token, dict):
            return False, f"command '{ctype}' requires serialized AuthToken dict"
        for tk in ("token_id", "plan_id", "action", "tier", "issued_at", "expires_at", "signature"):
            if tk not in token:
                return False, f"token missing '{tk}'"
    elif token is not None and not isinstance(token, dict):
        return False, "token must be dict or None"

    if ctype == "say":
        if "text" not in data or not isinstance(data["text"], str):
            return False, "say.text must be str"
        if "prompt_id" in data and not _is_opt_str(data["prompt_id"]):
            return False, "say.prompt_id must be str or None"
        return True, "ok"

    if ctype == "asr_mode":
        if data.get("mode") not in VALID_ASR_MODES:
            return False, f"asr_mode.mode invalid: {data.get('mode')}"
        return True, "ok"

    if ctype == "ring":
        if data.get("state") not in VALID_RING_STATES:
            return False, f"ring.state invalid: {data.get('state')}"
        return True, "ok"

    if ctype in {"lamp", "gesture_enable"}:
        if "on" not in data or not isinstance(data["on"], bool):
            return False, f"{ctype}.on must be bool"
        return True, "ok"

    if ctype == "ir_send":
        if "code" not in data or not isinstance(data["code"], str) or not data["code"].strip():
            return False, "ir_send.code must be non-empty str"
        return True, "ok"

    return False, f"unhandled command type '{ctype}'"
