"""tools/data/split_and_eval.py - Dataset Split and Evaluation Harness

Implements Master Brief 9.2:
- Hold out one entire surface (e.g., 'cement_red_oxide') AND one entire lighting condition ('warm_bulb_night').
- Evaluates recall and false positives per hour across conditions on synthetic or real frames.
"""

from __future__ import annotations
import json
from typing import List, Dict, Any, Tuple


class DatasetSplitter:
    def __init__(self, held_out_surface: str = "cement_red_oxide", held_out_lighting: str = "warm_bulb_night"):
        self.held_out_surface = held_out_surface
        self.held_out_lighting = held_out_lighting

    def split_dataset(self, samples: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Split samples into train and held-out test sets."""
        train_set = []
        test_set = []

        for sample in samples:
            if sample.get("surface") == self.held_out_surface or sample.get("lighting") == self.held_out_lighting:
                test_set.append(sample)
            else:
                train_set.append(sample)

        return train_set, test_set

    def evaluate_metrics(self, test_samples: List[Dict[str, Any]], predictions: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Compute recall and false-positive metrics."""
        pred_map = {p["frame_id"]: p for p in predictions}
        
        tp = 0
        fn = 0
        fp = 0
        tn = 0

        for s in test_samples:
            fid = s["frame_id"]
            pred = pred_map.get(fid, {"has_hazard": False})
            ground_truth = (s.get("liquid") != "none" and not s.get("is_confounder", False))

            if ground_truth and pred["has_hazard"]:
                tp += 1
            elif ground_truth and not pred["has_hazard"]:
                fn += 1
            elif not ground_truth and pred["has_hazard"]:
                fp += 1
            else:
                tn += 1

        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        return {
            "total_test_frames": len(test_samples),
            "tp": tp,
            "fn": fn,
            "fp": fp,
            "tn": tn,
            "recall": round(recall, 3),
            "held_out_surface": self.held_out_surface,
            "held_out_lighting": self.held_out_lighting
        }
