"""board/policy/engine.py - Pure severity policy decision engine for SAHAY

Implements decide(event, context, policy_cfg) -> ActionPlan | None
per SAHAY Master Brief Chapter 6.5.

RULE: Pure function (no I/O, no clock, no globals).
All behavior parameterized by policy_cfg.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Set
from common.schemas import LocatedEvent, ActionPlan
from common.config import PolicyConfig, ZonesConfig

WET_SET: Set[str] = {"liquid", "water", "spill", "wet"}
OILY_SET: Set[str] = {"oil", "grease", "oily"}


@dataclass(frozen=True)
class ContextState:
    occupancy: str                                # "present" | "absent"
    occupancy_transition: Optional[str] = None    # "absent->present" | None
    vacancy_duration_s: float = 0.0               # how long occupancy has been absent
    current_temp_c: float = 25.0
    temp_dwell_s: float = 0.0                     # duration temp has exceeded TEMP_HIGH
    time_of_day: str = "12:00"                    # HH:MM
    is_quiet_hours: bool = False
    is_face_enrolled: bool = True
    face_similarity: float = 1.0
    zone_last_plan_time_s: Dict[str, float] = field(default_factory=dict)
    current_time_s: float = 0.0
    prompts_issued_last_hour: int = 0
    zone_exclusion: bool = False                  # whether event zone is marked exclusion


def is_in_quiet_hours(time_str: str, qh_start: str, qh_end: str) -> bool:
    """Check if time_str (HH:MM) is between qh_start and qh_end."""
    # handles wrap-around, e.g. 22:00 to 06:00
    if qh_start > qh_end:
        return time_str >= qh_start or time_str < qh_end
    else:
        return qh_start <= time_str < qh_end


def decide(
    event: LocatedEvent,
    context: ContextState,
    policy_cfg: PolicyConfig,
    zones_cfg: Optional[ZonesConfig] = None,
) -> Optional[ActionPlan]:
    """Pure decision function.
    Returns ActionPlan if an action is warranted, or None if suppressed or no action.
    """
    # 1. Hard Exclusion check (TEST-EXCLUSION-09)
    if context.zone_exclusion:
        return None
    if zones_cfg and event.zone in zones_cfg.zones:
        if zones_cfg.zones[event.zone].exclusion:
            return None

    timings = policy_cfg.timings
    thresholds = policy_cfg.thresholds
    limits = policy_cfg.limits

    # 2. Prompt cap limit
    prompt_cap = limits.get("PROMPT_CAP_PER_HOUR", 6)
    if context.prompts_issued_last_hour >= prompt_cap:
        # Suppress all Tier 1 prompts
        return None

    # 3. Zone suppression check (TEST-SUPPRESS-08)
    if event.zone in context.zone_last_plan_time_s:
        elapsed = context.current_time_s - context.zone_last_plan_time_s[event.zone]
        if elapsed < timings.T_SUPPRESS:
            return None

    # Resolve zone spoken name
    zone_spoken = event.zone
    if zones_cfg and event.zone in zones_cfg.zones:
        zone_spoken = zones_cfg.zones[event.zone].spoken_as

    # Condition: floor_hazard
    if event.type == "floor_hazard":
        if context.occupancy == "absent":
            # Master Brief 6.5: occupancy = absent -> log only, re-evaluate on return
            return None

        # Check if oily or area >= AREA_HUMAN_ONLY
        is_oily = event.subtype in OILY_SET
        is_large = event.area_est_cm2 >= thresholds.AREA_HUMAN_ONLY

        if is_oily or is_large:
            # Master Brief 6.5: prompt, announce only, no actuation
            prompt_msg = f"Hazard detected {zone_spoken}. Please exercise caution."
            return ActionPlan(
                plan_id=f"pln_{event.event_id}_hazard_warn",
                event_id=event.event_id,
                tier=1,
                action="announce_hazard_caution",
                prompt_text=prompt_msg,
                requires_confirmation=True,
                confirm_channels=["voice", "gesture"],
                timeout_s=timings.T_CONFIRM,
                max_reprompts=timings.MAX_REPROMPT,
                reason="T1: Floor hazard warning (human-only resolution needed)",
            )

        # Routine floor hazard: area >= AREA_MIN, subtype in WET_SET, occupancy = present
        is_wet = event.subtype in WET_SET
        if is_wet and event.area_est_cm2 >= thresholds.AREA_MIN:
            prompt_msg = f"Water on the floor {zone_spoken}. Shall I send the cleaner?"
            return ActionPlan(
                plan_id=f"pln_{event.event_id}_cleaner",
                event_id=event.event_id,
                tier=1,
                action="dispatch_floor_cleaner",
                prompt_text=prompt_msg,
                requires_confirmation=True,
                confirm_channels=["voice", "gesture"],
                timeout_s=timings.T_CONFIRM,
                max_reprompts=timings.MAX_REPROMPT,
                reason="T1: routine floor hazard with stand-in actuator",
            )
        return None

    # Condition: temperature high
    if event.type == "environmental" and event.subtype == "temperature":
        if context.occupancy == "present":
            if context.current_temp_c > thresholds.TEMP_HIGH and context.temp_dwell_s >= thresholds.TEMP_DWELL:
                return ActionPlan(
                    plan_id=f"pln_{event.event_id}_temp_step",
                    event_id=event.event_id,
                    tier=1,
                    action="ir_temperature_step",
                    prompt_text=f"Room temperature is high. Shall I lower it?",
                    requires_confirmation=True,
                    confirm_channels=["voice", "gesture"],
                    timeout_s=timings.T_CONFIRM,
                    max_reprompts=timings.MAX_REPROMPT,
                    reason="T1: climate comfort step via IR",
                )
        return None

    # Condition: person_entered (Tier 2 occupancy lighting)
    if event.type == "person_entered":
        if context.occupancy_transition == "absent->present":
            return ActionPlan(
                plan_id=f"pln_{event.event_id}_light_on",
                event_id=event.event_id,
                tier=2,
                action="raise_lighting",
                prompt_text=None,
                requires_confirmation=False,
                confirm_channels=[],
                timeout_s=0.0,
                max_reprompts=0,
                reason="T2: ambient occupancy lighting",
            )
        return None

    # Condition: vacancy (Tier 2 ambient power-save)
    if event.type == "occupancy_check":
        if context.occupancy == "absent" and context.vacancy_duration_s >= timings.T_VACANCY:
            return ActionPlan(
                plan_id=f"pln_{event.event_id}_power_save",
                event_id=event.event_id,
                tier=2,
                action="power_save_dim",
                prompt_text=None,
                requires_confirmation=False,
                confirm_channels=[],
                timeout_s=0.0,
                max_reprompts=0,
                reason="T2: ambient vacancy power-save",
            )
        return None

    # Condition: face_unknown (Tier 3 visitor announcement)
    if event.type == "person_face":
        if not context.is_face_enrolled or context.face_similarity < thresholds.FACE_THRESH:
            quiet = is_in_quiet_hours(
                context.time_of_day,
                policy_cfg.quiet_hours.start,
                policy_cfg.quiet_hours.end,
            )
            if quiet:
                return ActionPlan(
                    plan_id=f"pln_{event.event_id}_visitor_t3",
                    event_id=event.event_id,
                    tier=3,
                    action="announce_and_escalate_visitor",
                    prompt_text="Visitor at the door during quiet hours.",
                    requires_confirmation=False,
                    confirm_channels=[],
                    timeout_s=0.0,
                    max_reprompts=0,
                    reason="T3: unknown visitor in quiet hours (escalation roadmap)",
                )
            else:
                return ActionPlan(
                    plan_id=f"pln_{event.event_id}_visitor_t3",
                    event_id=event.event_id,
                    tier=3,
                    action="announce_visitor",
                    prompt_text="Visitor at the door.",
                    requires_confirmation=False,
                    confirm_channels=[],
                    timeout_s=0.0,
                    max_reprompts=0,
                    reason="T3: unknown visitor announcement",
                )
        return None

    return None
