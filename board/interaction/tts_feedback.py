"""board/interaction/tts_feedback.py - Audio and LED feedback coordinator
"""

from __future__ import annotations
from typing import Dict, Any, Optional
from board.hardware.interfaces import AudioSpeaker, StatusLED


class InteractionFeedbackCoordinator:
    def __init__(self, speaker: AudioSpeaker, led: StatusLED, config: Optional[Dict[str, Any]] = None):
        self._speaker = speaker
        self._led = led
        self._cfg = config or {}

    def on_prompt_start(self, prompt_text: str):
        self._led.set_color("amber")
        # Synthesize / stream to speaker (mocked / fake for host tests)
        self._speaker.play_wav(prompt_text.encode("utf-8"))

    def on_confirm_success(self):
        self._led.set_color("green")

    def on_decline_or_timeout(self):
        self._led.set_color("off")
        self._speaker.stop()
