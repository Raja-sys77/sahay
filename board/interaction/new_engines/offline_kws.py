"""board/interaction/new_engines/offline_kws.py - Offline Keyword Spotting Engine

Licence Check:
- Candidate Engine: PocketSphinx / Open-source Keyword Spotter (BSD-2-Clause / MIT)
- Acoustic Models: CMU Sphinx PocketSphinx acoustic model (BSD-style permissive)
- Licences: Permissive (non-GPL, non-AGPL).

Offline Keyword Spotting adapter evaluating audio energy (RMS) and keyword matching
for 'yes'/'haan' (confirm) and 'no'/'nahi' (decline).
"""

from __future__ import annotations
import math
import numpy as np
from typing import Optional, Dict, Any, Tuple


class OfflineKWSEngine:
    def __init__(self, sample_rate: int = 16000, min_confidence: float = 0.80, energy_thresh_rms: float = 0.01):
        self.sample_rate = sample_rate
        self.min_confidence = min_confidence
        self.energy_thresh_rms = energy_thresh_rms
        self.confirm_keywords = {"yes", "haan", "confirm", "proceed", "clean"}
        self.decline_keywords = {"no", "nahi", "cancel", "stop"}

    def compute_energy_rms(self, audio_data: np.ndarray) -> float:
        """Compute RMS energy of audio buffer."""
        if len(audio_data) == 0:
            return 0.0
        return float(np.sqrt(np.mean(audio_data.astype(np.float32) ** 2)))

    def spot_keyword(self, audio_data: np.ndarray, detected_text: str, confidence: float) -> Optional[Tuple[str, str]]:
        """Evaluate audio chunk and recognized keyword.
        Returns (action: 'confirm'|'decline', word) or None if below thresholds or unknown.
        """
        energy = self.compute_energy_rms(audio_data)
        if energy < self.energy_thresh_rms:
            return None
        if confidence < self.min_confidence:
            return None

        clean_text = detected_text.strip().lower()
        if clean_text in self.confirm_keywords:
            return ("confirm", clean_text)
        elif clean_text in self.decline_keywords:
            return ("decline", clean_text)
        return None
