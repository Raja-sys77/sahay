"""common/schemas.py - Data schemas for SAHAY

Implements LocatedEvent, ActionPlan, ConfirmResult, AuditRecord
per SAHAY Master Brief Chapter 6.3.
"""

from __future__ import annotations
import json
from dataclasses import dataclass, asdict, field
from typing import List, Optional, Tuple, Literal

ALLOWED_TIERS = {1, 2, 3}
CONFIRM_OUTCOMES = {"confirmed", "declined", "timeout", "abandoned"}
CONFIRM_CHANNELS = {"voice", "gesture", "none"}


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
        if self.tier == 1 and not self.requires_confirmation:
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
        )

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_json(cls, json_str: str) -> AuditRecord:
        return cls.from_dict(json.loads(json_str))
