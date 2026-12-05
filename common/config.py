"""common/config.py - Config loaders and validators for SAHAY

Loads and validates all Stage 3 YAML configuration files (Spec §2.2 & §17):
- policy.yaml / policy.demo.yaml
- zones.yaml
- spill.yaml
- vision.yaml
- enrolled.yaml (or enrolled.example.yaml fallback)
- commands.yaml
- prompts.yaml
- audio.yaml
- io.yaml
"""

from __future__ import annotations
import os
import yaml
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional, Tuple


class ConfigValidationError(Exception):
    """Raised when configuration fails schema or semantic validation."""
    pass


def _load_yaml_source(path_or_str: str, is_content: bool = False) -> Any:
    if is_content:
        data = yaml.safe_load(path_or_str)
    else:
        if not os.path.exists(path_or_str):
            raise ConfigValidationError(f"File not found: {path_or_str}")
        with open(path_or_str, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
    return data


@dataclass(frozen=True)
class TimingsConfig:
    T_CONFIRM: float
    MAX_REPROMPT: int
    T_SUPPRESS: float
    T_VACANCY: float
    CONFLICT_WINDOW_S: float  # yes/no within this window -> treated as no (§8.3)
    T_MANUAL_HOLD: float = 1800.0
    T_GREET: float = 1800.0
    T_BOOT_STABLE: float = 30.0
    TOKEN_TTL_S: float = 2.0
    HEARTBEAT_S: float = 1.0
    DEAD_AFTER_S: float = 3.0
    BOOT_LOAD_MAX_S: float = 60.0  # a process that never heartbeats is dead after this


@dataclass(frozen=True)
class ThresholdsConfig:
    AREA_MIN: float
    AREA_HUMAN_ONLY: float
    FACE_THRESH: float
    TEMP_HIGH: float
    TEMP_DWELL: float
    AC_TARGET: int = 25


@dataclass(frozen=True)
class QuietHoursConfig:
    start: str = "22:00"
    end: str = "06:00"
    enabled: bool = True


@dataclass(frozen=True)
class FeaturesConfig:
    lamp_available: bool = True
    greet_resident: bool = True
    announce_unknown: bool = True
    boot_announce: bool = True


@dataclass(frozen=True)
class PolicyConfig:
    version: str
    timings: TimingsConfig
    thresholds: ThresholdsConfig
    limits: Dict[str, Any]
    quiet_hours: QuietHoursConfig
    tier_overrides: Dict[str, Any] = field(default_factory=dict)
    profile: str = "prod"
    features: FeaturesConfig = field(default_factory=FeaturesConfig)


@dataclass(frozen=True)
class ZoneConfig:
    name: str
    spoken_as: str
    polygon_mm: List[Tuple[float, float]]
    exclusion: bool
    walkway: bool = False


@dataclass(frozen=True)
class ZonesConfig:
    scan_id: str
    origin: Dict[str, float]
    camera_homography: List[List[float]]
    zones: Dict[str, ZoneConfig]
    calibration_id: str = ""
    image_size: Tuple[int, int] = (640, 480)
    floor_markers_mm: List[Tuple[float, float]] = field(default_factory=list)
    reprojection_mm: Dict[str, float] = field(default_factory=dict)

    @property
    def homography(self) -> List[List[float]]:
        return self.camera_homography


@dataclass(frozen=True)
class EnrolledPerson:
    id: str
    label: str
    embedding_file: str
    consented_on: str
    name: str = ""
    role: str = "resident"
    consent_ref: str = ""

    def __post_init__(self):
        if not self.name:
            object.__setattr__(self, "name", self.label)


@dataclass(frozen=True)
class EnrolledConfig:
    enrolled: List[EnrolledPerson]


# Allowed values for vision.person.backend and spill.classifier.backend.
INFERENCE_BACKENDS = ("tensorrt", "onnxruntime")


@dataclass(frozen=True)
class SpillClassifierConfig:
    enabled: bool
    backend: str  # "tensorrt" | "onnxruntime" (explicit choice; no silent fallback)
    engine: str
    input: int
    CLS_MIN_CONF: float
    classes: List[str]
    onnx: str = ""


@dataclass(frozen=True)
class SpillConfig:
    SPILL_FPS: float
    REF_FRAMES: int
    REF_REFRESH_S: float
    DIFF_T: float
    W_L: float
    W_AB: float
    W_GRAD: float
    GLOBAL_CHANGE_FRAC: float
    PERSIST_S: float
    PERSON_MASK_EXPAND: float
    classifier: SpillClassifierConfig


@dataclass(frozen=True)
class PersonVisionConfig:
    backend: str  # "tensorrt" | "onnxruntime" (explicit choice; no silent fallback)
    engine: str
    PERSON_FPS: float
    PERSON_CONF: float
    PERSON_NMS: float
    T_ABSENT: float
    COUNT_MEDIAN_N: int
    onnx: str = ""


@dataclass(frozen=True)
class FaceVisionConfig:
    detector: str
    recognizer: str
    backend: str
    DET_SCORE: float
    FACE_MIN_PX: int
    DET_MIN_INPUT_PX: int  # smallest crop side the YuNet detector accepts on this OpenCV
    FACE_THRESH: float
    FACE_RECHECK_S: float
    FACE_MAX_CHECKS: int
    UNKNOWN_CONFIRM_N: int
    # Tried in order after `detector` if it cannot run a detection on this OpenCV build
    # (2022mar runs on the Jetson's OpenCV 4.5.4, 2023mar on OpenCV >= 4.8). Choice is logged.
    detector_alternatives: tuple = ()
    FACE_ABSENT_RESET_S: float = 5.0  # room empty this long: the next person is checked afresh


@dataclass(frozen=True)
class VisionConfig:
    person: PersonVisionConfig
    face: FaceVisionConfig


@dataclass(frozen=True)
class VoiceCommandRule:
    intent: str
    slots: Dict[str, Any] = field(default_factory=dict)
    phrases: List[str] = field(default_factory=list)
    pattern: Optional[str] = None


@dataclass(frozen=True)
class CommandsConfig:
    wake: List[str]
    confirm_yes: List[str]
    confirm_no: List[str]
    commands: List[VoiceCommandRule]


@dataclass(frozen=True)
class PromptsConfig:
    prompts: Dict[str, str]


@dataclass(frozen=True)
class AudioASRConfig:
    model: str
    WAKE_MIN_CONF: float
    ASR_MIN_CONF: float
    CMD_WINDOW_S: float
    MUTE_TAIL_MS: float


@dataclass(frozen=True)
class AudioTTSConfig:
    engine: str
    voice: str
    volume: float


@dataclass(frozen=True)
class AudioGestureConfig:
    model: str
    input_width: int
    GESTURE_STABLE_N: int
    GESTURE_MIN_SCORE: float
    HAND_MIN_PX: int


@dataclass(frozen=True)
class AudioConfig:
    asr: AudioASRConfig
    tts: AudioTTSConfig
    gesture: AudioGestureConfig


@dataclass(frozen=True)
class IOConfig:
    camera: Dict[str, Any]
    audio_in: Dict[str, Any]
    audio_out: Dict[str, Any]
    esp32: Dict[str, Any]
    lidar: Dict[str, Any]
    ir_codes: List[str]
    ring: Dict[str, Any]


@dataclass(frozen=True)
class AllConfigs:
    policy: PolicyConfig
    zones: ZonesConfig
    spill: SpillConfig
    vision: VisionConfig
    enrolled: EnrolledConfig
    commands: CommandsConfig
    prompts: PromptsConfig
    audio: AudioConfig
    io: IOConfig


def load_policy_yaml(path_or_str: str, is_content: bool = False) -> PolicyConfig:
    """Load and validate policy.yaml or policy.demo.yaml."""
    data = _load_yaml_source(path_or_str, is_content=is_content)
    if not isinstance(data, dict):
        raise ConfigValidationError("policy.yaml must be a valid mapping")

    for req in ("version", "timings", "thresholds", "limits", "quiet_hours"):
        if req not in data:
            raise ConfigValidationError(f"policy.yaml missing required section: '{req}'")

    timings_raw = data["timings"]
    if not isinstance(timings_raw, dict):
        raise ConfigValidationError("timings must be a mapping")
    for req_t in ("T_CONFIRM", "MAX_REPROMPT", "T_SUPPRESS", "T_VACANCY", "CONFLICT_WINDOW_S"):
        if req_t not in timings_raw:
            raise ConfigValidationError(f"timings section missing required key: '{req_t}'")
        if float(timings_raw[req_t]) < 0:
            raise ConfigValidationError(f"timing '{req_t}' must be non-negative")
    if float(timings_raw["CONFLICT_WINDOW_S"]) <= 0:
        # 0 would switch off the §8.3 "yes and no within the window -> no" safety rule.
        raise ConfigValidationError("timing 'CONFLICT_WINDOW_S' must be > 0 (spec §8.3: 0.5 s)")

    for opt_t in ("T_MANUAL_HOLD", "T_GREET", "T_BOOT_STABLE", "TOKEN_TTL_S", "HEARTBEAT_S", "DEAD_AFTER_S", "BOOT_LOAD_MAX_S"):
        if opt_t in timings_raw and float(timings_raw[opt_t]) < 0:
            raise ConfigValidationError(f"timing '{opt_t}' must be non-negative")

    thresh_raw = data["thresholds"]
    if not isinstance(thresh_raw, dict):
        raise ConfigValidationError("thresholds must be a mapping")
    for req_th in ("AREA_MIN", "AREA_HUMAN_ONLY", "TEMP_HIGH", "TEMP_DWELL"):
        if req_th not in thresh_raw:
            raise ConfigValidationError(f"thresholds section missing required key: '{req_th}'")
        if float(thresh_raw[req_th]) < 0 and req_th != "TEMP_HIGH":
            raise ConfigValidationError(f"threshold '{req_th}' must be non-negative")

    if "FACE_THRESH" in thresh_raw and float(thresh_raw["FACE_THRESH"]) < 0:
        raise ConfigValidationError("threshold 'FACE_THRESH' must be non-negative")

    limits_raw = data["limits"]
    if not isinstance(limits_raw, dict) or "PROMPT_CAP_PER_HOUR" not in limits_raw:
        raise ConfigValidationError("limits section missing 'PROMPT_CAP_PER_HOUR'")
    if int(limits_raw["PROMPT_CAP_PER_HOUR"]) < 0:
        raise ConfigValidationError("PROMPT_CAP_PER_HOUR must be non-negative")

    qh_raw = data["quiet_hours"]
    if qh_raw is False or qh_raw is None or (isinstance(qh_raw, str) and qh_raw.strip().lower() == "off"):
        quiet_hours = QuietHoursConfig(start="00:00", end="00:00", enabled=False)
    elif isinstance(qh_raw, dict):
        if qh_raw.get("enabled") is False:
            quiet_hours = QuietHoursConfig(
                start=str(qh_raw.get("start", "00:00")),
                end=str(qh_raw.get("end", "00:00")),
                enabled=False,
            )
        else:
            if "start" not in qh_raw or "end" not in qh_raw:
                raise ConfigValidationError("quiet_hours must contain 'start' and 'end'")
            quiet_hours = QuietHoursConfig(
                start=str(qh_raw["start"]),
                end=str(qh_raw["end"]),
                enabled=True,
            )
    else:
        raise ConfigValidationError("quiet_hours must be 'off' or mapping with 'start' and 'end'")

    feat_raw = data.get("features") or {}
    if not isinstance(feat_raw, dict):
        raise ConfigValidationError("features must be a mapping")
    features = FeaturesConfig(
        lamp_available=bool(feat_raw.get("lamp_available", True)),
        greet_resident=bool(feat_raw.get("greet_resident", True)),
        announce_unknown=bool(feat_raw.get("announce_unknown", True)),
        boot_announce=bool(feat_raw.get("boot_announce", True)),
    )

    return PolicyConfig(
        version=str(data["version"]),
        timings=TimingsConfig(
            T_CONFIRM=float(timings_raw["T_CONFIRM"]),
            MAX_REPROMPT=int(timings_raw["MAX_REPROMPT"]),
            T_SUPPRESS=float(timings_raw["T_SUPPRESS"]),
            T_VACANCY=float(timings_raw["T_VACANCY"]),
            CONFLICT_WINDOW_S=float(timings_raw["CONFLICT_WINDOW_S"]),
            T_MANUAL_HOLD=float(timings_raw.get("T_MANUAL_HOLD", 1800.0)),
            T_GREET=float(timings_raw.get("T_GREET", 1800.0)),
            T_BOOT_STABLE=float(timings_raw.get("T_BOOT_STABLE", 30.0)),
            TOKEN_TTL_S=float(timings_raw.get("TOKEN_TTL_S", 2.0)),
            HEARTBEAT_S=float(timings_raw.get("HEARTBEAT_S", 1.0)),
            DEAD_AFTER_S=float(timings_raw.get("DEAD_AFTER_S", 3.0)),
            BOOT_LOAD_MAX_S=float(timings_raw.get("BOOT_LOAD_MAX_S", 60.0)),
        ),
        thresholds=ThresholdsConfig(
            AREA_MIN=float(thresh_raw["AREA_MIN"]),
            AREA_HUMAN_ONLY=float(thresh_raw["AREA_HUMAN_ONLY"]),
            FACE_THRESH=float(thresh_raw.get("FACE_THRESH", 0.363)),
            TEMP_HIGH=float(thresh_raw["TEMP_HIGH"]),
            TEMP_DWELL=float(thresh_raw["TEMP_DWELL"]),
            AC_TARGET=int(thresh_raw.get("AC_TARGET", 25)),
        ),
        limits=dict(limits_raw),
        quiet_hours=quiet_hours,
        tier_overrides=dict(data.get("tier_overrides", {})),
        profile=str(data.get("profile", "prod")),
        features=features,
    )


def load_zones_yaml(path_or_str: str, is_content: bool = False) -> ZonesConfig:
    """Load and validate zones.yaml (supports Stage 1/2 and Stage 3 formats)."""
    data = _load_yaml_source(path_or_str, is_content=is_content)
    if not isinstance(data, dict):
        raise ConfigValidationError("zones.yaml must be a valid mapping")

    calib_id = data.get("calibration_id", data.get("scan_id"))
    if not calib_id:
        raise ConfigValidationError("zones.yaml missing required section: 'calibration_id' or 'scan_id'")

    homo_raw = data.get("homography", data.get("camera_homography"))
    if homo_raw is None:
        raise ConfigValidationError("zones.yaml missing required section: 'homography' or 'camera_homography'")
    if not isinstance(homo_raw, list) or len(homo_raw) != 3 or any(not isinstance(r, list) or len(r) != 3 for r in homo_raw):
        raise ConfigValidationError("zones.yaml homography must be a 3x3 matrix")
    homo_mat = [[float(v) for v in row] for row in homo_raw]

    if "zones" not in data or not isinstance(data["zones"], list):
        raise ConfigValidationError("zones.yaml 'zones' must be a list")

    zone_map: Dict[str, ZoneConfig] = {}
    for z in data["zones"]:
        if not isinstance(z, dict):
            raise ConfigValidationError("Zone entry must be a dictionary")
        for req_k in ("name", "spoken_as", "polygon_mm", "exclusion"):
            if req_k not in z:
                raise ConfigValidationError(f"Zone entry missing required key: '{req_k}'")

        name = str(z["name"])
        poly = [(float(p[0]), float(p[1])) for p in z["polygon_mm"]]
        if len(poly) < 3:
            raise ConfigValidationError(f"Zone '{name}' polygon must have at least 3 vertices")

        zone_map[name] = ZoneConfig(
            name=name,
            spoken_as=str(z["spoken_as"]),
            polygon_mm=poly,
            exclusion=bool(z["exclusion"]),
            walkway=bool(z.get("walkway", False)),
        )

    origin_raw = data.get("origin", {"x_mm": 0.0, "y_mm": 0.0, "theta_deg": 0.0})
    img_sz_raw = data.get("image_size", [640, 480])
    if not isinstance(img_sz_raw, (list, tuple)) or len(img_sz_raw) != 2:
        raise ConfigValidationError("zones.yaml image_size must be [width, height]")
    markers_raw = data.get("floor_markers_mm", [])
    markers = [(float(p[0]), float(p[1])) for p in markers_raw] if markers_raw else []
    reproj_raw = data.get("reprojection_mm", {})
    reproj = {str(k): float(v) for k, v in reproj_raw.items()} if isinstance(reproj_raw, dict) else {}

    return ZonesConfig(
        scan_id=str(calib_id),
        origin={str(k): float(v) for k, v in origin_raw.items()},
        camera_homography=homo_mat,
        zones=zone_map,
        calibration_id=str(calib_id),
        image_size=(int(img_sz_raw[0]), int(img_sz_raw[1])),
        floor_markers_mm=markers,
        reprojection_mm=reproj,
    )


def load_enrolled_yaml(path_or_str: str, is_content: bool = False) -> EnrolledConfig:
    """Load and validate enrolled.yaml / enrolled.example.yaml."""
    data = _load_yaml_source(path_or_str, is_content=is_content)
    if not isinstance(data, dict):
        raise ConfigValidationError("enrolled.yaml must be a valid mapping")

    if "enrolled" not in data or not isinstance(data["enrolled"], list):
        raise ConfigValidationError("enrolled.yaml must contain 'enrolled' list")

    persons: List[EnrolledPerson] = []
    for item in data["enrolled"]:
        if not isinstance(item, dict):
            raise ConfigValidationError("Enrolled person entry must be a mapping")
        for req in ("id", "embedding_file", "consented_on"):
            if req not in item:
                raise ConfigValidationError(f"Enrolled person entry missing '{req}'")
        if "name" not in item and "label" not in item:
            raise ConfigValidationError("Enrolled person entry missing 'name' or 'label'")
        name_val = str(item.get("name", item.get("label")))
        label_val = str(item.get("label", name_val))
        persons.append(EnrolledPerson(
            id=str(item["id"]),
            label=label_val,
            embedding_file=str(item["embedding_file"]),
            consented_on=str(item["consented_on"]),
            name=name_val,
            role=str(item.get("role", "resident")),
            consent_ref=str(item.get("consent_ref", "")),
        ))

    return EnrolledConfig(enrolled=persons)


def load_spill_yaml(path_or_str: str, is_content: bool = False) -> SpillConfig:
    """Load and validate spill.yaml (§17.4)."""
    data = _load_yaml_source(path_or_str, is_content=is_content)
    if not isinstance(data, dict):
        raise ConfigValidationError("spill.yaml must be a valid mapping")

    req_keys = (
        "SPILL_FPS",
        "REF_FRAMES",
        "REF_REFRESH_S",
        "DIFF_T",
        "W_L",
        "W_AB",
        "W_GRAD",
        "GLOBAL_CHANGE_FRAC",
        "PERSIST_S",
        "PERSON_MASK_EXPAND",
        "classifier",
    )
    for k in req_keys:
        if k not in data:
            raise ConfigValidationError(f"spill.yaml missing required key: '{k}'")

    cls_raw = data["classifier"]
    if not isinstance(cls_raw, dict):
        raise ConfigValidationError("spill.yaml 'classifier' must be a mapping")
    for ck in ("enabled", "backend", "engine", "input", "CLS_MIN_CONF", "classes"):
        if ck not in cls_raw:
            raise ConfigValidationError(f"spill.yaml classifier missing '{ck}'")
    if cls_raw["backend"] not in INFERENCE_BACKENDS:
        raise ConfigValidationError(
            f"spill.yaml classifier.backend must be one of {INFERENCE_BACKENDS}, got {cls_raw['backend']!r}"
        )
    if not isinstance(cls_raw["classes"], list) or len(cls_raw["classes"]) == 0:
        raise ConfigValidationError("spill.yaml classifier.classes must be a non-empty list")

    return SpillConfig(
        SPILL_FPS=float(data["SPILL_FPS"]),
        REF_FRAMES=int(data["REF_FRAMES"]),
        REF_REFRESH_S=float(data["REF_REFRESH_S"]),
        DIFF_T=float(data["DIFF_T"]),
        W_L=float(data["W_L"]),
        W_AB=float(data["W_AB"]),
        W_GRAD=float(data["W_GRAD"]),
        GLOBAL_CHANGE_FRAC=float(data["GLOBAL_CHANGE_FRAC"]),
        PERSIST_S=float(data["PERSIST_S"]),
        PERSON_MASK_EXPAND=float(data["PERSON_MASK_EXPAND"]),
        classifier=SpillClassifierConfig(
            enabled=bool(cls_raw["enabled"]),
            backend=str(cls_raw["backend"]),
            engine=str(cls_raw["engine"]),
            input=int(cls_raw["input"]),
            CLS_MIN_CONF=float(cls_raw["CLS_MIN_CONF"]),
            classes=[str(c) for c in cls_raw["classes"]],
            onnx=str(cls_raw.get("onnx", "")),
        ),
    )


def load_vision_yaml(path_or_str: str, is_content: bool = False) -> VisionConfig:
    """Load and validate vision.yaml (§17.5)."""
    data = _load_yaml_source(path_or_str, is_content=is_content)
    if not isinstance(data, dict):
        raise ConfigValidationError("vision.yaml must be a valid mapping")
    for req in ("person", "face"):
        if req not in data or not isinstance(data[req], dict):
            raise ConfigValidationError(f"vision.yaml missing section '{req}'")

    p_raw = data["person"]
    for k in ("backend", "engine", "PERSON_FPS", "PERSON_CONF", "PERSON_NMS", "T_ABSENT", "COUNT_MEDIAN_N"):
        if k not in p_raw:
            raise ConfigValidationError(f"vision.yaml person missing '{k}'")
    if p_raw["backend"] not in INFERENCE_BACKENDS:
        raise ConfigValidationError(
            f"vision.yaml person.backend must be one of {INFERENCE_BACKENDS}, got {p_raw['backend']!r}"
        )

    f_raw = data["face"]
    if "DET_MIN_INPUT_PX" in f_raw and int(f_raw["DET_MIN_INPUT_PX"]) < 1:
        raise ConfigValidationError("vision.yaml face.DET_MIN_INPUT_PX must be >= 1")
    for k in (
        "detector",
        "recognizer",
        "backend",
        "DET_SCORE",
        "FACE_MIN_PX",
        "FACE_THRESH",
        "FACE_RECHECK_S",
        "FACE_MAX_CHECKS",
        "UNKNOWN_CONFIRM_N",
        "DET_MIN_INPUT_PX",
    ):
        if k not in f_raw:
            raise ConfigValidationError(f"vision.yaml face missing '{k}'")

    return VisionConfig(
        person=PersonVisionConfig(
            backend=str(p_raw["backend"]),
            engine=str(p_raw["engine"]),
            PERSON_FPS=float(p_raw["PERSON_FPS"]),
            PERSON_CONF=float(p_raw["PERSON_CONF"]),
            PERSON_NMS=float(p_raw["PERSON_NMS"]),
            T_ABSENT=float(p_raw["T_ABSENT"]),
            COUNT_MEDIAN_N=int(p_raw["COUNT_MEDIAN_N"]),
            onnx=str(p_raw.get("onnx", "")),
        ),
        face=FaceVisionConfig(
            detector=str(f_raw["detector"]),
            recognizer=str(f_raw["recognizer"]),
            backend=str(f_raw["backend"]),
            DET_SCORE=float(f_raw["DET_SCORE"]),
            FACE_MIN_PX=int(f_raw["FACE_MIN_PX"]),
            FACE_THRESH=float(f_raw["FACE_THRESH"]),
            FACE_RECHECK_S=float(f_raw["FACE_RECHECK_S"]),
            FACE_MAX_CHECKS=int(f_raw["FACE_MAX_CHECKS"]),
            UNKNOWN_CONFIRM_N=int(f_raw["UNKNOWN_CONFIRM_N"]),
            DET_MIN_INPUT_PX=int(f_raw["DET_MIN_INPUT_PX"]),
            detector_alternatives=tuple(str(x) for x in (f_raw.get("detector_alternatives") or [])),
            FACE_ABSENT_RESET_S=float(f_raw.get("FACE_ABSENT_RESET_S", 5.0)),
        ),
    )


def load_commands_yaml(path_or_str: str, is_content: bool = False) -> CommandsConfig:
    """Load and validate commands.yaml (§17.7)."""
    data = _load_yaml_source(path_or_str, is_content=is_content)
    if not isinstance(data, dict):
        raise ConfigValidationError("commands.yaml must be a valid mapping")
    for req in ("wake", "confirm_yes", "confirm_no", "commands"):
        if req not in data:
            raise ConfigValidationError(f"commands.yaml missing '{req}'")
    if not isinstance(data["commands"], list):
        raise ConfigValidationError("commands.yaml 'commands' must be a list")

    rules: List[VoiceCommandRule] = []
    for item in data["commands"]:
        if not isinstance(item, dict) or "intent" not in item:
            raise ConfigValidationError("commands.yaml command entry missing 'intent'")
        if "phrases" not in item and "pattern" not in item:
            raise ConfigValidationError("commands.yaml command entry needs 'phrases' or 'pattern'")
        rules.append(VoiceCommandRule(
            intent=str(item["intent"]),
            slots=dict(item.get("slots") or {}),
            phrases=[str(p) for p in (item.get("phrases") or [])],
            pattern=str(item["pattern"]) if "pattern" in item and item["pattern"] is not None else None,
        ))

    return CommandsConfig(
        wake=[str(w) for w in data["wake"]],
        confirm_yes=[str(w) for w in data["confirm_yes"]],
        confirm_no=[str(w) for w in data["confirm_no"]],
        commands=rules,
    )


def load_prompts_yaml(path_or_str: str, is_content: bool = False) -> PromptsConfig:
    """Load and validate prompts.yaml (§14.3, §17.1)."""
    data = _load_yaml_source(path_or_str, is_content=is_content)
    if not isinstance(data, dict):
        raise ConfigValidationError("prompts.yaml must be a valid mapping")
    raw_prompts = data.get("prompts", data)
    if not isinstance(raw_prompts, dict) or len(raw_prompts) == 0:
        raise ConfigValidationError("prompts.yaml must define non-empty prompt templates")
    prompts: Dict[str, str] = {}
    for k, v in raw_prompts.items():
        if v is None or not str(v).strip():
            raise ConfigValidationError(f"prompts.yaml template '{k}' must be a non-empty string")
        prompts[str(k)] = str(v)
    return PromptsConfig(prompts=prompts)


def load_audio_yaml(path_or_str: str, is_content: bool = False) -> AudioConfig:
    """Load and validate audio.yaml (§17.8)."""
    data = _load_yaml_source(path_or_str, is_content=is_content)
    if not isinstance(data, dict):
        raise ConfigValidationError("audio.yaml must be a valid mapping")
    for req in ("asr", "tts", "gesture"):
        if req not in data or not isinstance(data[req], dict):
            raise ConfigValidationError(f"audio.yaml missing section '{req}'")

    asr_raw = data["asr"]
    for k in ("model", "WAKE_MIN_CONF", "ASR_MIN_CONF", "CMD_WINDOW_S", "MUTE_TAIL_MS"):
        if k not in asr_raw:
            raise ConfigValidationError(f"audio.yaml asr missing '{k}'")

    tts_raw = data["tts"]
    for k in ("engine", "voice", "volume"):
        if k not in tts_raw:
            raise ConfigValidationError(f"audio.yaml tts missing '{k}'")

    gest_raw = data["gesture"]
    for k in ("model", "input_width", "GESTURE_STABLE_N", "GESTURE_MIN_SCORE", "HAND_MIN_PX"):
        if k not in gest_raw:
            raise ConfigValidationError(f"audio.yaml gesture missing '{k}'")

    return AudioConfig(
        asr=AudioASRConfig(
            model=str(asr_raw["model"]),
            WAKE_MIN_CONF=float(asr_raw["WAKE_MIN_CONF"]),
            ASR_MIN_CONF=float(asr_raw["ASR_MIN_CONF"]),
            CMD_WINDOW_S=float(asr_raw["CMD_WINDOW_S"]),
            MUTE_TAIL_MS=float(asr_raw["MUTE_TAIL_MS"]),
        ),
        tts=AudioTTSConfig(
            engine=str(tts_raw["engine"]),
            voice=str(tts_raw["voice"]),
            volume=float(tts_raw["volume"]),
        ),
        gesture=AudioGestureConfig(
            model=str(gest_raw["model"]),
            input_width=int(gest_raw["input_width"]),
            GESTURE_STABLE_N=int(gest_raw["GESTURE_STABLE_N"]),
            GESTURE_MIN_SCORE=float(gest_raw["GESTURE_MIN_SCORE"]),
            HAND_MIN_PX=int(gest_raw["HAND_MIN_PX"]),
        ),
    )


def load_io_yaml(path_or_str: str, is_content: bool = False) -> IOConfig:
    """Load and validate io.yaml (§17.9)."""
    data = _load_yaml_source(path_or_str, is_content=is_content)
    if not isinstance(data, dict):
        raise ConfigValidationError("io.yaml must be a valid mapping")
    for req in ("camera", "audio_in", "audio_out", "esp32", "lidar", "ir_codes", "ring"):
        if req not in data:
            raise ConfigValidationError(f"io.yaml missing section '{req}'")
    if not isinstance(data["ir_codes"], list):
        raise ConfigValidationError("io.yaml 'ir_codes' must be a list")

    return IOConfig(
        camera=dict(data["camera"]),
        audio_in=dict(data["audio_in"]),
        audio_out=dict(data["audio_out"]),
        esp32=dict(data["esp32"]),
        lidar=dict(data["lidar"]),
        ir_codes=[str(c) for c in data["ir_codes"]],
        ring=dict(data["ring"]),
    )


def load_all_configs(profile: str = "prod", config_dir: str = "config") -> AllConfigs:
    """Load and validate all 10 Stage 3 configs for a given profile ('prod' or 'demo')."""
    if profile not in ("prod", "demo"):
        raise ConfigValidationError(f"Unknown profile '{profile}', expected 'prod' or 'demo'")

    policy_name = "policy.demo.yaml" if profile == "demo" else "policy.yaml"
    policy = load_policy_yaml(os.path.join(config_dir, policy_name))
    zones = load_zones_yaml(os.path.join(config_dir, "zones.yaml"))
    spill = load_spill_yaml(os.path.join(config_dir, "spill.yaml"))
    vision = load_vision_yaml(os.path.join(config_dir, "vision.yaml"))

    enrolled_path = os.path.join(config_dir, "enrolled.yaml")
    if not os.path.exists(enrolled_path):
        enrolled_path = os.path.join(config_dir, "enrolled.example.yaml")
    enrolled = load_enrolled_yaml(enrolled_path)

    commands = load_commands_yaml(os.path.join(config_dir, "commands.yaml"))
    prompts = load_prompts_yaml(os.path.join(config_dir, "prompts.yaml"))
    audio = load_audio_yaml(os.path.join(config_dir, "audio.yaml"))
    io = load_io_yaml(os.path.join(config_dir, "io.yaml"))

    return AllConfigs(
        policy=policy,
        zones=zones,
        spill=spill,
        vision=vision,
        enrolled=enrolled,
        commands=commands,
        prompts=prompts,
        audio=audio,
        io=io,
    )
