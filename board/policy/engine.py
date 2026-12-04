"""board/policy/engine.py - Pure severity policy decision engine for SAHAY

Implements Rules 0-16 per Stage 3 Specification §7.2 and SPEC §2.3:
decide(event, context, policy_cfg, zones_cfg=None) -> ActionPlan | None

RULE: Strictly pure function (no I/O, no clock, no mutable globals).
All thresholds and timers come from policy_cfg.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple
from common.schemas import LocatedEvent, ActionPlan
from common.config import PolicyConfig, ZonesConfig

LIQUID_SET: Set[str] = {"liquid", "water", "spill", "wet"}
WET_SET: Set[str] = LIQUID_SET | {"unknown"}
OILY_SET: Set[str] = {"oil", "grease", "oily"}


@dataclass(frozen=True)
class ContextState:
    occupancy: str = "absent"                     # "present" | "absent"
    occupancy_transition: Optional[str] = None    # "absent->present" | None
    vacancy_duration_s: float = 0.0
    current_temp_c: float = 25.0
    temp_dwell_s: float = 0.0
    time_of_day: str = "12:00"                    # HH:MM
    is_quiet_hours: bool = False
    is_face_enrolled: bool = True
    face_similarity: float = 1.0
    zone_last_plan_time_s: Dict[str, float] = field(default_factory=dict)
    current_time_s: float = 0.0
    prompts_issued_last_hour: int = 0
    zone_exclusion: bool = False
    safe_idle: bool = False
    override_pressed: bool = False
    boot_stable: bool = True
    lamp_state: bool = False
    manual_hold_until_s: float = 0.0
    last_greet_time_s: Dict[str, float] = field(default_factory=dict)
    pending_plan_active: bool = False
    is_walkway: bool = False
    command_slots: Dict[str, Any] = field(default_factory=dict)
    occupied_since_s: Optional[float] = None
    last_seen_s: Optional[float] = None
    known_people_present: List[str] = field(default_factory=list)
    temp_high_since_s: Optional[float] = None


def is_in_quiet_hours(time_str: str, qh_start: str, qh_end: str) -> bool:
    """Check if time_str (HH:MM) is between qh_start and qh_end."""
    if qh_start > qh_end:
        return time_str >= qh_start or time_str < qh_end
    return qh_start <= time_str < qh_end


def _is_suppressed(key: str, context: ContextState, t_suppress: float) -> bool:
    if key not in context.zone_last_plan_time_s:
        return False
    elapsed = context.current_time_s - context.zone_last_plan_time_s[key]
    return elapsed < t_suppress


def _resolve_zone_spoken(zone: str, zones_cfg: Optional[ZonesConfig]) -> str:
    if zones_cfg and zone in zones_cfg.zones and zones_cfg.zones[zone].spoken_as:
        return zones_cfg.zones[zone].spoken_as
    return zone.replace("_", " ")


def _greeting_prompt_id(time_of_day: str) -> Tuple[str, str]:  # type: ignore[name-defined]
    hour = 12
    try:
        hour = int(time_of_day.split(":")[0])
    except (ValueError, IndexError, AttributeError):
        hour = 12
    if hour < 12:
        return "greet_morning", "Good morning"
    if hour < 17:
        return "greet_afternoon", "Good afternoon"
    return "greet_evening", "Good evening"


def decide(
    event: LocatedEvent,
    context: ContextState,
    policy_cfg: PolicyConfig,
    zones_cfg: Optional[ZonesConfig] = None,
) -> Optional[ActionPlan]:
    """Pure decision function implementing Stage 3 Rules 0-16."""
    timings = policy_cfg.timings
    thresholds = policy_cfg.thresholds
    limits = policy_cfg.limits
    features = policy_cfg.features
    pver = policy_cfg.version

    # Rule 0: safe_idle blocks all plans
    if context.safe_idle:
        return None

    # Rule 1: Physical override pressed -> enter SAFE-IDLE
    if event.type == "override" and (
        context.override_pressed
        or event.subtype in {"pressed", "true", "on"}
        or bool(context.command_slots.get("pressed", False))
    ):
        return ActionPlan(
            plan_id=f"pln_{event.event_id}_safe_idle",
            event_id=event.event_id,
            tier=2,
            action="enter_safe_idle",
            prompt_text=None,
            requires_confirmation=False,
            confirm_channels=[],
            timeout_s=0.0,
            max_reprompts=0,
            reason="Rule 1: physical override pressed",
            policy_version=pver,
        )

    # Rule 2: Exclusion zone -> None (not logged with details)
    if context.zone_exclusion:
        return None
    if zones_cfg and event.zone in zones_cfg.zones and zones_cfg.zones[event.zone].exclusion:
        return None

    zone_spoken = _resolve_zone_spoken(event.zone, zones_cfg)
    prompt_cap = int(limits.get("PROMPT_CAP_PER_HOUR", 6))

    # Rule 3: voice_command stop -> cancel pending plan; "Okay."
    if event.type == "voice_command" and event.subtype == "stop":
        return ActionPlan(
            plan_id=f"pln_{event.event_id}_stop",
            event_id=event.event_id,
            tier=3,
            action="cancel_pending",
            prompt_text="Okay.",
            prompt_id="ok",
            requires_confirmation=False,
            confirm_channels=[],
            timeout_s=0.0,
            max_reprompts=0,
            reason="Rule 3: voice stop",
            policy_version=pver,
        )

    # Rule 4: voice_command lamp -> Tier 2 lamp_on/lamp_off + confirmation speech
    if event.type == "voice_command" and event.subtype == "lamp":
        turn_on = bool(context.command_slots.get("on", True))
        action = "lamp_on" if turn_on else "lamp_off"
        prompt_id = "lamp_on_done" if turn_on else "lamp_off_done"
        prompt_text = "Turning the light on." if turn_on else "Turning the light off."
        return ActionPlan(
            plan_id=f"pln_{event.event_id}_{action}",
            event_id=event.event_id,
            tier=2,
            action=action,
            action_args={"on": turn_on},
            prompt_id=prompt_id,
            prompt_text=prompt_text,
            requires_confirmation=False,
            confirm_channels=[],
            timeout_s=0.0,
            max_reprompts=0,
            reason="Rule 4: voice lamp command",
            policy_version=pver,
        )

    # Rule 5: voice_command ac_power or ac_set (18-28) -> Tier 1 self-confirmed ir_send
    if event.type == "voice_command" and event.subtype in {"ac_power", "ac_set"}:
        if event.subtype == "ac_power":
            turn_on = bool(context.command_slots.get("on", True))
            code = "ac_on" if turn_on else "ac_off"
            prompt_id = "ac_on_done" if turn_on else "ac_off_done"
            prompt_text = "Turning the AC on." if turn_on else "Turning the AC off."
        else:
            raw_temp = context.command_slots.get("temp", thresholds.AC_TARGET)
            try:
                temp_val = int(raw_temp)
            except (TypeError, ValueError):
                return None
            if not (18 <= temp_val <= 28):
                return None
            code = f"ac_{temp_val}"
            prompt_id = "ac_set_done"
            prompt_text = f"Setting the AC to {temp_val}."

        return ActionPlan(
            plan_id=f"pln_{event.event_id}_ir_{code}",
            event_id=event.event_id,
            tier=1,
            action="ir_send",
            action_args={"code": code},
            prompt_id=prompt_id,
            prompt_text=prompt_text,
            requires_confirmation=False,
            self_confirmed=True,
            confirm_channels=[],
            timeout_s=0.0,
            max_reprompts=0,
            reason=f"Rule 5: voice {event.subtype} self-confirmed",
            policy_version=pver,
        )

    # Rule 6: voice_command ask_temp -> Tier 3 announce temperature or no reading
    if event.type == "voice_command" and event.subtype == "ask_temp":
        has_reading = bool(context.command_slots.get("has_reading", context.temp_high_since_s is not None or context.current_temp_c != 0.0))
        if context.command_slots.get("no_reading", False):
            has_reading = False
        if has_reading:
            temp_str = f"{context.current_temp_c:.1f}".rstrip("0").rstrip(".")
            prompt_id = "temp_now"
            prompt_text = f"It's {temp_str} degrees."
        else:
            prompt_id = "no_reading"
            prompt_text = "I don't have a reading yet."
        return ActionPlan(
            plan_id=f"pln_{event.event_id}_ask_temp",
            event_id=event.event_id,
            tier=3,
            action="announce",
            prompt_id=prompt_id,
            prompt_text=prompt_text,
            requires_confirmation=False,
            confirm_channels=[],
            timeout_s=0.0,
            max_reprompts=0,
            reason="Rule 6: voice temperature query",
            policy_version=pver,
        )

    # Rules 7, 8, 9, 10 (floor_hazard) & Rule 10 (lidar_obstacle)
    if event.type == "floor_hazard":
        # Rule 9: not occupied -> log only, re-evaluate when someone returns
        if context.occupancy == "absent":
            return None

        # Rule 8: area >= AREA_HUMAN_ONLY or oily -> Tier 3 announce only, no action offered
        is_oily = event.subtype in OILY_SET
        is_large = event.area_est_cm2 >= thresholds.AREA_HUMAN_ONLY
        if is_oily or is_large:
            return ActionPlan(
                plan_id=f"pln_{event.event_id}_spill_announce",
                event_id=event.event_id,
                tier=3,
                action="announce",
                prompt_id="spill_announce",
                prompt_text=f"There looks like a spill {zone_spoken}. Please be careful.",
                requires_confirmation=False,
                confirm_channels=[],
                timeout_s=0.0,
                max_reprompts=0,
                reason="Rule 8: large or oily floor hazard (announce only)",
                policy_version=pver,
            )

        # Rule 7: liquid/unknown, area >= AREA_MIN (< AREA_HUMAN_ONLY), occupied, boot_stable,
        #         not suppressed (T_SUPPRESS), prompts < PROMPT_CAP
        if event.subtype in WET_SET and event.area_est_cm2 >= thresholds.AREA_MIN:
            if not context.boot_stable:
                return None
            if _is_suppressed(event.zone, context, timings.T_SUPPRESS):
                return None
            if context.prompts_issued_last_hour >= prompt_cap:
                return None

            if features.lamp_available:
                if event.subtype in LIQUID_SET:
                    prompt_id = "spill_ask"
                    prompt_text = f"There may be water {zone_spoken}. Shall I turn the light on?"
                else:
                    prompt_id = "floor_ask"
                    prompt_text = (
                        f"Something is on the floor {zone_spoken}. "
                        "Please be careful. Shall I turn on the light?"
                    )
                return ActionPlan(
                    plan_id=f"pln_{event.event_id}_spill_lamp",
                    event_id=event.event_id,
                    tier=1,
                    action="lamp_on",
                    action_args={"on": True},
                    prompt_id=prompt_id,
                    prompt_text=prompt_text,
                    requires_confirmation=True,
                    confirm_channels=["voice", "gesture"],
                    timeout_s=timings.T_CONFIRM,
                    max_reprompts=timings.MAX_REPROMPT,
                    reason="Rule 7: floor hazard Tier 1 light confirmation",
                    policy_version=pver,
                )
            return ActionPlan(
                plan_id=f"pln_{event.event_id}_spill_announce",
                event_id=event.event_id,
                tier=3,
                action="announce",
                prompt_id="spill_announce",
                prompt_text=f"There looks like a spill {zone_spoken}. Please be careful.",
                requires_confirmation=False,
                confirm_channels=[],
                timeout_s=0.0,
                max_reprompts=0,
                reason="Rule 7: floor hazard announce (lamp unavailable)",
                policy_version=pver,
            )

        # Rule 10 (camera part): floor_hazard kind=object in a walkway zone -> T3 announce
        if event.subtype == "object":
            is_walkway = context.is_walkway or (
                zones_cfg is not None
                and event.zone in zones_cfg.zones
                and zones_cfg.zones[event.zone].walkway
            )
            if is_walkway and not _is_suppressed(event.zone, context, timings.T_SUPPRESS):
                return ActionPlan(
                    plan_id=f"pln_{event.event_id}_object_announce",
                    event_id=event.event_id,
                    tier=3,
                    action="announce",
                    prompt_id="object_announce",
                    prompt_text=f"There's an object {zone_spoken}.",
                    requires_confirmation=False,
                    confirm_channels=[],
                    timeout_s=0.0,
                    max_reprompts=0,
                    reason="Rule 10: floor object in walkway",
                    policy_version=pver,
                )
        return None

    # Rule 10 (LiDAR part): lidar_obstacle -> Tier 3 announce obstacle (respecting T_SUPPRESS)
    if event.type == "lidar_obstacle":
        if _is_suppressed(event.zone, context, timings.T_SUPPRESS):
            return None
        return ActionPlan(
            plan_id=f"pln_{event.event_id}_obstacle_announce",
            event_id=event.event_id,
            tier=3,
            action="announce",
            prompt_id="obstacle_announce",
            prompt_text=f"There's something {zone_spoken}.",
            requires_confirmation=False,
            confirm_channels=[],
            timeout_s=0.0,
            max_reprompts=0,
            reason="Rule 10: LiDAR obstacle in walkway",
            policy_version=pver,
        )

    # Rule 11: temp_reading / environmental above TEMP_HIGH for TEMP_DWELL -> T1 ir_send
    if event.type in {"environmental", "temp_reading"}:
        if (
            context.occupancy == "present"
            and context.boot_stable
            and context.current_temp_c > thresholds.TEMP_HIGH
            and context.temp_dwell_s >= thresholds.TEMP_DWELL
            and not _is_suppressed("climate", context, timings.T_SUPPRESS)
            and context.prompts_issued_last_hour < prompt_cap
        ):
            target = thresholds.AC_TARGET
            temp_str = f"{context.current_temp_c:.1f}".rstrip("0").rstrip(".")
            return ActionPlan(
                plan_id=f"pln_{event.event_id}_climate",
                event_id=event.event_id,
                tier=1,
                action="ir_send",
                action_args={"code": f"ac_{target}"},
                prompt_id="climate_ask",
                prompt_text=f"It's warm in here, {temp_str} degrees. Shall I set the AC to {target}?",
                requires_confirmation=True,
                confirm_channels=["voice", "gesture"],
                timeout_s=timings.T_CONFIRM,
                max_reprompts=timings.MAX_REPROMPT,
                reason="Rule 11: sustained high temperature",
                policy_version=pver,
            )
        return None

    # Rule 12: Presence starts (camera or LiDAR), not in manual_hold -> T2 lamp_on (silent)
    if event.type in {"person_present", "person_entered", "lidar_presence"}:
        if (
            context.occupancy_transition == "absent->present"
            and context.current_time_s >= context.manual_hold_until_s
            and features.lamp_available
        ):
            return ActionPlan(
                plan_id=f"pln_{event.event_id}_lamp_on",
                event_id=event.event_id,
                tier=2,
                action="lamp_on",
                action_args={"on": True},
                prompt_text=None,
                requires_confirmation=False,
                confirm_channels=[],
                timeout_s=0.0,
                max_reprompts=0,
                reason="Rule 12: ambient occupancy lighting",
                policy_version=pver,
            )
        return None

    # Rule 13: Absent for T_VACANCY -> T2 lamp_off (silent)
    if event.type in {"person_absent", "occupancy_check"}:
        if (
            context.occupancy == "absent"
            and context.vacancy_duration_s >= timings.T_VACANCY
            and features.lamp_available
        ):
            return ActionPlan(
                plan_id=f"pln_{event.event_id}_lamp_off",
                event_id=event.event_id,
                tier=2,
                action="lamp_off",
                action_args={"on": False},
                prompt_text=None,
                requires_confirmation=False,
                confirm_channels=[],
                timeout_s=0.0,
                max_reprompts=0,
                reason="Rule 13: ambient vacancy power-save",
                policy_version=pver,
            )
        return None

    # Rules 14 & 15: face_result / person_face
    if event.type in {"face_result", "person_face"}:
        is_unknown = (event.subtype == "unknown") or (not context.is_face_enrolled)
        if is_unknown:
            if not features.announce_unknown:
                return None
            return ActionPlan(
                plan_id=f"pln_{event.event_id}_unknown_person",
                event_id=event.event_id,
                tier=3,
                action="announce",
                prompt_id="unknown_person",
                prompt_text=f"Someone I don't recognize is {zone_spoken}.",
                requires_confirmation=False,
                confirm_channels=[],
                timeout_s=0.0,
                max_reprompts=0,
                reason="Rule 14: unknown person announcement",
                policy_version=pver,
            )

        if event.subtype == "resident" and context.is_face_enrolled:
            if not features.greet_resident:
                return None
            quiet = context.is_quiet_hours or (
                policy_cfg.quiet_hours.enabled
                and is_in_quiet_hours(
                    context.time_of_day,
                    policy_cfg.quiet_hours.start,
                    policy_cfg.quiet_hours.end,
                )
            )
            if quiet:
                return None
            person_key = str(context.command_slots.get("person_id", "resident"))
            if person_key in context.last_greet_time_s:
                if (context.current_time_s - context.last_greet_time_s[person_key]) < timings.T_GREET:
                    return None
            pid, salutation = _greeting_prompt_id(context.time_of_day)
            name = str(context.command_slots.get("name", "")).strip()
            text = f"{salutation}, {name}." if name else f"{salutation}."
            return ActionPlan(
                plan_id=f"pln_{event.event_id}_greet",
                event_id=event.event_id,
                tier=3,
                action="announce",
                prompt_id=pid,
                prompt_text=text,
                requires_confirmation=False,
                confirm_channels=[],
                timeout_s=0.0,
                max_reprompts=0,
                reason="Rule 15: resident greeting",
                policy_version=pver,
            )
        return None

    # Rule 16: Anything else -> None
    return None
