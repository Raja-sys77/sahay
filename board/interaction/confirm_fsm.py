"""board/interaction/confirm_fsm.py - Tier 1 confirm-loop state machine

Implements the Tier 1 confirmation FSM per Stage 3 Spec §8:
IDLE -> PROMPTING -> (CONFIRMED | DECLINED | ABANDONED | CANCELLED) -> ACTUATING -> IDLE.

Clock is INJECTED for determinism.
Voice and gesture confirmations are interchangeable inputs.
Supports a conflict-to-no window (CONFLICT_WINDOW_S in policy.yaml, spec §8.3: 0.5 s), say_done timer start, and single-use tokens.
"""

from __future__ import annotations
from enum import Enum, auto
from typing import Callable, List, Optional
from common.schemas import ActionPlan, ConfirmResult
from board.actuation.authz import TokenAuthority, AuthToken

VOICE_YES = {"yes", "yeah", "okay", "haan", "confirm", "proceed", "clean"}
VOICE_NO = {"no", "nahi", "stop", "cancel", "decline"}
GESTURE_YES = {"thumbs_up", "nod", "yes"}
GESTURE_NO = {"open_palm", "shake_head", "no"}


class FSMState(Enum):
    IDLE = auto()
    PROMPTING = auto()
    CONFIRMED = auto()
    DECLINED = auto()
    ABANDONED = auto()
    ACTUATING = auto()
    CANCELLED = auto()


class ConfirmFSM:
    def __init__(
        self,
        token_authority: TokenAuthority,
        clock_fn: Callable[[], float],
        on_prompt: Optional[Callable[[str], None]] = None,
        on_led_state: Optional[Callable[[str], None]] = None,
        conflict_window_s: float = 0.0,
        defer_timer_until_say_done: bool = False,
        token_clock_fn: Optional[Callable[[], float]] = None,
    ):
        self._auth = token_authority
        self._now = clock_fn
        self._token_now = token_clock_fn or clock_fn
        self._on_prompt = on_prompt
        self._on_led_state = on_led_state
        self._conflict_window_s = max(0.0, float(conflict_window_s))
        self._defer_timer_until_say_done = bool(defer_timer_until_say_done)

        self.state: FSMState = FSMState.IDLE
        self.current_plan: Optional[ActionPlan] = None
        self.plan_start_time: float = 0.0
        self.prompt_start_time: float = 0.0
        self.prompt_timer_active: bool = False
        self.reprompt_count: int = 0
        self.issued_token: Optional[AuthToken] = None
        self.result: Optional[ConfirmResult] = None
        self.history: List[FSMState] = [FSMState.IDLE]
        self.conflict_detected: bool = False
        self.ignored_late_inputs: int = 0
        self.cancel_reason: Optional[str] = None

        self._pending_confirm_channel: Optional[str] = None
        self._pending_confirm_time: float = 0.0

    def _set_state(self, new_state: FSMState) -> None:
        self.state = new_state
        self.history.append(new_state)

    def start_plan(self, plan: ActionPlan) -> None:
        """Transition IDLE -> PROMPTING with given plan."""
        if self.state != FSMState.IDLE:
            raise RuntimeError(f"Cannot start plan when FSM is in state {self.state}")
        if plan.tier != 1 or not plan.requires_confirmation:
            raise ValueError("ConfirmFSM only handles Tier 1 plans requiring confirmation")

        now = self._now()
        self.current_plan = plan
        self.reprompt_count = 0
        self.issued_token = None
        self.result = None
        self.conflict_detected = False
        self.ignored_late_inputs = 0
        self.cancel_reason = None
        self._pending_confirm_channel = None
        self._pending_confirm_time = 0.0
        self.plan_start_time = now
        self.prompt_start_time = now
        self.prompt_timer_active = not self._defer_timer_until_say_done
        self._set_state(FSMState.PROMPTING)

        if self._on_led_state:
            self._on_led_state("amber")
        if self._on_prompt and plan.prompt_text:
            self._on_prompt(plan.prompt_text)

    def on_say_done(self, ts: Optional[float] = None) -> None:
        """Start or restart the T_CONFIRM timer when TTS finishes speaking (§8.2)."""
        if self.state != FSMState.PROMPTING:
            return
        self.prompt_start_time = self._now() if ts is None else float(ts)
        self.prompt_timer_active = True

    def tick(self) -> None:
        """Advance pending conflict window and timeout timers according to injected clock."""
        if self.state != FSMState.PROMPTING or not self.current_plan:
            return

        now = self._now()

        if self._pending_confirm_channel is not None:
            if (now - self._pending_confirm_time) >= self._conflict_window_s:
                channel = self._pending_confirm_channel
                self._pending_confirm_channel = None
                self._finalize_confirm(channel, confirm_time=now)
            return

        if not self.prompt_timer_active:
            return

        elapsed = now - self.prompt_start_time
        if elapsed >= self.current_plan.timeout_s:
            if self.reprompt_count < self.current_plan.max_reprompts:
                self.reprompt_count += 1
                self.prompt_start_time = now
                if self._defer_timer_until_say_done:
                    self.prompt_timer_active = False
                if self._on_prompt and self.current_plan.prompt_text:
                    self._on_prompt(f"I'll ask once more. {self.current_plan.prompt_text}")
            else:
                self._set_state(FSMState.ABANDONED)
                if self._on_led_state:
                    self._on_led_state("off")
                self.result = ConfirmResult(
                    plan_id=self.current_plan.plan_id,
                    outcome="abandoned",
                    channel="none",
                    latency_ms=max(0.0, (now - self.plan_start_time) * 1000.0),
                )

    def on_voice_input(self, text: str, input_ts: Optional[float] = None) -> None:
        """Process voice input utterance."""
        if input_ts is not None and input_ts < self.plan_start_time:
            return
        t = text.strip().lower()
        if t in VOICE_YES:
            self._confirm("voice")
        elif t in VOICE_NO:
            self._decline("voice")

    def on_gesture_input(self, gesture: str, input_ts: Optional[float] = None) -> None:
        """Process gesture input."""
        if input_ts is not None and input_ts < self.plan_start_time:
            return
        g = gesture.strip().lower()
        if g in GESTURE_YES:
            self._confirm("gesture")
        elif g in GESTURE_NO:
            self._decline("gesture")

    def _confirm(self, channel: str) -> None:
        """Handle confirmation input with the CONFLICT_WINDOW_S conflict window (§8.3)."""
        if self.state != FSMState.PROMPTING or not self.current_plan:
            if self.state in {FSMState.CONFIRMED, FSMState.ACTUATING}:
                self.ignored_late_inputs += 1
            return

        now = self._now()
        if self._conflict_window_s > 0.0:
            if self._pending_confirm_channel is None:
                self._pending_confirm_channel = channel
                self._pending_confirm_time = now
            else:
                self.ignored_late_inputs += 1
            return

        self._finalize_confirm(channel, confirm_time=now)

    def _finalize_confirm(self, channel: str, confirm_time: Optional[float] = None) -> None:
        if self.state != FSMState.PROMPTING or not self.current_plan:
            return

        now = self._now() if confirm_time is None else confirm_time
        self._set_state(FSMState.CONFIRMED)
        if self._on_led_state:
            self._on_led_state("green")

        latency_ms = max(0.0, (now - self.plan_start_time) * 1000.0)
        self.result = ConfirmResult(
            plan_id=self.current_plan.plan_id,
            outcome="confirmed",
            channel=channel,
            latency_ms=latency_ms,
        )

        if self.issued_token is None:
            self.issued_token = self._auth.issue_token(
                plan_id=self.current_plan.plan_id,
                action=self.current_plan.action,
                tier=self.current_plan.tier,
                current_time=self._token_now(),
            )

        self._set_state(FSMState.ACTUATING)

    def _decline(self, channel: str) -> None:
        if self.state != FSMState.PROMPTING or not self.current_plan:
            return

        now = self._now()
        if self._pending_confirm_channel is not None:
            if (now - self._pending_confirm_time) <= self._conflict_window_s:
                self.conflict_detected = True
            self._pending_confirm_channel = None

        self._set_state(FSMState.DECLINED)
        if self._on_led_state:
            self._on_led_state("off")

        latency_ms = max(0.0, (now - self.plan_start_time) * 1000.0)
        self.result = ConfirmResult(
            plan_id=self.current_plan.plan_id,
            outcome="declined",
            channel=channel,
            latency_ms=latency_ms,
        )

    def cancel(self, reason: str = "cancelled") -> None:
        """Cancel an active prompt or actuation (voice stop, override, or watchdog fault)."""
        if self.state == FSMState.IDLE:
            return
        now = self._now()
        self._pending_confirm_channel = None
        self.cancel_reason = reason
        plan_id = self.current_plan.plan_id if self.current_plan else "unknown"
        self._set_state(FSMState.CANCELLED)
        if self._on_led_state:
            self._on_led_state("off")
        self.result = ConfirmResult(
            plan_id=plan_id,
            outcome="cancelled",
            channel="none",
            latency_ms=max(0.0, (now - self.plan_start_time) * 1000.0),
        )

    def reset_to_idle(self) -> None:
        """Return to IDLE after actuation/logging complete."""
        self._set_state(FSMState.IDLE)
        self.current_plan = None
        self.issued_token = None
        self._pending_confirm_channel = None
        self.prompt_timer_active = False
