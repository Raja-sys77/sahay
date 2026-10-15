"""board/interaction/gesture_adapter.py - Gesture recognition adapter

Feeds verified gesture events into ConfirmFSM.
ADVERSARIAL RULE: Unknown gestures, low confidence, or 'open_palm' NEVER trigger confirmation.
Only exact gesture above min_confidence triggers confirmation.
"""

from __future__ import annotations
from typing import Dict, Any, Optional
from board.interaction.confirm_fsm import ConfirmFSM


class GestureAdapter:
    def __init__(self, fsm: ConfirmFSM, config: Dict[str, Any]):
        self._fsm = fsm
        self._cfg = config.get("gesture", {})
        self._confirm_gestures = set(self._cfg.get("gestures", {}).get("confirm", ["thumbs_up"]))
        self._decline_gestures = set(self._cfg.get("gestures", {}).get("decline", ["open_palm"]))
        self._min_conf = float(self._cfg.get("min_confidence", 0.85))

    def process_gesture(self, gesture_name: str, confidence: float) -> Optional[str]:
        """Process detected gesture and route to FSM.
        Returns 'confirmed', 'declined', or None.
        """
        g = gesture_name.strip().lower()

        if confidence < self._min_conf:
            return None

        if g in self._confirm_gestures:
            self._fsm.on_gesture_input(g)
            return "confirmed"
        elif g in self._decline_gestures:
            self._fsm.on_gesture_input(g)
            return "declined"
        else:
            return None
