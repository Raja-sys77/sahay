"""board/interaction/confirm_fsm.py - Tier 1 confirm-loop state machine

Implements the Tier 1 confirmation FSM per Master Brief Chapter 6.4:
IDLE -> PROMPTING -> (CONFIRMED | DECLINED | ABANDONED) -> ACTUATING -> LOGGED -> IDLE.

Clock is INJECTED for determinism.
Voice and gesture confirmations are interchangeable inputs.
Handles race conditions so only one actuation token is issued per plan.
"""

from __future__ import annotations
from enum import Enum, auto
from typing import Optional, Callable, Dict, Any, List
from common.schemas import ActionPlan, ConfirmResult
from board.actuation.authz import TokenAuthority, AuthToken


class FSMState(Enum):
    IDLE = auto()
    PROMPTING = auto()
    CONFIRMED = auto()
    DECLINED = auto()
    ABANDONED = auto()
    ACTUATING = auto()


class ConfirmFSM:
    def __init__(
        self,
        token_authority: TokenAuthority,
        clock_fn: Callable[[], float],
        on_prompt: Optional[Callable[[str], None]] = None,
        on_led_state: Optional[Callable[[str], None]] = None,
    ):
        self._auth = token_authority
        self._now = clock_fn
        self._on_prompt = on_prompt
        self._on_led_state = on_led_state

        self.state: FSMState = FSMState.IDLE
        self.current_plan: Optional[ActionPlan] = None
        self.prompt_start_time: float = 0.0
        self.reprompt_count: int = 0
        self.issued_token: Optional[AuthToken] = None
        self.result: Optional[ConfirmResult] = None
        self.history: List[FSMState] = [FSMState.IDLE]

    def _set_state(self, new_state: FSMState):
        self.state = new_state
        self.history.append(new_state)

    def start_plan(self, plan: ActionPlan):
        """Transition IDLE -> PROMPTING with given plan."""
        if self.state != FSMState.IDLE:
            raise RuntimeError(f"Cannot start plan when FSM is in state {self.state}")
        if plan.tier != 1 or not plan.requires_confirmation:
            raise ValueError("ConfirmFSM only handles Tier 1 plans requiring confirmation")

        self.current_plan = plan
        self.reprompt_count = 0
        self.issued_token = None
        self.result = None
        self.prompt_start_time = self._now()
        self._set_state(FSMState.PROMPTING)

        if self._on_led_state:
            self._on_led_state("amber")
        if self._on_prompt and plan.prompt_text:
            self._on_prompt(plan.prompt_text)

    def tick(self):
        """Check timeouts according to injected clock."""
        if self.state != FSMState.PROMPTING or not self.current_plan:
            return

        now = self._now()
        elapsed = now - self.prompt_start_time
        if elapsed >= self.current_plan.timeout_s:
            if self.reprompt_count < self.current_plan.max_reprompts:
                # Reprompt
                self.reprompt_count += 1
                self.prompt_start_time = now
                if self._on_prompt and self.current_plan.prompt_text:
                    self._on_prompt(self.current_plan.prompt_text)
            else:
                # Abandoned
                self._set_state(FSMState.ABANDONED)
                if self._on_led_state:
                    self._on_led_state("off")
                self.result = ConfirmResult(
                    plan_id=self.current_plan.plan_id,
                    outcome="abandoned",
                    channel="none",
                    latency_ms=(now - (self.prompt_start_time - self.reprompt_count * self.current_plan.timeout_s)) * 1000.0,
                )

    def on_voice_input(self, text: str):
        """Process voice input utterance."""
        t = text.strip().lower()
        if t in {"yes", "confirm", "proceed", "clean"}:
            self._confirm("voice")
        elif t in {"no", "stop", "cancel", "decline"}:
            self._decline("voice")

    def on_gesture_input(self, gesture: str):
        """Process gesture input."""
        g = gesture.strip().lower()
        if g in {"thumbs_up", "nod"}:
            self._confirm("gesture")
        elif g in {"open_palm", "shake_head"}:
            self._decline("gesture")

    def _confirm(self, channel: str):
        """Confirmation handling with race resolution."""
        if self.state != FSMState.PROMPTING or not self.current_plan:
            return

        now = self._now()
        self._set_state(FSMState.CONFIRMED)
        if self._on_led_state:
            self._on_led_state("green")

        latency_ms = max(0.0, (now - self.prompt_start_time) * 1000.0)
        self.result = ConfirmResult(
            plan_id=self.current_plan.plan_id,
            outcome="confirmed",
            channel=channel,
            latency_ms=latency_ms,
        )

        # Issue single token only once
        if self.issued_token is None:
            self.issued_token = self._auth.issue_token(
                plan_id=self.current_plan.plan_id,
                action=self.current_plan.action,
                tier=self.current_plan.tier,
                current_time=now,
            )

        # Transition to ACTUATING
        self._set_state(FSMState.ACTUATING)

    def _decline(self, channel: str):
        if self.state != FSMState.PROMPTING or not self.current_plan:
            return

        now = self._now()
        self._set_state(FSMState.DECLINED)
        if self._on_led_state:
            self._on_led_state("off")

        latency_ms = max(0.0, (now - self.prompt_start_time) * 1000.0)
        self.result = ConfirmResult(
            plan_id=self.current_plan.plan_id,
            outcome="declined",
            channel=channel,
            latency_ms=latency_ms,
        )

    def reset_to_idle(self):
        """Return to IDLE after actuation/logging complete."""
        self._set_state(FSMState.IDLE)
        self.current_plan = None
        self.issued_token = None
