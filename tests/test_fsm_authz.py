"""tests/test_fsm_authz.py - Tests for FSM and Authorization Token enforcement

Implements:
- TEST-T1-SAFETY-01: exhaustively explore the FSM and prove no path reaches ACTUATING without CONFIRMED.
- TEST-T1-TIMEOUT-02: no confirmation -> MAX_REPROMPT re-prompts -> ABANDONED -> zero actuations.
- TEST-T1-RACE-03: simultaneous voice 'yes' and gesture thumbs-up -> exactly one token.
- TEST-AUTHZ-05: actuation rejects missing, expired, reused, revoked, or forged tokens.
- 500 ms conflict-to-no, haan/nahi synonyms, say_done timer start, daily audit log & retention.
"""

import itertools
from datetime import datetime, timedelta, timezone
import pytest
from common.schemas import ActionPlan, AuditRecord
from board.actuation.authz import TokenAuthority, AuthToken, serialize_token
from board.interaction.confirm_fsm import ConfirmFSM, FSMState
from board.audit.log import AuditLogger, daily_log_path
from tests.fakes import StandinActuator


@pytest.fixture
def t1_plan():
    return ActionPlan(
        plan_id="pln_test_t1",
        event_id="evt_test_01",
        tier=1,
        action="lamp_on",
        prompt_text="Water near the door. Turn light on?",
        requires_confirmation=True,
        confirm_channels=["voice", "gesture"],
        timeout_s=10.0,
        max_reprompts=1,
        reason="Rule 7",
    )


def test_test_t1_safety_01_exhaustive_fsm(t1_plan):
    """TEST-T1-SAFETY-01: No path reaches ACTUATING without passing CONFIRMED."""
    inputs = ["tick_sub_timeout", "tick_over_timeout", "voice_yes", "voice_no", "gesture_up", "gesture_palm", "none"]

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

                if fsm.state == FSMState.ACTUATING:
                    assert FSMState.CONFIRMED in fsm.history
                    assert fsm.history.index(FSMState.CONFIRMED) < fsm.history.index(FSMState.ACTUATING)


def test_test_t1_timeout_02(t1_plan):
    """TEST-T1-TIMEOUT-02: no confirmation -> MAX_REPROMPT re-prompts -> ABANDONED -> zero actuations."""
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
    assert len(prompts_heard) == 1

    sim_time = 10.1
    fsm.tick()
    assert fsm.state == FSMState.PROMPTING
    assert fsm.reprompt_count == 1
    assert len(prompts_heard) == 2

    sim_time = 20.2
    fsm.tick()
    assert fsm.state == FSMState.ABANDONED
    assert fsm.result is not None and fsm.result.outcome == "abandoned"
    assert fsm.issued_token is None

    res = actuator.execute(t1_plan, fsm.issued_token, current_time=sim_time)
    assert res is False
    assert actuator.execution_log[0]["status"] == "REFUSED_UNAUTHORIZED"


def test_test_t1_race_03(t1_plan):
    """TEST-T1-RACE-03: simultaneous voice 'yes' and gesture thumbs-up -> exactly one token."""
    sim_time = 50.0
    auth = TokenAuthority()
    fsm = ConfirmFSM(token_authority=auth, clock_fn=lambda: sim_time)
    fsm.start_plan(t1_plan)

    fsm.on_voice_input("haan")
    token_1 = fsm.issued_token
    assert token_1 is not None

    fsm.on_gesture_input("thumbs_up")
    token_2 = fsm.issued_token
    assert token_1 == token_2


def test_conflict_window_and_say_done(t1_plan):
    sim_time = 10.0
    auth = TokenAuthority()
    fsm = ConfirmFSM(
        token_authority=auth,
        clock_fn=lambda: sim_time,
        conflict_window_s=0.5,
        defer_timer_until_say_done=True,
    )
    fsm.start_plan(t1_plan)

    # Stale input before prompt started is ignored
    fsm.on_gesture_input("thumbs_up", input_ts=5.0)
    assert fsm.state == FSMState.PROMPTING

    # Timer does not expire before say_done
    sim_time = 25.0
    fsm.tick()
    assert fsm.state == FSMState.PROMPTING

    # Start timer on say_done
    fsm.on_say_done(ts=sim_time)
    fsm.on_voice_input("yes")
    sim_time += 0.2
    fsm.tick()
    assert fsm.state == FSMState.PROMPTING  # waiting out 500 ms conflict window

    # Conflicting "nahi" within 500 ms resolves to DECLINED with zero tokens
    fsm.on_voice_input("nahi")
    assert fsm.state == FSMState.DECLINED
    assert fsm.conflict_detected is True
    assert fsm.issued_token is None


def test_test_authz_05(t1_plan):
    """TEST-AUTHZ-05: actuation rejects missing, expired, reused, revoked, or forged tokens."""
    sim_time = 100.0
    secret = b"boot-secret-key-32-bytes-long-00"
    issuer = TokenAuthority(secret_key=secret, default_ttl_s=10.0)
    consumer = TokenAuthority(secret_key=secret, default_ttl_s=10.0)
    actuator = StandinActuator(issuer)

    assert actuator.execute(t1_plan, None, current_time=sim_time) is False

    valid_token = issuer.issue_token(t1_plan.plan_id, t1_plan.action, t1_plan.tier, current_time=sim_time, ttl_s=10.0)
    assert actuator.execute(t1_plan, valid_token, current_time=sim_time + 1.0) is True
    assert actuator.execute(t1_plan, valid_token, current_time=sim_time + 2.0) is False

    # Cross-process consumer dict verification + replay rejection
    tok_2 = issuer.issue_token(t1_plan.plan_id, t1_plan.action, t1_plan.tier, current_time=sim_time, ttl_s=10.0)
    tok_dict = serialize_token(tok_2)
    assert consumer.verify_token_dict(tok_dict, expected_action=t1_plan.action, current_time=sim_time + 1.0) is True
    assert consumer.verify_token_dict(tok_dict, expected_action=t1_plan.action, current_time=sim_time + 1.5) is False

    # Revoke all live tokens
    tok_3 = issuer.issue_token(t1_plan.plan_id, t1_plan.action, t1_plan.tier, current_time=sim_time, ttl_s=10.0)
    assert issuer.revoke_all() >= 1
    assert actuator.execute(t1_plan, tok_3, current_time=sim_time + 0.5) is False

    expired_token = issuer.issue_token(t1_plan.plan_id, t1_plan.action, t1_plan.tier, current_time=sim_time, ttl_s=5.0)
    assert actuator.execute(t1_plan, expired_token, current_time=sim_time + 6.0) is False

    forged_token = AuthToken("tok_forged_123", t1_plan.plan_id, t1_plan.action, t1_plan.tier, sim_time, sim_time + 30.0, "bad_sig")
    assert actuator.execute(t1_plan, forged_token, current_time=sim_time) is False


def test_audit_log_append_and_rotation(tmp_path):
    now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
    log_file = daily_log_path(str(tmp_path), dt=now)
    old_file = daily_log_path(str(tmp_path), dt=now - timedelta(days=45))
    with open(old_file, "w", encoding="utf-8") as f:
        f.write("{}\n")

    logger = AuditLogger(log_file, max_bytes=512)
    r1 = AuditRecord(
        ts="2026-12-03T12:00:00Z",
        event_id="evt_01",
        plan_id="pln_01",
        tier=1,
        action="lamp_on",
        confirmed_by="gesture",
        executed=True,
        result="ok",
        policy_version="1.1.0",
        rule=7,
        zone="near_door",
        outcome="confirmed",
        profile="demo",
    )
    logger.log_record(r1)
    recs = logger.read_records()
    assert len(recs) == 1
    assert recs[0].plan_id == "pln_01"
    assert recs[0].rule == 7

    removed = logger.rotate_old_logs(retention_days=30, now=now)
    assert removed == 1


@pytest.mark.parametrize("conflict_window_s,defer_timer", [(0.5, True), (0.5, False), (0.0, True)])
def test_test_t1_safety_01_production_config(t1_plan, conflict_window_s, defer_timer):
    """TEST-T1-SAFETY-01 (review R-03): same invariant under the configuration BrainAdapter
    actually uses (500 ms conflict window, timer deferred until say_done), with say_done,
    cancel and sub-window ticks in the input alphabet. Also checks the token: one is issued
    only after CONFIRMED, and never for a plan that did not confirm."""
    inputs = ["tick_window", "tick_over_timeout", "say_done", "voice_yes", "voice_no",
              "gesture_up", "gesture_palm", "cancel"]
    for length in range(1, 5):
        for seq in itertools.product(inputs, repeat=length):
            clock = {"t": 100.0}
            fsm = ConfirmFSM(token_authority=TokenAuthority(), clock_fn=lambda: clock["t"],
                             conflict_window_s=conflict_window_s, defer_timer_until_say_done=defer_timer)
            fsm.start_plan(t1_plan)
            for step in seq:
                if step == "tick_window":
                    clock["t"] += 0.6
                    fsm.tick()
                elif step == "tick_over_timeout":
                    clock["t"] += 15.0
                    fsm.tick()
                elif step == "say_done":
                    fsm.on_say_done()
                elif step == "voice_yes":
                    fsm.on_voice_input("yes")
                elif step == "voice_no":
                    fsm.on_voice_input("no")
                elif step == "gesture_up":
                    fsm.on_gesture_input("thumbs_up")
                elif step == "gesture_palm":
                    fsm.on_gesture_input("open_palm")
                elif step == "cancel":
                    fsm.cancel("test")

                h = fsm.history
                if FSMState.ACTUATING in h:
                    assert FSMState.CONFIRMED in h
                    assert h.index(FSMState.CONFIRMED) < h.index(FSMState.ACTUATING)
                if fsm.issued_token is not None:
                    assert FSMState.CONFIRMED in h, seq
                    assert fsm.result is not None
                if FSMState.CONFIRMED not in h:
                    assert fsm.issued_token is None, seq
                if any(s in h for s in (FSMState.DECLINED, FSMState.ABANDONED)):
                    assert FSMState.ACTUATING not in h, seq
