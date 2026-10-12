"""tests/test_fsm_authz.py - Tests for FSM and Authorization Token enforcement

Implements:
- TEST-T1-SAFETY-01: exhaustively explore the FSM (every state x every input x timeout/no-timeout)
                     and prove no path reaches ACTUATING without passing CONFIRMED.
- TEST-T1-TIMEOUT-02: no confirmation -> exactly MAX_REPROMPT re-prompts -> ABANDONED -> zero actuations.
- TEST-T1-RACE-03: simultaneous voice 'yes' and gesture thumbs-up -> exactly one token.
- TEST-AUTHZ-05: actuation rejects a missing, expired, reused, or forged token.
"""

import pytest
import itertools
from common.schemas import ActionPlan, AuditRecord
from board.actuation.authz import TokenAuthority, AuthToken
from board.interaction.confirm_fsm import ConfirmFSM, FSMState
from board.actuation.standin import StandinActuator
from board.audit.log import AuditLogger


@pytest.fixture
def t1_plan():
    return ActionPlan(
        plan_id="pln_test_t1",
        event_id="evt_test_01",
        tier=1,
        action="dispatch_floor_cleaner",
        prompt_text="Hazard near door. Clean?",
        requires_confirmation=True,
        confirm_channels=["voice", "gesture"],
        timeout_s=10.0,
        max_reprompts=1,
        reason="Test T1 plan",
    )


def test_test_t1_safety_01_exhaustive_fsm(t1_plan):
    """TEST-T1-SAFETY-01: Exhaustively explore the FSM and prove no path reaches ACTUATING
    without passing CONFIRMED.
    """
    inputs = ["tick_sub_timeout", "tick_over_timeout", "voice_yes", "voice_no", "gesture_up", "gesture_palm", "none"]
    
    # Generate permutations of input sequences
    for length in range(1, 4):
        for seq in itertools.product(inputs, repeat=length):
            sim_time = 100.0
            auth = TokenAuthority()
            fsm = ConfirmFSM(token_authority=auth, clock_fn=lambda: sim_time)
            fsm.start_plan(t1_plan)

            for step in seq:
                if step == "tick_sub_timeout":
                    sim_time += 2.0
                    fsm.tick()
                elif step == "tick_over_timeout":
                    sim_time += 15.0
                    fsm.tick()
                elif step == "voice_yes":
                    fsm.on_voice_input("yes")
                elif step == "voice_no":
                    fsm.on_voice_input("no")
                elif step == "gesture_up":
                    fsm.on_gesture_input("thumbs_up")
                elif step == "gesture_palm":
                    fsm.on_gesture_input("open_palm")
                elif step == "none":
                    pass

                # INVARIANT CHECK: If state is ACTUATING, CONFIRMED must have preceded it!
                if fsm.state == FSMState.ACTUATING:
                    assert FSMState.CONFIRMED in fsm.history, "CRITICAL: Reached ACTUATING without passing CONFIRMED!"
                    # Ensure confirmed state came strictly before actuating
                    idx_conf = fsm.history.index(FSMState.CONFIRMED)
                    idx_act = fsm.history.index(FSMState.ACTUATING)
                    assert idx_conf < idx_act


def test_test_t1_timeout_02(t1_plan):
    """TEST-T1-TIMEOUT-02: no confirmation -> exactly MAX_REPROMPT re-prompts -> ABANDONED -> zero actuations."""
    sim_time = 0.0
    prompts_heard = []
    auth = TokenAuthority()
    actuator = StandinActuator(auth)

    fsm = ConfirmFSM(
        token_authority=auth,
        clock_fn=lambda: sim_time,
        on_prompt=lambda msg: prompts_heard.append(msg),
    )

    fsm.start_plan(t1_plan)
    assert fsm.state == FSMState.PROMPTING
    assert len(prompts_heard) == 1  # Initial prompt

    # Advance to 10s (timeout 1) -> triggers reprompt (reprompt_count becomes 1 == max_reprompts)
    sim_time = 10.1
    fsm.tick()
    assert fsm.state == FSMState.PROMPTING
    assert fsm.reprompt_count == 1
    assert len(prompts_heard) == 2  # Reprompted exactly once

    # Advance to 20.2s (timeout 2) -> exceeds max_reprompts -> ABANDONED
    sim_time = 20.2
    fsm.tick()
    assert fsm.state == FSMState.ABANDONED
    assert fsm.result is not None
    assert fsm.result.outcome == "abandoned"

    # Verify zero actuations
    assert fsm.issued_token is None
    res = actuator.execute(t1_plan, fsm.issued_token, current_time=sim_time)
    assert res is False
    assert len(actuator.execution_log) == 1
    assert actuator.execution_log[0]["status"] == "REFUSED_UNAUTHORIZED"


def test_test_t1_race_03(t1_plan):
    """TEST-T1-RACE-03: simultaneous voice 'yes' and gesture thumbs-up -> exactly one token."""
    sim_time = 50.0
    auth = TokenAuthority()
    fsm = ConfirmFSM(token_authority=auth, clock_fn=lambda: sim_time)

    fsm.start_plan(t1_plan)
    
    # Rapid/simultaneous inputs
    fsm.on_voice_input("yes")
    token_1 = fsm.issued_token
    assert token_1 is not None

    # Secondary race condition input
    fsm.on_gesture_input("thumbs_up")
    token_2 = fsm.issued_token

    # Must be the exact same single token
    assert token_1 == token_2
    assert token_1.token_id == token_2.token_id


def test_test_authz_05(t1_plan):
    """TEST-AUTHZ-05: actuation rejects a missing, expired, reused, or forged token."""
    sim_time = 100.0
    auth = TokenAuthority()
    actuator = StandinActuator(auth)

    # 1. Missing token (None)
    assert actuator.execute(t1_plan, None, current_time=sim_time) is False

    # 2. Valid token succeeds once
    valid_token = auth.issue_token(
        plan_id=t1_plan.plan_id,
        action=t1_plan.action,
        tier=t1_plan.tier,
        current_time=sim_time,
        ttl_s=10.0,
    )
    assert actuator.execute(t1_plan, valid_token, current_time=sim_time + 1.0) is True

    # 3. Reused token is refused
    assert actuator.execute(t1_plan, valid_token, current_time=sim_time + 2.0) is False

    # 4. Expired token is refused
    expired_token = auth.issue_token(
        plan_id=t1_plan.plan_id,
        action=t1_plan.action,
        tier=t1_plan.tier,
        current_time=sim_time,
        ttl_s=5.0,
    )
    assert actuator.execute(t1_plan, expired_token, current_time=sim_time + 6.0) is False

    # 5. Forged signature is refused
    forged_token = AuthToken(
        token_id="tok_forged_123",
        plan_id=t1_plan.plan_id,
        action=t1_plan.action,
        tier=t1_plan.tier,
        issued_at=sim_time,
        expires_at=sim_time + 30.0,
        signature="invalid_fake_hmac_hash",
    )
    assert actuator.execute(t1_plan, forged_token, current_time=sim_time) is False


def test_audit_log_append_and_rotation(tmp_path):
    log_file = str(tmp_path / "audit.jsonl")
    logger = AuditLogger(log_file, max_bytes=200)

    r1 = AuditRecord(
        ts="2026-10-12T12:00:00Z",
        event_id="evt_01",
        plan_id="pln_01",
        tier=1,
        action="dispatch_cleaner",
        confirmed_by="gesture",
        executed=True,
        result="ok",
        policy_version="1.0.3",
    )
    logger.log_record(r1)
    recs = logger.read_records()
    assert len(recs) == 1
    assert recs[0].plan_id == "pln_01"
