"""common/config.py - Config loaders and validators for SAHAY

Loads and validates:
- policy.yaml
- zones.yaml
- enrolled.yaml
per SAHAY Master Brief Chapter 6.6.
"""

from __future__ import annotations
import os
import yaml
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional, Tuple


class ConfigValidationError(Exception):
    """Raised when configuration fails schema or semantic validation."""
    pass


@dataclass(frozen=True)
class TimingsConfig:
    T_CONFIRM: float
    MAX_REPROMPT: int
    T_SUPPRESS: float
    T_VACANCY: float


@dataclass(frozen=True)
class ThresholdsConfig:
    AREA_MIN: float
    AREA_HUMAN_ONLY: float
    FACE_THRESH: float
    TEMP_HIGH: float
    TEMP_DWELL: float


@dataclass(frozen=True)
class QuietHoursConfig:
    start: str
    end: str


@dataclass(frozen=True)
class PolicyConfig:
    version: str
    timings: TimingsConfig
    thresholds: ThresholdsConfig
    limits: Dict[str, Any]
    quiet_hours: QuietHoursConfig
    tier_overrides: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ZoneConfig:
    name: str
    spoken_as: str
    polygon_mm: List[Tuple[float, float]]
    exclusion: bool


@dataclass(frozen=True)
class ZonesConfig:
    scan_id: str
    origin: Dict[str, float]
    camera_homography: List[List[float]]
    zones: Dict[str, ZoneConfig]


@dataclass(frozen=True)
class EnrolledPerson:
    id: str
    label: str
    embedding_file: str
    consented_on: str


@dataclass(frozen=True)
class EnrolledConfig:
    enrolled: List[EnrolledPerson]


def load_policy_yaml(path_or_str: str, is_content: bool = False) -> PolicyConfig:
    """Load and validate policy.yaml."""
    if is_content:
        data = yaml.safe_load(path_or_str)
    else:
        if not os.path.exists(path_or_str):
            raise ConfigValidationError(f"File not found: {path_or_str}")
        with open(path_or_str, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

    if not isinstance(data, dict):
        raise ConfigValidationError("policy.yaml must be a valid mapping")

    for req in ("version", "timings", "thresholds", "limits", "quiet_hours"):
        if req not in data:
            raise ConfigValidationError(f"policy.yaml missing required section: '{req}'")

    timings_raw = data["timings"]
    for req_t in ("T_CONFIRM", "MAX_REPROMPT", "T_SUPPRESS", "T_VACANCY"):
        if req_t not in timings_raw:
            raise ConfigValidationError(f"timings section missing required key: '{req_t}'")
        if timings_raw[req_t] < 0:
            raise ConfigValidationError(f"timing '{req_t}' must be non-negative")

    thresh_raw = data["thresholds"]
    for req_th in ("AREA_MIN", "AREA_HUMAN_ONLY", "FACE_THRESH", "TEMP_HIGH", "TEMP_DWELL"):
        if req_th not in thresh_raw:
            raise ConfigValidationError(f"thresholds section missing required key: '{req_th}'")
        if thresh_raw[req_th] < 0 and req_th != "TEMP_HIGH":
            raise ConfigValidationError(f"threshold '{req_th}' must be non-negative")

    limits_raw = data["limits"]
    if "PROMPT_CAP_PER_HOUR" not in limits_raw:
        raise ConfigValidationError("limits section missing 'PROMPT_CAP_PER_HOUR'")

    qh_raw = data["quiet_hours"]
    if "start" not in qh_raw or "end" not in qh_raw:
        raise ConfigValidationError("quiet_hours must contain 'start' and 'end'")

    return PolicyConfig(
        version=str(data["version"]),
        timings=TimingsConfig(
            T_CONFIRM=float(timings_raw["T_CONFIRM"]),
            MAX_REPROMPT=int(timings_raw["MAX_REPROMPT"]),
            T_SUPPRESS=float(timings_raw["T_SUPPRESS"]),
            T_VACANCY=float(timings_raw["T_VACANCY"]),
        ),
        thresholds=ThresholdsConfig(
            AREA_MIN=float(thresh_raw["AREA_MIN"]),
            AREA_HUMAN_ONLY=float(thresh_raw["AREA_HUMAN_ONLY"]),
            FACE_THRESH=float(thresh_raw["FACE_THRESH"]),
            TEMP_HIGH=float(thresh_raw["TEMP_HIGH"]),
            TEMP_DWELL=float(thresh_raw["TEMP_DWELL"]),
        ),
        limits=dict(limits_raw),
        quiet_hours=QuietHoursConfig(
            start=str(qh_raw["start"]),
            end=str(qh_raw["end"]),
        ),
        tier_overrides=dict(data.get("tier_overrides", {})),
    )


def load_zones_yaml(path_or_str: str, is_content: bool = False) -> ZonesConfig:
    """Load and validate zones.yaml."""
    if is_content:
        data = yaml.safe_load(path_or_str)
    else:
        if not os.path.exists(path_or_str):
            raise ConfigValidationError(f"File not found: {path_or_str}")
        with open(path_or_str, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

    if not isinstance(data, dict):
        raise ConfigValidationError("zones.yaml must be a valid mapping")

    for req in ("scan_id", "origin", "camera_homography", "zones"):
        if req not in data:
            raise ConfigValidationError(f"zones.yaml missing required section: '{req}'")

    if not isinstance(data["zones"], list):
        raise ConfigValidationError("zones.yaml 'zones' must be a list")

    zone_map = {}
    for z in data["zones"]:
        if not isinstance(z, dict):
            raise ConfigValidationError("Zone entry must be a dictionary")
        for req_k in ("name", "spoken_as", "polygon_mm", "exclusion"):
            if req_k not in z:
                raise ConfigValidationError(f"Zone entry missing required key: '{req_k}'")
        
        name = str(z["name"])
        poly = [tuple(p) for p in z["polygon_mm"]]
        if len(poly) < 3:
            raise ConfigValidationError(f"Zone '{name}' polygon must have at least 3 vertices")

        zone_map[name] = ZoneConfig(
            name=name,
            spoken_as=str(z["spoken_as"]),
            polygon_mm=poly,  # type: ignore
            exclusion=bool(z["exclusion"]),
        )

    return ZonesConfig(
        scan_id=str(data["scan_id"]),
        origin=dict(data["origin"]),
        camera_homography=[list(row) for row in data["camera_homography"]],
        zones=zone_map,
    )


def load_enrolled_yaml(path_or_str: str, is_content: bool = False) -> EnrolledConfig:
    """Load and validate enrolled.yaml."""
    if is_content:
        data = yaml.safe_load(path_or_str)
    else:
        if not os.path.exists(path_or_str):
            raise ConfigValidationError(f"File not found: {path_or_str}")
        with open(path_or_str, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

    if not isinstance(data, dict):
        raise ConfigValidationError("enrolled.yaml must be a valid mapping")

    if "enrolled" not in data or not isinstance(data["enrolled"], list):
        raise ConfigValidationError("enrolled.yaml must contain 'enrolled' list")

    persons = []
    for item in data["enrolled"]:
        for req in ("id", "label", "embedding_file", "consented_on"):
            if req not in item:
                raise ConfigValidationError(f"Enrolled person entry missing '{req}'")
        persons.append(EnrolledPerson(
            id=str(item["id"]),
            label=str(item["label"]),
            embedding_file=str(item["embedding_file"]),
            consented_on=str(item["consented_on"]),
        ))

    return EnrolledConfig(enrolled=persons)
