"""tests/test_policy.py - Tests for pure policy engine

Implements:
- TEST-T2-NOPROMPT-04: Tier 2 events never emit a prompt.
- TEST-POLICY-PURE-06: decide() called twice with identical input returns identical output and touches no global state.
- TEST-SUPPRESS-08: T_SUPPRESS and PROMPT_CAP prevent repeat prompts.
- TEST-EXCLUSION-09: an event inside an exclusion zone produces no plan.
"""

import pytest
from common.schemas import LocatedEvent, ActionPlan
from common.config import load_policy_yaml, load_zones_yaml
from board.policy.engine import decide, ContextState


@pytest.fixture
def policy_cfg():
    return load_policy_yaml("config/policy.yaml")


@pytest.fixture
def zones_cfg():
    return load_zones_yaml("config/zones.yaml")


def test_test_t2_noprompt_04(policy_cfg, zones_cfg):
    """TEST-T2-NOPROMPT-04: Tier 2 events never emit a prompt."""
    event = LocatedEvent(
        event_id="evt_enter_01",
        ts="2026-10-12T12:00:00Z",
        type="person_entered",
        subtype="",
        confidence=0.95,
        bbox=(0, 0, 100, 100),
        zone="kitchen_door",
        zone_confidence=0.9,
        area_est_cm2=0.0,
    )
    context = ContextState(
        occupancy="present",
        occupancy_transition="absent->present",
    )

    plan = decide(event, context, policy_cfg, zones_cfg)
    assert plan is not None
    assert plan.tier == 2
    assert plan.action == "raise_lighting"
    # Verification: Tier 2 events never emit a prompt or require confirmation
    assert plan.prompt_text is None
    assert plan.requires_confirmation is False
    assert len(plan.confirm_channels) == 0


def test_test_policy_pure_06(policy_cfg, zones_cfg):
    """TEST-POLICY-PURE-06: decide() called twice with identical input returns identical output and touches no global state."""
    event = LocatedEvent(
        event_id="evt_water_01",
        ts="2026-10-12T12:00:00Z",
        type="floor_hazard",
        subtype="liquid",
        confidence=0.92,
        bbox=(100, 200, 50, 50),
        zone="kitchen_door",
        zone_confidence=0.95,
        area_est_cm2=450.0,
    )
    context = ContextState(
        occupancy="present",
        current_time_s=100.0,
        prompts_issued_last_hour=1,
    )

    # First call
    plan1 = decide(event, context, policy_cfg, zones_cfg)
    # Second call with identical inputs
    plan2 = decide(event, context, policy_cfg, zones_cfg)

    assert plan1 is not None
    assert plan2 is not None
    assert plan1 == plan2
    assert plan1.to_dict() == plan2.to_dict()
    assert plan1.tier == 1
    assert plan1.action == "dispatch_floor_cleaner"


def test_test_suppress_08(policy_cfg, zones_cfg):
    """TEST-SUPPRESS-08: T_SUPPRESS and PROMPT_CAP prevent repeat prompts."""
    event = LocatedEvent(
        event_id="evt_water_02",
        ts="2026-10-12T12:00:00Z",
        type="floor_hazard",
        subtype="liquid",
        confidence=0.90,
        bbox=(100, 200, 50, 50),
        zone="couch",
        zone_confidence=0.95,
        area_est_cm2=300.0,
    )

    # 1. Test T_SUPPRESS: last plan was 300s ago (< T_SUPPRESS=900s)
    context_suppressed = ContextState(
        occupancy="present",
        current_time_s=1000.0,
        zone_last_plan_time_s={"couch": 700.0},  # elapsed = 300s < 900s
        prompts_issued_last_hour=1,
    )
    plan_suppressed = decide(event, context_suppressed, policy_cfg, zones_cfg)
    assert plan_suppressed is None

    # After T_SUPPRESS has passed (elapsed = 950s > 900s)
    context_allowed = ContextState(
        occupancy="present",
        current_time_s=1650.0,
        zone_last_plan_time_s={"couch": 700.0},
        prompts_issued_last_hour=1,
    )
    plan_allowed = decide(event, context_allowed, policy_cfg, zones_cfg)
    assert plan_allowed is not None
    assert plan_allowed.tier == 1

    # 2. Test PROMPT_CAP: prompts_issued_last_hour >= 6 (limit)
    context_capped = ContextState(
        occupancy="present",
        current_time_s=2000.0,
        prompts_issued_last_hour=6,
    )
    plan_capped = decide(event, context_capped, policy_cfg, zones_cfg)
    assert plan_capped is None


def test_test_exclusion_09(policy_cfg, zones_cfg):
    """TEST-EXCLUSION-09: an event inside an exclusion zone produces no plan."""
    # 'bedroom_doorway' is marked exclusion: true in config/zones.yaml
    event_exclusion = LocatedEvent(
        event_id="evt_water_excl",
        ts="2026-10-12T12:00:00Z",
        type="floor_hazard",
        subtype="liquid",
        confidence=0.95,
        bbox=(10, 10, 50, 50),
        zone="bedroom_doorway",
        zone_confidence=0.98,
        area_est_cm2=500.0,
    )
    context = ContextState(
        occupancy="present",
        current_time_s=100.0,
        prompts_issued_last_hour=0,
    )

    plan = decide(event_exclusion, context, policy_cfg, zones_cfg)
    assert plan is None
