"""tests/test_config.py - Tests for schemas and configuration loaders

Implements TEST-CONFIG-07: invalid configs are rejected with a clear message.
Also verifies LocatedEvent, ActionPlan, ConfirmResult, AuditRecord serialization and validation.
"""

import pytest
from common.schemas import (
    LocatedEvent,
    ActionPlan,
    ConfirmResult,
    AuditRecord,
    ALLOWED_TIERS,
)
from common.config import (
    load_policy_yaml,
    load_zones_yaml,
    load_enrolled_yaml,
    ConfigValidationError,
)


def test_located_event_validation():
    # Valid event
    evt = LocatedEvent(
        event_id="evt_01",
        ts="2026-10-12T12:00:00Z",
        type="floor_hazard",
        subtype="liquid",
        confidence=0.9,
        bbox=(10, 20, 100, 200),
        zone="kitchen_door",
        zone_confidence=0.95,
        area_est_cm2=350.0,
    )
    assert evt.event_id == "evt_01"
    json_str = evt.to_json()
    evt2 = LocatedEvent.from_json(json_str)
    assert evt == evt2

    # Empty event_id
    with pytest.raises(ValueError, match="event_id must not be empty"):
        LocatedEvent(
            event_id="",
            ts="2026-10-12T12:00:00Z",
            type="floor_hazard",
            subtype="liquid",
            confidence=0.9,
            bbox=(10, 20, 100, 200),
            zone="kitchen_door",
            zone_confidence=0.95,
            area_est_cm2=350.0,
        )

    # Invalid confidence
    with pytest.raises(ValueError, match="confidence must be between 0 and 1"):
        LocatedEvent(
            event_id="evt_02",
            ts="2026-10-12T12:00:00Z",
            type="floor_hazard",
            subtype="liquid",
            confidence=1.5,
            bbox=(10, 20, 100, 200),
            zone="kitchen_door",
            zone_confidence=0.95,
            area_est_cm2=350.0,
        )

    # Empty zone
    with pytest.raises(ValueError, match="zone must not be empty"):
        LocatedEvent(
            event_id="evt_03",
            ts="2026-10-12T12:00:00Z",
            type="floor_hazard",
            subtype="liquid",
            confidence=0.9,
            bbox=(10, 20, 100, 200),
            zone="   ",
            zone_confidence=0.95,
            area_est_cm2=350.0,
        )


def test_action_plan_validation():
    # Valid Tier 1
    plan = ActionPlan(
        plan_id="pln_01",
        event_id="evt_01",
        tier=1,
        action="dispatch_floor_cleaner",
        prompt_text="Water on floor. Clean?",
        requires_confirmation=True,
        confirm_channels=["voice", "gesture"],
        timeout_s=20.0,
        max_reprompts=1,
        reason="Routine hazard",
    )
    assert plan.tier == 1
    plan_json = plan.to_json()
    plan2 = ActionPlan.from_json(plan_json)
    assert plan == plan2

    # Tier 1 without requires_confirmation must fail
    with pytest.raises(ValueError, match="Tier 1 action plan must require confirmation"):
        ActionPlan(
            plan_id="pln_02",
            event_id="evt_01",
            tier=1,
            action="dispatch_floor_cleaner",
            prompt_text="Water on floor. Clean?",
            requires_confirmation=False,
            confirm_channels=["voice", "gesture"],
            timeout_s=20.0,
            max_reprompts=1,
            reason="Invalid T1",
        )

    # Tier 2 with requires_confirmation must fail
    with pytest.raises(ValueError, match="Tier 2 action plan cannot require confirmation"):
        ActionPlan(
            plan_id="pln_03",
            event_id="evt_01",
            tier=2,
            action="raise_lighting",
            prompt_text=None,
            requires_confirmation=True,
            confirm_channels=[],
            timeout_s=0.0,
            max_reprompts=0,
            reason="Invalid T2",
        )

    # Negative timeout
    with pytest.raises(ValueError, match="timeout_s cannot be negative"):
        ActionPlan(
            plan_id="pln_04",
            event_id="evt_01",
            tier=1,
            action="dispatch_floor_cleaner",
            prompt_text="Prompt",
            requires_confirmation=True,
            confirm_channels=["voice"],
            timeout_s=-5.0,
            max_reprompts=1,
            reason="Invalid timeout",
        )


def test_test_config_07_invalid_configs_rejected():
    """TEST-CONFIG-07: invalid configs are rejected with a clear message."""
    # 1. Missing required key in policy
    invalid_policy_yaml = """
    version: 1.0.3
    timings:
      T_CONFIRM: 20
    """
    with pytest.raises(ConfigValidationError, match="missing required section"):
        load_policy_yaml(invalid_policy_yaml, is_content=True)

    # 2. Negative timing threshold
    negative_timing_yaml = """
    version: 1.0.3
    timings:
      T_CONFIRM: -10
      MAX_REPROMPT: 1
      T_SUPPRESS: 900
      T_VACANCY: 1200
    thresholds:
      AREA_MIN: 200
      AREA_HUMAN_ONLY: 2000
      FACE_THRESH: 0.62
      TEMP_HIGH: 30
      TEMP_DWELL: 600
    limits:
      PROMPT_CAP_PER_HOUR: 6
    quiet_hours:
      start: "22:00"
      end: "06:00"
    """
    with pytest.raises(ConfigValidationError, match="must be non-negative"):
        load_policy_yaml(negative_timing_yaml, is_content=True)

    # 3. Invalid zones polygon (< 3 vertices)
    invalid_zones_yaml = """
    scan_id: scan_01
    origin: {x_mm: 0, y_mm: 0, theta_deg: 0}
    camera_homography: [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    zones:
      - name: invalid_poly
        spoken_as: "corridor"
        polygon_mm: [[0, 0], [100, 100]]
        exclusion: false
    """
    with pytest.raises(ConfigValidationError, match="polygon must have at least 3 vertices"):
        load_zones_yaml(invalid_zones_yaml, is_content=True)


def test_valid_config_files():
    # Test loading actual files from config/
    policy = load_policy_yaml("config/policy.yaml")
    assert policy.version == "1.0.3"
    assert policy.timings.T_CONFIRM == 20.0
    assert policy.thresholds.AREA_MIN == 200.0

    zones = load_zones_yaml("config/zones.yaml")
    assert "kitchen_door" in zones.zones
    assert zones.zones["bedroom_doorway"].exclusion is True

    enrolled = load_enrolled_yaml("config/enrolled.yaml")
    assert len(enrolled.enrolled) == 2
    assert enrolled.enrolled[0].id == "person_01"
