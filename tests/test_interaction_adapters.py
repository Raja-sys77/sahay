"""Tests for Voice KWS, Gesture Adapter, and TTS Feedback Coordinator.
Verifies keyword spotting, gesture confidence thresholds, and adversarial rejection behavior.
"""
import pytest
from board.interaction.voice_kws import VoiceKWSAdapter
from board.interaction.gesture_adapter import GestureAdapter
from board.interaction.tts_feedback import InteractionFeedbackCoordinator
from board.hardware.fakes import FakeAudioSpeaker, FakeStatusLED
from board.interaction.confirm_fsm import ConfirmFSM, FSMState
from board.actuation.authz import TokenAuthority
from common.schemas import ActionPlan

@pytest.fixture
def t1_plan():
    return ActionPlan(
        plan_id="pln_adapt_test",
        event_id="evt_adapt_01",
        tier=1,
        action="dispatch_floor_cleaner",
        prompt_text="Clean spill?",
        requires_confirmation=True,
        confirm_channels=["voice", "gesture"],
        timeout_s=10.0,
        max_reprompts=1,
        reason="Test plan for interaction adapters"
    )

@pytest.fixture
def interaction_config():
    return {
        "voice": {
            "keywords": {"confirm": ["yes", "haan"], "decline": ["no", "nahi"]},
            "min_confidence": 0.80,
            "energy_threshold_rms": 0.01
        },
        "gesture": {
            "gestures": {"confirm": ["thumbs_up"], "decline": ["open_palm"]},
            "min_confidence": 0.85
        }
    }

def test_voice_kws_confirm_and_reject(t1_plan, interaction_config):
    auth = TokenAuthority()
    fsm = ConfirmFSM(token_authority=auth, clock_fn=lambda: 100.0)
    fsm.start_plan(t1_plan)
    adapter = VoiceKWSAdapter(fsm, interaction_config)

    # 1. Low energy / babble rejected
    res = adapter.process_utterance("yes", confidence=0.95, energy_rms=0.005)
    assert res is None
    assert fsm.state == FSMState.PROMPTING

    # 2. Low confidence (< 0.80) rejected
    res = adapter.process_utterance("yes", confidence=0.75, energy_rms=0.05)
    assert res is None
    assert fsm.state == FSMState.PROMPTING

    # 3. Unknown word rejected
    res = adapter.process_utterance("banana", confidence=0.99, energy_rms=0.05)
    assert res is None
    assert fsm.state == FSMState.PROMPTING

    # 4. Valid confirmation triggers transition to CONFIRMED (and auto to ACTUATING)
    res = adapter.process_utterance("yes", confidence=0.88, energy_rms=0.05)
    assert res == "confirmed"
    assert FSMState.CONFIRMED in fsm.history
    assert fsm.state == FSMState.ACTUATING

def test_voice_kws_decline(t1_plan, interaction_config):
    auth = TokenAuthority()
    fsm = ConfirmFSM(token_authority=auth, clock_fn=lambda: 100.0)
    fsm.start_plan(t1_plan)
    adapter = VoiceKWSAdapter(fsm, interaction_config)

    # Explicit 'no' triggers decline
    res = adapter.process_utterance("no", confidence=0.90, energy_rms=0.05)
    assert res == "declined"
    assert fsm.state == FSMState.DECLINED

def test_gesture_adapter_confirm_and_reject(t1_plan, interaction_config):
    auth = TokenAuthority()
    fsm = ConfirmFSM(token_authority=auth, clock_fn=lambda: 100.0)
    fsm.start_plan(t1_plan)
    adapter = GestureAdapter(fsm, interaction_config)

    # 1. Low confidence (< 0.85) rejected
    res = adapter.process_gesture("thumbs_up", confidence=0.80)
    assert res is None
    assert fsm.state == FSMState.PROMPTING

    # 2. Unknown gesture rejected
    res = adapter.process_gesture("wave", confidence=0.95)
    assert res is None
    assert fsm.state == FSMState.PROMPTING

    # 3. Valid thumbs up triggers confirmation
    res = adapter.process_gesture("thumbs_up", confidence=0.90)
    assert res == "confirmed"
    assert FSMState.CONFIRMED in fsm.history
    assert fsm.state == FSMState.ACTUATING

def test_gesture_adapter_decline(t1_plan, interaction_config):
    auth = TokenAuthority()
    fsm = ConfirmFSM(token_authority=auth, clock_fn=lambda: 100.0)
    fsm.start_plan(t1_plan)
    adapter = GestureAdapter(fsm, interaction_config)

    # Open palm triggers decline
    res = adapter.process_gesture("open_palm", confidence=0.92)
    assert res == "declined"
    assert fsm.state == FSMState.DECLINED

def test_feedback_coordinator():
    speaker = FakeAudioSpeaker()
    led = FakeStatusLED()
    coord = InteractionFeedbackCoordinator(speaker, led)

    coord.on_prompt_start("Please confirm hazard")
    assert led.get_color() == "amber"
    assert len(speaker.played_items) == 1

    coord.on_confirm_success()
    assert led.get_color() == "green"

    coord.on_decline_or_timeout()
    assert led.get_color() == "off"
    assert not speaker.is_playing
