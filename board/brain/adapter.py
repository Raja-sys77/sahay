"""board/brain/adapter.py - SAHAY Brain Adapter (p_brain)

Connects validated Section 10 IPC events to:
- ContextTracker
- Pure policy engine (`decide`)
- Tier 1 ConfirmFSM (CONFLICT_WINDOW_S conflict-to-no, max-1 pending Tier 1 queue)
- TokenAuthority (single-use HMAC tokens)
- Output command queues (`audio_cmd_q`, `io_cmd_q`, `gesture_cmd_q`)
- Append-only AuditLogger (no images/audio/embeddings; exclusion events omitted)

STRUCTURAL INVARIANT: board/brain NEVER imports board/vision, board/audio, or board/io.
"""

from __future__ import annotations
import logging
import queue
import re
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from common.config import PolicyConfig, PromptsConfig, ZonesConfig
from common.schemas import (
    ActionPlan,
    AuditRecord,
    LocatedEvent,
    make_command,
    validate_event,
)
from board.actuation.authz import AuthToken, TokenAuthority, serialize_token
from board.audit.log import AuditLogger, daily_log_path
from board.brain.context import ContextTracker
from board.brain.prompts import PromptBuilder
from board.interaction.confirm_fsm import ConfirmFSM, FSMState
from board.policy.engine import decide

logger = logging.getLogger("sahay.brain")

# Audit result for a device command the brain has sent but no device has acknowledged yet.
SENT_AWAITING_ACK = "sent; awaiting device ack"

_RULE_NUM_RE = re.compile(r"Rule\s+(\d+)")
ACK_TIMEOUT_S = 1.0


def _iso_now(now_epoch: Optional[float] = None) -> str:
    dt = (
        datetime.fromtimestamp(now_epoch, tz=timezone.utc)
        if now_epoch is not None
        else datetime.now(timezone.utc)
    )
    return dt.astimezone().isoformat(timespec="milliseconds")


def _extract_rule_num(reason: str) -> Optional[int]:
    m = _RULE_NUM_RE.search(reason or "")
    return int(m.group(1)) if m else None


class BrainAdapter:
    """Orchestrates event validation, policy routing, FSM, tokens, commands, and audit."""

    def __init__(
        self,
        policy_cfg: PolicyConfig,
        zones_cfg: Optional[ZonesConfig] = None,
        prompts_cfg: Optional[PromptsConfig | Dict[str, str]] = None,
        audit_logger: Optional[AuditLogger] = None,
        token_authority: Optional[TokenAuthority] = None,
        clock_fn: Optional[Callable[[], float]] = None,
        wall_clock_fn: Optional[Callable[[], float]] = None,
        audio_cmd_q: Optional[Any] = None,
        io_cmd_q: Optional[Any] = None,
        gesture_cmd_q: Optional[Any] = None,
        conflict_window_s: Optional[float] = None,
        boot_stable: bool = False,
        esp32_connected: bool = True,
    ):
        import time as _time

        self._clock = clock_fn or _time.monotonic
        self._wall_clock = wall_clock_fn or (clock_fn if clock_fn is not None else _time.time)
        self.policy_cfg = policy_cfg
        self.zones_cfg = zones_cfg
        self.prompts = PromptBuilder(prompts_cfg, zones_cfg=zones_cfg)
        self.audit = audit_logger or AuditLogger(daily_log_path("logs"))
        self.auth = token_authority or TokenAuthority(
            default_ttl_s=policy_cfg.timings.TOKEN_TTL_S
        )

        self.audio_cmd_q = audio_cmd_q
        self.io_cmd_q = io_cmd_q
        self.gesture_cmd_q = gesture_cmd_q

        self.context = ContextTracker(
            policy_cfg=policy_cfg,
            start_time_s=self._clock(),
            boot_stable=boot_stable,
            esp32_connected=esp32_connected,
        )

        self.fsm = ConfirmFSM(
            token_authority=self.auth,
            clock_fn=self._clock,
            on_prompt=self._on_fsm_prompt,
            on_led_state=self._on_fsm_led,
            conflict_window_s=(
                policy_cfg.timings.CONFLICT_WINDOW_S if conflict_window_s is None else conflict_window_s
            ),
            defer_timer_until_say_done=True,
            token_clock_fn=self._wall_clock,
        )

        self._cmd_id = 0
        self._event_seq = 0
        self._queued_t1_event: Optional[Dict[str, Any]] = None
        self._active_plan_meta: Optional[Dict[str, Any]] = None
        self._actuating_cmd_id: Optional[int] = None
        self._actuating_started_s: float = 0.0
        self._actuating_dispatched: bool = False
        self._last_prompt_id: Optional[str] = None
        self._time_of_day_override: Optional[str] = None

        self.sent_commands: List[Dict[str, Any]] = []
        self.bad_events_count: int = 0

    def _next_cmd_id(self) -> int:
        self._cmd_id += 1
        return self._cmd_id

    def _enqueue(self, target_q: Optional[Any], cmd: Dict[str, Any]) -> None:
        self.sent_commands.append(cmd)
        if target_q is None:
            return
        try:
            target_q.put_nowait(cmd)
        except queue.Full:
            logger.warning("Command queue full; dropping %s", cmd["type"])

    def _issue_serialized_token(self, plan_id: str, action: str, tier: int, now: float) -> Dict[str, Any]:
        tok: AuthToken = self.auth.issue_token(
            plan_id=plan_id,
            action=action,
            tier=tier,
            current_time=self._wall_clock(),
            ttl_s=self.policy_cfg.timings.TOKEN_TTL_S,
        )
        return serialize_token(tok)

    def _send_say(
        self,
        text: str,
        prompt_id: Optional[str],
        plan_id: str,
        tier: int,
        now: float,
    ) -> int:
        cid = self._next_cmd_id()
        tok = self._issue_serialized_token(plan_id, "say", tier, now)
        cmd = make_command(
            "say",
            {"text": text, "prompt_id": prompt_id},
            cmd_id=cid,
            token=tok,
            ts=self._wall_clock(),
        )
        self._enqueue(self.audio_cmd_q, cmd)
        return cid

    def _send_asr_mode(self, mode: str) -> None:
        cid = self._next_cmd_id()
        cmd = make_command("asr_mode", {"mode": mode}, cmd_id=cid, ts=self._wall_clock())
        self._enqueue(self.audio_cmd_q, cmd)

    def _send_ring(self, state: str) -> None:
        cid = self._next_cmd_id()
        cmd = make_command("ring", {"state": state}, cmd_id=cid, ts=self._wall_clock())
        self._enqueue(self.io_cmd_q, cmd)

    def _send_gesture_enable(self, on: bool, plan_id: str, tier: int, now: float) -> None:
        cid = self._next_cmd_id()
        tok = self._issue_serialized_token(plan_id, "gesture_enable", tier, now)
        cmd = make_command(
            "gesture_enable",
            {"on": bool(on)},
            cmd_id=cid,
            token=tok,
            ts=self._wall_clock(),
        )
        self._enqueue(self.gesture_cmd_q, cmd)

    def _device_spoken(self, text: str, prompt_id: Optional[str]) -> Tuple[str, Optional[str]]:
        """What to say after sending a device command. Without the ESP32 hub nothing will happen,
        so SAHAY must not say "Turning on the light"."""
        if self.context.esp32_connected:
            return text, prompt_id
        return self.prompts.render("failed"), "failed"

    def _say_device_done(self, prompt_id: str, plan_id: str, now: float, **fields: Any) -> None:
        """"Turning on ..." after a confirmed Tier 1 action. Without the ESP32 hub nothing will
        happen: nothing is said here, and the "not connected" reply to the command says so."""
        if not self.context.esp32_connected:
            return
        self._send_say(self.prompts.render(prompt_id, **fields), prompt_id=prompt_id, plan_id=plan_id,
                       tier=1, now=now)

    def _send_lamp(
        self,
        on: bool,
        plan_id: str,
        tier: int,
        now: float,
        existing_token: Optional[AuthToken] = None,
    ) -> int:
        cid = self._next_cmd_id()
        if existing_token is not None:
            if existing_token.action in {"lamp", "lamp_on", "lamp_off"}:
                tok_dict = serialize_token(existing_token)
            else:
                tok_dict = self._issue_serialized_token(plan_id, "lamp", tier, now)
        else:
            tok_dict = self._issue_serialized_token(plan_id, "lamp", tier, now)
        cmd = make_command(
            "lamp",
            {"on": bool(on)},
            cmd_id=cid,
            token=tok_dict,
            ts=self._wall_clock(),
        )
        self._enqueue(self.io_cmd_q, cmd)
        return cid

    def _send_ir(
        self,
        code: str,
        plan_id: str,
        tier: int,
        now: float,
        existing_token: Optional[AuthToken] = None,
    ) -> int:
        cid = self._next_cmd_id()
        if existing_token is not None and existing_token.action == "ir_send":
            tok_dict = serialize_token(existing_token)
        else:
            tok_dict = self._issue_serialized_token(plan_id, "ir_send", tier, now)
        cmd = make_command(
            "ir_send",
            {"code": code},
            cmd_id=cid,
            token=tok_dict,
            ts=self._wall_clock(),
        )
        self._enqueue(self.io_cmd_q, cmd)
        return cid

    def _on_fsm_prompt(self, prompt_text: str) -> None:
        now = self._clock()
        plan = self.fsm.current_plan
        pid = plan.plan_id if plan else "pln_prompt"
        prompt_id = plan.prompt_id if plan else self._last_prompt_id
        if self.fsm.reprompt_count > 0:
            self._send_say(prompt_text, prompt_id="reprompt", plan_id=pid, tier=1, now=now)
        else:
            self._send_say(prompt_text, prompt_id=prompt_id, plan_id=pid, tier=1, now=now)

    def _on_fsm_led(self, color: str) -> None:
        mapping = {
            "amber": "asking",
            "green": "confirmed",
            "off": "idle",
            "red": "safe_idle",
        }
        ring_state = mapping.get(color, "idle")
        self._send_ring(ring_state)

    def enter_safe_idle(self, cause: str, now: Optional[float] = None) -> None:
        """Enter SAFE-IDLE (§9.4): revoke tokens, cancel pending plan, lamp off, ring safe_idle, stop gesture."""
        t = self._clock() if now is None else float(now)
        was_safe_idle = self.context.safe_idle
        prev_cause = self.context.safe_idle_cause
        self.context.enter_safe_idle(cause, now=t)
        self.context.pending_plan_active = False
        self._queued_t1_event = None

        if self.fsm.state != FSMState.IDLE:
            self.fsm.cancel(reason=cause)
            self._write_terminal_audit(outcome="cancelled", executed=False, result=cause, now=t)
            self.fsm.reset_to_idle()

        self._actuating_cmd_id = None
        self._actuating_dispatched = False

        # Send safety-off commands before revoking all remaining tokens
        self._send_lamp(False, plan_id="pln_safe_idle", tier=2, now=t)
        self._send_gesture_enable(False, plan_id="pln_safe_idle", tier=2, now=t)
        self._send_asr_mode("wake")
        self._send_ring("safe_idle")
        self.context.lamp_state = False
        self.auth.revoke_all()

        if not was_safe_idle or prev_cause != self.context.safe_idle_cause:
            self.audit.log_record(
                AuditRecord(
                    ts=_iso_now(self._wall_clock()),
                    event_id="evt_safe_idle",
                    plan_id="pln_safe_idle",
                    tier=2,
                    action="enter_safe_idle",
                    confirmed_by="none",
                    executed=True,
                    result=self.context.safe_idle_cause or cause,
                    policy_version=self.policy_cfg.version,
                    rule=1 if "override" in cause else None,
                    zone=None,
                    outcome="blocked",
                    profile=self.policy_cfg.profile,
                )
            )

    def try_clear_safe_idle(
        self,
        now: Optional[float] = None,
        all_procs_alive: bool = True,
    ) -> bool:
        """Exit SAFE-IDLE iff all causes cleared, all procs alive, and T_BOOT_STABLE passed."""
        if not self.context.safe_idle:
            return False
        t = self._clock() if now is None else float(now)
        cleared_cause = self.context.safe_idle_cause or "unknown"
        if not self.context.try_clear_safe_idle(t, all_procs_alive=all_procs_alive):
            return False
        self._send_ring("idle")
        self.audit.log_record(
            AuditRecord(
                ts=_iso_now(self._wall_clock()),
                event_id="evt_safe_idle_cleared",
                plan_id="pln_safe_idle_cleared",
                tier=2,
                action="safe_idle_cleared",
                confirmed_by="none",
                executed=True,
                result=cleared_cause,
                policy_version=self.policy_cfg.version,
                rule=None,
                zone=None,
                outcome="cleared",
                profile=self.policy_cfg.profile,
            )
        )
        return True

    def _build_located_event(
        self, msg: Dict[str, Any], now: float
    ) -> Tuple[LocatedEvent, Dict[str, Any]]:
        """Translate a validated Section 10 event envelope into LocatedEvent + slots."""
        self._event_seq += 1
        etype = msg["type"]
        data = msg["data"]
        eid = f"evt_{self._event_seq}_{etype}"
        ts_iso = _iso_now(float(msg["ts"]))
        subtype = ""
        conf = 1.0
        bbox = (0, 0, 0, 0)
        zone = "room"
        area = 0.0
        slots: Dict[str, Any] = {}

        if etype == "override":
            subtype = "pressed" if data.get("pressed") else "released"
            slots = {"pressed": bool(data.get("pressed"))}
        elif etype == "voice_command":
            subtype = str(data["intent"])
            conf = float(data["conf"])
            slots = dict(data.get("slots", {}))
        elif etype == "floor_hazard":
            subtype = str(data["kind"])
            conf = float(data["conf"]) if data["conf"] is not None else 1.0
            b = data["bbox"]
            bbox = (int(b[0]), int(b[1]), int(b[2]), int(b[3]))
            zone = str(data["zone"] or "room")
            area = float(data["area_cm2"])
        elif etype == "lidar_obstacle":
            subtype = "obstacle"
            zone = str(data["zone"] or "walkway")
            area = float(data["size_mm"]) / 10.0
        elif etype == "temp_reading":
            subtype = "temperature"
            slots = {"has_reading": True}
        elif etype == "person_present":
            boxes = data.get("boxes") or []
            if boxes:
                b = boxes[0]
                bbox = (int(b[0]), int(b[1]), int(b[2]), int(b[3]))
            confs = data.get("conf") or [1.0]
            conf = float(confs[0]) if confs else 1.0
            zone = str(data.get("zone") or "room")
        elif etype == "person_absent":
            subtype = "absent"
        elif etype == "lidar_presence":
            subtype = "present" if data.get("present") else "absent"
        elif etype == "face_result":
            subtype = str(data["label"])
            conf = max(0.0, min(1.0, float(data["score"])))
            zone = str(data.get("zone") or "near_door")
            slots = {
                "person_id": data.get("person_id") or "",
                "name": data.get("name") or "",
                "score": float(data["score"]),
            }

        loc = LocatedEvent(
            event_id=eid,
            ts=ts_iso,
            type=etype,
            subtype=subtype,
            confidence=max(0.0, min(1.0, conf)),
            bbox=bbox,
            zone=zone,
            zone_confidence=1.0,
            area_est_cm2=max(0.0, area),
        )
        return loc, slots

    def _handle_confirm_input(self, msg: Dict[str, Any], now: Optional[float] = None) -> None:
        data = msg["data"]
        channel = data["channel"]
        value = data["value"]
        # Event envelopes carry wall-clock ts (time.time()), but the FSM runs on the
        # injected monotonic clock. Map the input's wall ts into the FSM clock domain
        # so the "input older than the prompt" guard in ConfirmFSM actually compares
        # like with like (review finding R-02).
        t_fsm = self._clock() if now is None else float(now)
        age_s = max(0.0, float(self._wall_clock()) - float(msg["ts"]))
        input_ts = t_fsm - age_s
        if channel == "voice":
            self.fsm.on_voice_input(value, input_ts=input_ts)
        elif channel == "gesture":
            self.fsm.on_gesture_input(value, input_ts=input_ts)

    def _start_tier1_plan(self, plan: ActionPlan, located: LocatedEvent, detect_ts: float, now: float) -> None:
        # Render localized prompt text with zone spoken_as
        prompt_text = self.prompts.render(
            plan.prompt_id,
            fallback=plan.prompt_text,
            zone=located.zone,
            temp=f"{self.context.current_temp_c:.1f}".rstrip("0").rstrip("."),
            target=self.policy_cfg.thresholds.AC_TARGET,
        )
        enriched = ActionPlan(
            plan_id=plan.plan_id,
            event_id=plan.event_id,
            tier=plan.tier,
            action=plan.action,
            prompt_text=prompt_text,
            requires_confirmation=plan.requires_confirmation,
            confirm_channels=list(plan.confirm_channels),
            timeout_s=plan.timeout_s,
            max_reprompts=plan.max_reprompts,
            reason=plan.reason,
            action_args=dict(plan.action_args),
            prompt_id=plan.prompt_id,
            policy_version=plan.policy_version,
            self_confirmed=plan.self_confirmed,
        )
        self._active_plan_meta = {
            "rule": _extract_rule_num(plan.reason),
            "zone": located.zone,
            "suppress_key": "climate" if plan.action == "ir_send" else located.zone,
            "detect_ts": detect_ts,
            "prompt_ts": now,
        }
        self._last_prompt_id = plan.prompt_id
        self.context.pending_plan_active = True
        self.context.record_prompt_issued(now)
        self._send_gesture_enable(True, plan_id=plan.plan_id, tier=1, now=now)
        self._send_asr_mode("confirm")
        self.fsm.start_plan(enriched)

    def _execute_plan_direct(
        self,
        plan: ActionPlan,
        located: LocatedEvent,
        now: float,
        slots: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Execute Tier 1 self-confirmed, Tier 2, or Tier 3 plan immediately."""
        rule_num = _extract_rule_num(plan.reason)
        action = plan.action
        spoken_text = ""
        if plan.prompt_text or plan.prompt_id:
            spoken_text = self.prompts.render(
                plan.prompt_id,
                fallback=plan.prompt_text,
                zone=located.zone,
                temp=f"{self.context.current_temp_c:.1f}".rstrip("0").rstrip("."),
                target=plan.action_args.get("code", "").replace("ac_", "") or self.policy_cfg.thresholds.AC_TARGET,
                name=str((slots or {}).get("name", "")),
            )

        if action == "cancel_pending":
            if self.fsm.state != FSMState.IDLE:
                self.fsm.cancel(reason="voice_stop")
                self._write_terminal_audit(outcome="cancelled", executed=False, result="voice_stop", now=now)
                self.fsm.reset_to_idle()
            self._queued_t1_event = None
            self.context.pending_plan_active = False
            self._send_gesture_enable(False, plan_id=plan.plan_id, tier=3, now=now)
            self._send_asr_mode("wake")
            self._send_ring("cancelled")
            self._send_say(spoken_text or "Okay.", prompt_id=plan.prompt_id or "ok", plan_id=plan.plan_id, tier=3, now=now)
            self._send_ring("idle")
            self.audit.log_record(
                AuditRecord(
                    ts=_iso_now(self._wall_clock()),
                    event_id=plan.event_id,
                    plan_id=plan.plan_id,
                    tier=plan.tier,
                    action=action,
                    confirmed_by="voice",
                    executed=True,
                    result="ok",
                    policy_version=plan.policy_version,
                    rule=rule_num,
                    zone=located.zone,
                    outcome="cancelled",
                    profile=self.policy_cfg.profile,
                )
            )
            return

        if action in {"lamp_on", "lamp_off"}:
            on = action == "lamp_on"
            self._send_lamp(on, plan_id=plan.plan_id, tier=plan.tier, now=now)
            self.context.lamp_state = on
            if rule_num == 4 and not on:
                self.context.set_manual_hold(now)
            if spoken_text:
                spoken_text, say_id = self._device_spoken(spoken_text, plan.prompt_id)
                self._send_say(spoken_text, prompt_id=say_id, plan_id=plan.plan_id, tier=plan.tier, now=now)
            self.audit.log_record(
                AuditRecord(
                    ts=_iso_now(self._wall_clock()),
                    event_id=plan.event_id,
                    plan_id=plan.plan_id,
                    tier=plan.tier,
                    action=action,
                    confirmed_by="voice" if rule_num == 4 else "none",
                    # The device's own io_ack is audited separately (io_executed / io_not_executed).
                    executed=False,
                    result=SENT_AWAITING_ACK,
                    policy_version=plan.policy_version,
                    rule=rule_num,
                    zone=located.zone,
                    outcome="confirmed" if rule_num == 4 else "silent_tier2",
                    profile=self.policy_cfg.profile,
                )
            )
            return

        if action == "ir_send":
            code = str(plan.action_args.get("code", f"ac_{self.policy_cfg.thresholds.AC_TARGET}"))
            self._send_ir(code, plan_id=plan.plan_id, tier=plan.tier, now=now)
            self._send_ring("confirmed")
            if spoken_text:
                spoken_text, say_id = self._device_spoken(spoken_text, plan.prompt_id)
                self._send_say(spoken_text, prompt_id=say_id, plan_id=plan.plan_id, tier=plan.tier, now=now)
            self._send_ring("idle")
            self.audit.log_record(
                AuditRecord(
                    ts=_iso_now(self._wall_clock()),
                    event_id=plan.event_id,
                    plan_id=plan.plan_id,
                    tier=plan.tier,
                    action=action,
                    confirmed_by="voice" if plan.self_confirmed else "none",
                    executed=False,
                    result=SENT_AWAITING_ACK,
                    policy_version=plan.policy_version,
                    rule=rule_num,
                    zone=located.zone,
                    outcome="confirmed" if plan.self_confirmed else "announced_tier3",
                    profile=self.policy_cfg.profile,
                )
            )
            return

        if action == "announce":
            if rule_num == 10:
                self.context.record_suppression(located.zone, now)
            self._send_say(spoken_text, prompt_id=plan.prompt_id, plan_id=plan.plan_id, tier=plan.tier, now=now)
            self.audit.log_record(
                AuditRecord(
                    ts=_iso_now(self._wall_clock()),
                    event_id=plan.event_id,
                    plan_id=plan.plan_id,
                    tier=plan.tier,
                    action=action,
                    confirmed_by="none",
                    executed=True,
                    result="ok",
                    policy_version=plan.policy_version,
                    rule=rule_num,
                    zone=located.zone,
                    outcome="announced_tier3",
                    profile=self.policy_cfg.profile,
                )
            )

    def _write_terminal_audit(
        self,
        outcome: str,
        executed: bool,
        result: str,
        now: float,
    ) -> None:
        plan = self.fsm.current_plan
        if not plan:
            return
        meta = self._active_plan_meta or {}
        fsm_res = self.fsm.result
        confirmed_by = fsm_res.channel if fsm_res else "none"
        lat: Dict[str, float] = {}
        if "detect_ts" in meta and "prompt_ts" in meta:
            lat["detect_to_prompt"] = max(0.0, (meta["prompt_ts"] - meta["detect_ts"]) * 1000.0)
        if fsm_res is not None:
            lat["answer"] = fsm_res.latency_ms
        if self._actuating_started_s > 0.0 and outcome == "confirmed":
            lat["actuate"] = max(0.0, (now - self._actuating_started_s) * 1000.0)

        self.audit.log_record(
            AuditRecord(
                ts=_iso_now(self._wall_clock()),
                event_id=plan.event_id,
                plan_id=plan.plan_id,
                tier=plan.tier,
                action=plan.action,
                confirmed_by=confirmed_by,
                executed=executed,
                result=result,
                policy_version=plan.policy_version,
                rule=meta.get("rule"),
                zone=meta.get("zone"),
                outcome=outcome,
                reprompts=self.fsm.reprompt_count,
                latency_ms=lat or None,
                profile=self.policy_cfg.profile,
            )
        )

    def _finish_fsm_if_terminal(self, now: float) -> None:
        state = self.fsm.state
        if state == FSMState.IDLE:
            return

        if state == FSMState.ACTUATING and not self._actuating_dispatched:
            plan = self.fsm.current_plan
            assert plan is not None
            self._actuating_dispatched = True
            self._actuating_started_s = now
            self._send_gesture_enable(False, plan_id=plan.plan_id, tier=1, now=now)
            self._send_asr_mode("wake")
            if plan.action == "lamp_on":
                self._actuating_cmd_id = self._send_lamp(
                    True, plan_id=plan.plan_id, tier=1, now=now, existing_token=self.fsm.issued_token
                )
                self.context.lamp_state = True
                self._say_device_done("lamp_on_done", plan.plan_id, now)
            elif plan.action == "ir_send":
                code = str(plan.action_args.get("code", f"ac_{self.policy_cfg.thresholds.AC_TARGET}"))
                self._actuating_cmd_id = self._send_ir(
                    code, plan_id=plan.plan_id, tier=1, now=now, existing_token=self.fsm.issued_token
                )
                target = code.replace("ac_", "")
                self._say_device_done("ac_set_done", plan.plan_id, now, target=target)
            return

        if state == FSMState.ACTUATING and self._actuating_dispatched:
            if (now - self._actuating_started_s) >= ACK_TIMEOUT_S:
                plan = self.fsm.current_plan
                if plan:
                    self._send_say(
                        self.prompts.render("action_failed"),
                        prompt_id="action_failed",
                        plan_id=plan.plan_id,
                        tier=1,
                        now=now,
                    )
                self._send_ring("idle")
                self._write_terminal_audit(outcome="confirmed", executed=False, result="ack_timeout", now=now)
                self._reset_after_fsm(now)
            return

        if state == FSMState.DECLINED:
            plan = self.fsm.current_plan
            meta = self._active_plan_meta or {}
            if "suppress_key" in meta:
                self.context.record_suppression(meta["suppress_key"], now)
            if plan:
                self._send_gesture_enable(False, plan_id=plan.plan_id, tier=1, now=now)
                self._send_say(
                    self.prompts.render("ok"),
                    prompt_id="ok",
                    plan_id=plan.plan_id,
                    tier=1,
                    now=now,
                )
            self._send_asr_mode("wake")
            self._send_ring("idle")
            res_str = "conflict" if self.fsm.conflict_detected else "declined"
            self._write_terminal_audit(outcome="declined", executed=False, result=res_str, now=now)
            self._reset_after_fsm(now)
            return

        if state == FSMState.ABANDONED:
            plan = self.fsm.current_plan
            meta = self._active_plan_meta or {}
            if "suppress_key" in meta:
                self.context.record_suppression(meta["suppress_key"], now)
            if plan:
                self._send_gesture_enable(False, plan_id=plan.plan_id, tier=1, now=now)
            self._send_asr_mode("wake")
            self._send_ring("idle")
            self._write_terminal_audit(outcome="abandoned", executed=False, result="abandoned", now=now)
            self._reset_after_fsm(now)
            return

        if state == FSMState.CANCELLED:
            plan = self.fsm.current_plan
            if plan:
                self._send_gesture_enable(False, plan_id=plan.plan_id, tier=1, now=now)
            self._send_asr_mode("wake")
            self._send_ring("idle")
            self._write_terminal_audit(
                outcome="cancelled",
                executed=False,
                result=self.fsm.cancel_reason or "cancelled",
                now=now,
            )
            self._reset_after_fsm(now)

    def _reset_after_fsm(self, now: float) -> None:
        self.fsm.reset_to_idle()
        self.context.pending_plan_active = False
        self._active_plan_meta = None
        self._actuating_cmd_id = None
        self._actuating_dispatched = False
        self._actuating_started_s = 0.0
        if self._queued_t1_event is not None and not self.context.safe_idle:
            queued = self._queued_t1_event
            self._queued_t1_event = None
            self.handle_event(queued, now=now)

    def handle_event(self, msg: Dict[str, Any], now: Optional[float] = None) -> Optional[ActionPlan]:
        """Validate and process one Section 10 event envelope."""
        t = self._clock() if now is None else float(now)
        ok, reason = validate_event(msg)
        if not ok:
            self.bad_events_count += 1
            logger.warning("Dropping invalid event (%s)", reason)
            self.audit.log_dict({
                "ts": _iso_now(self._wall_clock()),
                "event": "bad_event",
                "reason": reason,
                "profile": self.policy_cfg.profile,
            })
            return None

        etype = msg["type"]
        data = msg["data"]

        if etype == "heartbeat":
            if data.get("proc") == "p_vision":
                self.context.note_vision_heartbeat(float(data.get("loop_hz", 0.0)), now=t)
            return None
        if etype == "self_test":
            return None

        if etype == "fault":
            what = str(data.get("what", ""))
            if what in {"no_frames", "esp32_disconnect", "fatal", "init_failed"}:
                self.enter_safe_idle(f"fault:{data.get('proc')}:{what}", now=t)
            return None

        if etype == "say_done":
            self.fsm.on_say_done(ts=t)
            return None

        if etype == "io_ack":
            self.context.update_from_event(msg, now=t)
            if bool(data.get("ok", False)):
                self.audit.log_dict({
                    "ts": self._wall_clock(),
                    "event": "io_executed",
                    "cmd": data.get("cmd"),
                    "cmd_id": data.get("cmd_id"),
                })
            else:
                # Never record a failed or undeliverable command as done (e.g. --no-esp32).
                self.audit.log_dict({
                    "ts": self._wall_clock(),
                    "event": "io_not_executed",
                    "cmd": data.get("cmd"),
                    "cmd_id": data.get("cmd_id"),
                    "result": str(data.get("err") or "ack_failed"),
                })
                if data.get("cmd") == "lamp":
                    self.context.lamp_state = False
            if self.fsm.state == FSMState.ACTUATING and data.get("cmd_id") == self._actuating_cmd_id:
                ack_ok = bool(data.get("ok", False))
                if not ack_ok and self.fsm.current_plan:
                    self._send_say(
                        self.prompts.render("action_failed"),
                        prompt_id="action_failed",
                        plan_id=self.fsm.current_plan.plan_id,
                        tier=1,
                        now=t,
                    )
                self._send_ring("idle")
                self._write_terminal_audit(
                    outcome="confirmed",
                    executed=ack_ok,
                    result="ok" if ack_ok else str(data.get("err", "ack_failed")),
                    now=t,
                )
                self._reset_after_fsm(t)
            return None

        if etype == "confirm_input":
            self._handle_confirm_input(msg, now=t)
            self._finish_fsm_if_terminal(t)
            return None

        # Clear flags for cleared hazards/obstacles without generating prompts
        if etype == "floor_hazard" and data.get("cleared", False):
            self.context.update_from_event(msg, now=t)
            return None
        if etype == "lidar_obstacle" and data.get("cleared", False):
            return None

        transition = self.context.update_from_event(msg, now=t)

        # Override pressed -> immediate SAFE-IDLE
        if etype == "override":
            if data.get("pressed", False):
                self.enter_safe_idle("override_pressed", now=t)
                return ActionPlan(
                    plan_id="pln_override_safe_idle",
                    event_id="evt_override",
                    tier=2,
                    action="enter_safe_idle",
                    prompt_text=None,
                    requires_confirmation=False,
                    confirm_channels=[],
                    timeout_s=0.0,
                    max_reprompts=0,
                    reason="Rule 1: physical override pressed",
                    policy_version=self.policy_cfg.version,
                )
            return None

        located, slots = self._build_located_event(msg, now=t)

        # Rule 2: Exclusion check BEFORE any logging or further processing
        if self.zones_cfg and located.zone in self.zones_cfg.zones:
            if self.zones_cfg.zones[located.zone].exclusion:
                return None

        is_enrolled = True
        face_sim = 1.0
        if etype == "face_result":
            is_enrolled = data.get("label") in {"resident", "helper"}
            face_sim = float(data.get("score", 0.0))

        ctx_state = self.context.snapshot(
            now=t,
            zone=located.zone,
            zones_cfg=self.zones_cfg,
            command_slots=slots,
            time_of_day=self._time_of_day_override,
            occupancy_transition=transition,
            is_face_enrolled=is_enrolled,
            face_similarity=face_sim,
        )

        plan = decide(located, ctx_state, self.policy_cfg, self.zones_cfg)
        if plan is None:
            # Rule 9: store unoccupied floor_hazard for re-evaluation on entry
            if etype == "floor_hazard" and ctx_state.occupancy == "absent":
                hz_id = str(data.get("hazard_id", located.event_id))
                self.context.unoccupied_hazards[hz_id] = dict(msg)
            return None

        if plan.action == "enter_safe_idle":
            self.enter_safe_idle("override_pressed", now=t)
            return plan

        if plan.tier == 1 and plan.requires_confirmation:
            if self.fsm.state != FSMState.IDLE:
                if self._queued_t1_event is None:
                    self._queued_t1_event = dict(msg)
                return plan
            self._start_tier1_plan(plan, located, detect_ts=t, now=t)
            return plan

        self._execute_plan_direct(plan, located, now=t, slots=slots)

        # If Rule 15 resident greeting fired, record greet cooldown
        if _extract_rule_num(plan.reason) == 15:
            pid = str(slots.get("person_id") or "resident")
            self.context.record_greeting(pid, t)

        # Re-evaluate stored unoccupied hazards when someone enters the room (Rule 9)
        if transition == "absent->present" and self.context.unoccupied_hazards:
            pending_hz = list(self.context.unoccupied_hazards.values())
            self.context.unoccupied_hazards.clear()
            for hz_msg in pending_hz:
                self.handle_event(hz_msg, now=t)

        return plan

    def tick(self, now: Optional[float] = None, all_procs_alive: bool = True) -> None:
        """Advance FSM conflict window, reprompt/abandon timers, ack timeouts, and SAFE-IDLE recovery."""
        t = self._clock() if now is None else float(now)
        self.fsm.tick()
        self._finish_fsm_if_terminal(t)
        if self.context.safe_idle:
            self.try_clear_safe_idle(now=t, all_procs_alive=all_procs_alive)
        else:
            self.context.update_boot_stability(t, all_procs_alive=all_procs_alive)
