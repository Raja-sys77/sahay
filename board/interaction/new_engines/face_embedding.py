"""board/interaction/new_engines/face_embedding.py - Face Embedding & Recognition Stub

Licence Check:
- InsightFace (ArcFace / Glint360k): Non-commercial research-only license.
  STATUS: BLOCKED for commercial / production competition deployment per Standing Rules §10.
- Pluggable Interface: Implements Unknown-Person announcement against a pluggable
  interface with synthetic face embeddings. Model status marked: DECISION PENDING.
"""

from __future__ import annotations
import numpy as np
from typing import Optional, Tuple, Dict, Any


class FaceEmbeddingEngine:
    def __init__(self, similarity_threshold: float = 0.65):
        self.threshold = similarity_threshold
        self.enrolled_faces: Dict[str, np.ndarray] = {}
        self.licence_status = "DECISION PENDING (Non-commercial research restriction on popular weights)"

    def enroll_face(self, name: str, embedding: np.ndarray):
        norm = np.linalg.norm(embedding)
        self.enrolled_faces[name] = embedding / norm if norm > 0 else embedding

    def identify_person(self, query_embedding: np.ndarray) -> Tuple[str, float]:
        """Match query embedding against enrolled faces.
        Returns (name, cosine_similarity). If no match >= threshold, returns ('UNKNOWN', max_sim).
        """
        if not self.enrolled_faces:
            return ("UNKNOWN", 0.0)

        q_norm = np.linalg.norm(query_embedding)
        q = query_embedding / q_norm if q_norm > 0 else query_embedding

        best_name = "UNKNOWN"
        best_sim = -1.0

        for name, emb in self.enrolled_faces.items():
            sim = float(np.dot(q, emb))
            if sim > best_sim:
                best_sim = sim
                if sim >= self.threshold:
                    best_name = name

        return (best_name, round(best_sim, 3))
