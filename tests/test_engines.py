"""Tests for Worker B Voice & AI Engines.
Verifies:
- Offline KWS keyword matching, energy thresholding, and rejection
- Offline TTS synthesis latency profiling
- Face embedding pluggable matching and unknown person announcement
"""

import pytest
import numpy as np
from board.interaction.new_engines.offline_kws import OfflineKWSEngine
from board.interaction.new_engines.offline_tts import OfflineTTSEngine
from board.interaction.new_engines.face_embedding import FaceEmbeddingEngine

def test_offline_kws_confirm_and_reject():
    kws = OfflineKWSEngine(min_confidence=0.80, energy_thresh_rms=0.01)
    
    # 1. Low energy / silence rejected
    silent_audio = np.zeros(1600, dtype=np.float32)
    assert kws.spot_keyword(silent_audio, "yes", confidence=0.95) is None
    
    # 2. Normal audio energy but low confidence (< 0.80) rejected
    normal_audio = np.ones(1600, dtype=np.float32) * 0.1
    assert kws.spot_keyword(normal_audio, "yes", confidence=0.75) is None
    
    # 3. Normal audio, high confidence, valid keyword -> confirm
    res = kws.spot_keyword(normal_audio, "yes", confidence=0.92)
    assert res == ("confirm", "yes")
    
    # 4. Hindi keyword 'haan' -> confirm
    res_haan = kws.spot_keyword(normal_audio, "haan", confidence=0.89)
    assert res_haan == ("confirm", "haan")
    
    # 5. Decline keyword 'no' -> decline
    res_no = kws.spot_keyword(normal_audio, "no", confidence=0.95)
    assert res_no == ("decline", "no")
    
    # 6. Unknown word rejected
    assert kws.spot_keyword(normal_audio, "computer", confidence=0.99) is None

def test_offline_tts_latency():
    tts = OfflineTTSEngine()
    res = tts.synthesize_prompt("Water detected on the floor. Send cleaner?")
    assert "latency_ms" in res
    assert res["latency_ms"] > 0.0
    assert len(tts.synthesized_history) == 1

def test_face_embedding_matching_and_unknown():
    engine = FaceEmbeddingEngine(similarity_threshold=0.70)
    
    # Enroll resident "Dadi"
    dadi_vec = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    engine.enroll_face("Dadi", dadi_vec)
    
    # Query with matching face
    q_match = np.array([0.95, 0.05, 0.0, 0.0], dtype=np.float32)
    name, sim = engine.identify_person(q_match)
    assert name == "Dadi"
    assert sim >= 0.70
    
    # Query with stranger/unknown face
    q_stranger = np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32)
    name, sim = engine.identify_person(q_stranger)
    assert name == "UNKNOWN"
    assert sim < 0.70
