"""tests/test_policy.py - Tests for Stage 3 pure policy engine (Rules 0-16)

Implements:
- TEST-T2-NOPROMPT-04: Tier 2 events never emit a prompt.
- TEST-POLICY-PURE-06: decide() called twice with identical input returns identical output.
- TEST-SUPPRESS-08: T_SUPPRESS and PROMPT_CAP prevent repeat prompts (scoped to Rules 7, 10, 11).
- TEST-EXCLUSION-09: an event inside an exclusion zone produces no plan.
- Rules 0-16 coverage per Stage 3 Spec §7.2 & §7.5.
"""

import pytest
from common.schemas import LocatedEvent
from common.config import load_policy_yaml, load_zones_yaml
from board.policy.engine import decide, ContextState

STAGE3_ZONES_YAML = """
calibration_id: calib_test
image_size: [640, 480]
homography: [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
zones:
  - name: near_door
    spoken_as: "near the door"
    polygon_mm: [[0, 0], [750, 0], [750, 750], [0, 750]]
    walkway: true
    exclusion: false
  - name: walkway
    spoken_as: "in the walkway"
    polygon_mm: [[750, 0], [1500, 0], [1500, 1500], [750, 1500]]
    walkway: true
    exclusion: false
  - name: couch
    spoken_as: "by the couch"
    polygon_mm: [[0, 750], [750, 750], [750, 1500], [0, 1500]]
    walkway: false
    exclusion: false
  - name: private
    spoken_as: ""
    polygon_mm: [[2000, 0], [2500, 0], [2500, 500], [2000, 500]]
    walkway: false
    exclusion: true
"""


@pytest.fixture
def policy_cfg():
    return load_policy_yaml("config/policy.yaml")


@pytest.fixture
def zones_cfg():
    return load_zones_yaml(STAGE3_ZONES_YAML, is_content=True)


def _evt(
    etype: str,
    subtype: str = "",
    zone: str = "near_door",
    area: float = 0.0,
    eid: str = "evt_01",
) -> LocatedEvent:
    return LocatedEvent(
        event_id=eid,
        ts="2026-12-03T12:00:00Z",
        type=etype,
        subtype=subtype,
        confidence=0.95,
        bbox=(10, 20, 50, 50),
        zone=zone,
        zone_confidence=0.95,
        area_est_cm2=area,
    )


def test_test_t2_noprompt_04(policy_cfg, zones_cfg):
    """TEST-T2-NOPROMPT-04: Tier 2 occupancy events never emit a prompt."""
    event = _evt("person_present", zone="near_door")
    context = ContextState(
        occupancy="present",
        occupancy_transition="absent->present",
        current_time_s=100.0,
    )
    plan = decide(event, context, policy_cfg, zones_cfg)
    assert plan is not None
    assert plan.tier == 2
    assert plan.action == "lamp_on"
    assert plan.prompt_text is None
    assert plan.requires_confirmation is False
    assert len(plan.confirm_channels) == 0


def test_test_policy_pure_06(policy_cfg, zones_cfg):
    """TEST-POLICY-PURE-06: decide() is deterministic and side-effect free."""
    event = _evt("floor_hazard", subtype="liquid", zone="near_door", area=450.0)
    context = ContextState(
        occupancy="present",
        current_time_s=100.0,
        prompts_issued_last_hour=1,
    )
    plan1 = decide(event, context, policy_cfg, zones_cfg)
    plan2 = decide(event, context, policy_cfg, zones_cfg)
    assert plan1 is not None and plan1 == plan2
    assert plan1.tier == 1
    assert plan1.action == "lamp_on"
    assert plan1.prompt_id == "spill_ask"


def test_test_suppress_08(policy_cfg, zones_cfg):
    """TEST-SUPPRESS-08: T_SUPPRESS and PROMPT_CAP prevent repeat Tier 1/obstacle prompts."""
    event = _evt("floor_hazard", subtype="liquid", zone="couch", area=300.0)

    suppressed = ContextState(
        occupancy="present",
        current_time_s=1000.0,
        zone_last_plan_time_s={"couch": 700.0},
        prompts_issued_last_hour=1,
    )
    assert decide(event, suppressed, policy_cfg, zones_cfg) is None

    allowed = ContextState(
        occupancy="present",
        current_time_s=1650.0,
        zone_last_plan_time_s={"couch": 700.0},
        prompts_issued_last_hour=1,
    )
    assert decide(event, allowed, policy_cfg, zones_cfg) is not None

    capped = ContextState(
        occupancy="present",
        current_time_s=2000.0,
        prompts_issued_last_hour=6,
    )
    assert decide(event, capped, policy_cfg, zones_cfg) is None

    # Prompt cap and T_SUPPRESS MUST NOT block voice commands (Rules 3-6) or Tier 2 (Rules 12-13)
    voice_lamp = decide(
        _evt("voice_command", subtype="lamp", zone="couch"),
        ContextState(
            occupancy="present",
            current_time_s=1000.0,
            zone_last_plan_time_s={"couch": 999.0},
            prompts_issued_last_hour=99,
            command_slots={"on": True},
        ),
        policy_cfg,
        zones_cfg,
    )
    assert voice_lamp is not None and voice_lamp.action == "lamp_on"


def test_test_exclusion_09(policy_cfg, zones_cfg):
    """TEST-EXCLUSION-09: an event inside an exclusion zone produces no plan."""
    event = _evt("floor_hazard", subtype="liquid", zone="private", area=500.0)
    context = ContextState(occupancy="present", current_time_s=100.0)
    assert decide(event, context, policy_cfg, zones_cfg) is None


def test_all_rules_0_to_16(policy_cfg, zones_cfg):
    # Rule 0: safe_idle blocks all plans
    assert decide(_evt("voice_command", "lamp"), ContextState(occupancy="present", safe_idle=True), policy_cfg, zones_cfg) is None

    # Rule 1: override pressed -> enter_safe_idle
    p1 = decide(_evt("override", "pressed"), ContextState(occupancy="present", override_pressed=True), policy_cfg, zones_cfg)
    assert p1 is not None and p1.action == "enter_safe_idle"

    # Rule 2: exclusion
    assert decide(_evt("person_present", zone="private"), ContextState(occupancy="present", occupancy_transition="absent->present"), policy_cfg, zones_cfg) is None

    # Rule 3: voice stop -> cancel_pending
    p3 = decide(_evt("voice_command", "stop"), ContextState(occupancy="present"), policy_cfg, zones_cfg)
    assert p3 is not None and p3.action == "cancel_pending" and p3.prompt_id == "ok"

    # Rule 4: voice lamp on/off -> Tier 2 with confirmation text
    p4_off = decide(_evt("voice_command", "lamp"), ContextState(occupancy="present", command_slots={"on": False}), policy_cfg, zones_cfg)
    assert p4_off is not None and p4_off.tier == 2 and p4_off.action == "lamp_off" and p4_off.prompt_id == "lamp_off_done"

    # Rule 5: voice ac_power & ac_set -> Tier 1 self-confirmed
    p5_set = decide(_evt("voice_command", "ac_set"), ContextState(occupancy="present", command_slots={"temp": 24}), policy_cfg, zones_cfg)
    assert p5_set is not None and p5_set.tier == 1 and p5_set.self_confirmed is True and p5_set.action == "ir_send"
    assert p5_set.action_args == {"code": "ac_24"}
    assert decide(_evt("voice_command", "ac_set"), ContextState(occupancy="present", command_slots={"temp": 12}), policy_cfg, zones_cfg) is None

    # Rule 6: voice ask_temp
    p6_ok = decide(_evt("voice_command", "ask_temp"), ContextState(occupancy="present", current_temp_c=29.5), policy_cfg, zones_cfg)
    assert p6_ok is not None and p6_ok.prompt_id == "temp_now"
    p6_no = decide(_evt("voice_command", "ask_temp"), ContextState(occupancy="present", command_slots={"no_reading": True}), policy_cfg, zones_cfg)
    assert p6_no is not None and p6_no.prompt_id == "no_reading"

    # Rule 7: floor_hazard unknown -> floor_ask, liquid -> spill_ask (lamp_available=True -> T1 lamp_on)
    p7 = decide(_evt("floor_hazard", "unknown", "near_door", 250.0), ContextState(occupancy="present", current_time_s=100.0), policy_cfg, zones_cfg)
    assert p7 is not None and p7.tier == 1 and p7.action == "lamp_on" and p7.prompt_id == "floor_ask"
    assert p7.prompt_text == "Something is on the floor near the door. Please be careful. Shall I turn on the light?"
    p7_liq = decide(_evt("floor_hazard", "liquid", "near_door", 250.0), ContextState(occupancy="present", current_time_s=100.0), policy_cfg, zones_cfg)
    assert p7_liq is not None and p7_liq.tier == 1 and p7_liq.action == "lamp_on" and p7_liq.prompt_id == "spill_ask"

    # Rule 8: large floor_hazard (>= 2000 cm2) -> T3 announce only
    p8 = decide(_evt("floor_hazard", "liquid", "near_door", 2200.0), ContextState(occupancy="present", current_time_s=100.0), policy_cfg, zones_cfg)
    assert p8 is not None and p8.tier == 3 and p8.action == "announce" and p8.prompt_id == "spill_announce"

    # Rule 9: unoccupied floor_hazard -> None
    assert decide(_evt("floor_hazard", "liquid", "near_door", 500.0), ContextState(occupancy="absent"), policy_cfg, zones_cfg) is None

    # Rule 10: object in walkway & lidar_obstacle -> T3 announce
    p10_obj = decide(_evt("floor_hazard", "object", "walkway", 150.0), ContextState(occupancy="present", current_time_s=100.0), policy_cfg, zones_cfg)
    assert p10_obj is not None and p10_obj.tier == 3 and p10_obj.prompt_id == "object_announce"
    p10_obs = decide(_evt("lidar_obstacle", "obstacle", "walkway"), ContextState(occupancy="present", current_time_s=100.0), policy_cfg, zones_cfg)
    assert p10_obs is not None and p10_obs.tier == 3 and p10_obs.prompt_id == "obstacle_announce"
    # Non-walkway object is ignored
    assert decide(_evt("floor_hazard", "object", "couch", 150.0), ContextState(occupancy="present", current_time_s=100.0), policy_cfg, zones_cfg) is None

    # Rule 11: temp_reading > TEMP_HIGH for >= TEMP_DWELL -> T1 ir_send
    p11 = decide(
        _evt("temp_reading"),
        ContextState(occupancy="present", current_temp_c=31.5, temp_dwell_s=610.0, current_time_s=100.0),
        policy_cfg,
        zones_cfg,
    )
    assert p11 is not None and p11.tier == 1 and p11.action == "ir_send" and p11.action_args == {"code": "ac_25"}

    # Rule 12: presence start blocked by manual_hold
    assert decide(
        _evt("lidar_presence"),
        ContextState(occupancy="present", occupancy_transition="absent->present", current_time_s=50.0, manual_hold_until_s=100.0),
        policy_cfg,
        zones_cfg,
    ) is None

    # Rule 13: absent for T_VACANCY -> T2 lamp_off
    p13 = decide(_evt("person_absent"), ContextState(occupancy="absent", vacancy_duration_s=1205.0), policy_cfg, zones_cfg)
    assert p13 is not None and p13.tier == 2 and p13.action == "lamp_off" and p13.prompt_text is None

    # Rule 14: face_result unknown -> T3 announce
    p14 = decide(_evt("face_result", "unknown", "near_door"), ContextState(occupancy="present", is_face_enrolled=False), policy_cfg, zones_cfg)
    assert p14 is not None and p14.tier == 3 and p14.prompt_id == "unknown_person"

    # Rule 15: face_result resident -> greeting (respecting quiet_hours and T_GREET)
    p15 = decide(
        _evt("face_result", "resident", "near_door"),
        ContextState(occupancy="present", is_face_enrolled=True, time_of_day="09:00", current_time_s=2000.0, command_slots={"person_id": "p1", "name": "Kamala"}),
        policy_cfg,
        zones_cfg,
    )
    assert p15 is not None and p15.tier == 3 and p15.prompt_id == "greet_morning" and "Kamala" in (p15.prompt_text or "")
    # Quiet hours suppresses greeting
    assert decide(
        _evt("face_result", "resident", "near_door"),
        ContextState(occupancy="present", is_face_enrolled=True, time_of_day="23:00", current_time_s=2000.0),
        policy_cfg,
        zones_cfg,
    ) is None

    # Rule 16: unknown event -> None
    assert decide(_evt("say_done"), ContextState(occupancy="present"), policy_cfg, zones_cfg) is None


def test_rule7_floor_hazard_prompts_liquid_vs_unknown(policy_cfg, zones_cfg):
    """Rule 7 emits spill_ask only for liquid subtypes and floor_ask for unknown."""
    ctx = ContextState(occupancy="present", current_time_s=100.0)

    p_unk = decide(_evt("floor_hazard", "unknown", "near_door", 250.0), ctx, policy_cfg, zones_cfg)
    assert p_unk is not None
    assert p_unk.tier == 1
    assert p_unk.action == "lamp_on"
    assert p_unk.prompt_id == "floor_ask"
    assert p_unk.prompt_text == "Something is on the floor near the door. Please be careful. Shall I turn on the light?"

    for subtype in ("liquid", "water", "spill", "wet"):
        p_liq = decide(_evt("floor_hazard", subtype, "near_door", 250.0), ctx, policy_cfg, zones_cfg)
        assert p_liq is not None
        assert p_liq.tier == 1
        assert p_liq.action == "lamp_on"
        assert p_liq.prompt_id == "spill_ask"
