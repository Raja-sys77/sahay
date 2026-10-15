"""board/interaction/voice_kws.py - Voice Keyword Spotting adapter

Feeds verified events into ConfirmFSM.
ADVERSARIAL RULE: Noise, unknown words, low confidence, or 'no' NEVER produce confirmation.
Only exact keywords above min_confidence trigger confirmation.
"""

from __future__ import annotations
from typing import Dict, Any, Optional
from board.interaction.confirm_fsm import ConfirmFSM


class VoiceKWSAdapter:
    def __init__(self, fsm: ConfirmFSM, config: Dict[str, Any]):
        self._fsm = fsm
        self._cfg = config.get("voice", {})
        self._confirm_kw = set(self._cfg.get("keywords", {}).get("confirm", ["yes"]))
        self._decline_kw = set(self._cfg.get("keywords", {}).get("decline", ["no"]))
        self._min_conf = float(self._cfg.get("min_confidence", 0.80))
        self._min_energy = float(self._cfg.get("energy_threshold_rms", 0.01))

    def process_utterance(self, word: str, confidence: float, energy_rms: float = 0.05) -> Optional[str]:
        """Process utterance and route to FSM only if above confidence and energy thresholds.
        Returns 'confirmed', 'declined', or None.
        """
        w = word.strip().lower()

        # Gate on energy & confidence
        if energy_rms < self._min_energy:
            return None
        if confidence < self._min_conf:
            return None

        if w in self._confirm_kw:
            self._fsm.on_voice_input(w)
            return "confirmed"
        elif w in self._decline_kw:
            self._fsm.on_voice_input(w)
            return "declined"
        else:
            # Unknown word / speech babble: rejected
            return None
