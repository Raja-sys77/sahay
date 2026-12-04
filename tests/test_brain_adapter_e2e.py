"""tests/test_brain_adapter_e2e.py - End-to-end BrainAdapter path (review finding R-02).

Drives the real BrainAdapter (policy -> ConfirmFSM -> token -> command queue) and the
real consumer-side verify_output_command. No component under test is mocked.

Clocks are injected the same way production wires them: a monotonic FSM clock and a
wall clock (time.time()-like, ~1.7e9) that stamps event envelopes. The two domains are
deliberately far apart so any mixing of them shows up.
"""

from __future__ import annotations

import queue

import pytest

from board.actuation.authz import TokenAuthority
from board.audit.log import AuditLogger
from board.brain.adapter import BrainAdapter
from board.interaction.confirm_fsm import FSMState
from board.runtime.procs import verify_output_command
from common.config import load_all_configs
from common.schemas import make_event

SECRET = b"review-test-secret-0123456789ab"
WALL_OFFSET = 1_790_000_000.0  # wall clock = monotonic + offset


@pytest.fixture
def rig(tmp_path):
    cfg = load_all_configs("demo", "config")
    clock = {"mono": 1000.0}
    io_q: "queue.Queue" = queue.Queue()
    adapter = BrainAdapter(
        policy_cfg=cfg.policy,
        zones_cfg=cfg.zones,
        prompts_cfg=cfg.prompts,
        audit_logger=AuditLogger(str(tmp_path / "audit.jsonl")),
        token_authority=TokenAuthority(secret_key=SECRET, default_ttl_s=cfg.policy.timings.TOKEN_TTL_S),
        clock_fn=lambda: clock["mono"],
        wall_clock_fn=lambda: clock["mono"] + WALL_OFFSET,
        audio_cmd_q=queue.Queue(),
        io_cmd_q=io_q,
        gesture_cmd_q=queue.Queue(),
        boot_stable=True,
    )
    zone = next(z for z, v in cfg.zones.zones.items() if not v.exclusion)
    return adapter, clock, io_q, zone


def _wall(clock):
    return clock["mono"] + WALL_OFFSET


def _start_spill_prompt(adapter, clock, zone):
    adapter.handle_event(
        make_event("person_present", {"count": 1, "boxes": [[100, 100, 50, 150]], "zone": zone, "conf": [0.9]},
                   source="p_vision", ts=_wall(clock))
    )
    plan = adapter.handle_event(
        make_event(
            "floor_hazard",
            {"kind": "liquid", "conf": 0.9, "bbox": [10, 10, 50, 50], "zone": zone, "area_cm2": 500.0,
             "cleared": False, "persist_s": 3.0, "hazard_id": "hz_review"},
            source="p_vision",
            ts=_wall(clock),
        )
    )
    assert plan is not None and plan.tier == 1, "Rule 7 should produce a Tier 1 plan"
    assert adapter.fsm.state == FSMState.PROMPTING


def _drain_tier1_lamp_cmds(io_q, plan_prefix="pln_"):
    cmds = []
    while not io_q.empty():
        c = io_q.get_nowait()
        if c["type"] == "lamp" and c.get("token") and c["token"].get("tier") == 1:
            cmds.append(c)
    return cmds


def test_fresh_confirm_reaches_consumer_with_valid_token(rig):
    adapter, clock, io_q, zone = rig
    _start_spill_prompt(adapter, clock, zone)
    clock["mono"] += 1.0
    adapter.handle_event(
        make_event("confirm_input", {"channel": "voice", "value": "yes", "conf": 0.9},
                   source="p_audio", ts=_wall(clock))
    )
    clock["mono"] += 0.6  # past the 500 ms conflict window
    adapter.tick()
    assert FSMState.CONFIRMED in adapter.fsm.history
    t1 = _drain_tier1_lamp_cmds(io_q)
    assert len(t1) == 1
    consumer = TokenAuthority(secret_key=SECRET)
    ok, why, _ = verify_output_command(t1[0], consumer, in_safe_idle=False, now=_wall(clock))
    assert ok, why
    # single use: replay is refused by the same consumer
    ok2, why2, _ = verify_output_command(t1[0], consumer, in_safe_idle=False, now=_wall(clock))
    assert not ok2 and why2 == "invalid_or_reused_token"


def test_confirm_input_older_than_prompt_is_ignored(rig):
    """A 'yes' captured before the prompt started must not confirm it (§8 stale-input guard)."""
    adapter, clock, io_q, zone = rig
    stale_wall_ts = _wall(clock) - 2.0  # spoken 2 s before the hazard prompt
    _start_spill_prompt(adapter, clock, zone)
    clock["mono"] += 0.2
    adapter.handle_event(
        make_event("confirm_input", {"channel": "voice", "value": "yes", "conf": 0.9},
                   source="p_audio", ts=stale_wall_ts)
    )
    clock["mono"] += 0.6
    adapter.tick()
    assert adapter.fsm.state == FSMState.PROMPTING
    assert FSMState.CONFIRMED not in adapter.fsm.history
    assert _drain_tier1_lamp_cmds(io_q) == []


def test_prompts_yaml_placeholders_are_filled_by_adapter_arguments():
    """Review R-08: prompts.yaml uses {t} and {n}; the adapter passes temp=/target=.
    Every prompt rendered the way the adapter renders it must contain no '{...}'."""
    from board.brain.prompts import PromptBuilder

    cfg = load_all_configs("demo", "config")
    pb = PromptBuilder(cfg.prompts, zones_cfg=cfg.zones)
    zone = next(iter(cfg.zones.zones))
    for pid in ("climate_ask", "temp_now", "ac_set_done", "spill_ask", "floor_ask", "greet_evening"):
        text = pb.render(pid, zone=zone, temp="31", target="24", name="Kamala")
        assert "{" not in text and "}" not in text, (pid, text)
    assert pb.render("climate_ask", temp="31", target=25) == "It's 31 degrees. Shall I set the AC to 25?"
    assert pb.render("ac_set_done", target="24") == "Setting the AC to 24."


def test_rule7_brain_adapter_liquid_vs_unknown_prompts(tmp_path):
    """Integration: BrainAdapter emits spill_ask for kind='liquid' and floor_ask for kind='unknown'."""
    cfg = load_all_configs("demo", "config")
    assert cfg.spill.classifier.enabled is False
    zone = next(z for z, v in cfg.zones.zones.items() if not v.exclusion)
    zone_spoken = cfg.zones.zones[zone].spoken_as

    for kind, expected_pid, expected_prefix in (
        ("liquid", "spill_ask", f"Water on the floor {zone_spoken}."),
        ("unknown", "floor_ask", f"Something is on the floor {zone_spoken}."),
    ):
        clock = {"mono": 1000.0}
        audio_q: "queue.Queue" = queue.Queue()
        adapter = BrainAdapter(
            policy_cfg=cfg.policy,
            zones_cfg=cfg.zones,
            prompts_cfg=cfg.prompts,
            audit_logger=AuditLogger(str(tmp_path / f"audit_{kind}.jsonl")),
            token_authority=TokenAuthority(secret_key=SECRET, default_ttl_s=cfg.policy.timings.TOKEN_TTL_S),
            clock_fn=lambda c=clock: c["mono"],
            wall_clock_fn=lambda c=clock: c["mono"] + WALL_OFFSET,
            audio_cmd_q=audio_q,
            io_cmd_q=queue.Queue(),
            gesture_cmd_q=queue.Queue(),
            boot_stable=True,
        )
        adapter.handle_event(
            make_event(
                "person_present",
                {"count": 1, "boxes": [[100, 100, 50, 150]], "zone": zone, "conf": [0.9]},
                source="p_vision",
                ts=clock["mono"] + WALL_OFFSET,
            )
        )
        plan = adapter.handle_event(
            make_event(
                "floor_hazard",
                {
                    "kind": kind,
                    "conf": 0.9 if kind == "liquid" else None,
                    "bbox": [10, 10, 50, 50],
                    "zone": zone,
                    "area_cm2": 500.0,
                    "cleared": False,
                    "persist_s": 3.0,
                    "hazard_id": f"hz_{kind}",
                },
                source="p_vision",
                ts=clock["mono"] + WALL_OFFSET,
            )
        )
        assert plan is not None and plan.tier == 1
        assert plan.prompt_id == expected_pid
        say_cmds = [c for c in list(audio_q.queue) if c["type"] == "say"]
        assert len(say_cmds) == 1
        assert say_cmds[0]["data"]["prompt_id"] == expected_pid
        assert say_cmds[0]["data"]["text"].startswith(expected_prefix)
        assert say_cmds[0]["data"]["text"].endswith("Please be careful. Shall I turn on the light?")
