"""board/vision/spill/detector.py - Combined Layer 1 + Layer 2 Spill Detector

Combines FloorChangeDetector (Layer 1) and SpillClassifier (Layer 2) to emit
Stage 3 section 10.2 `floor_hazard` events:
- Emits once when a valid non-shadow blob passes PERSIST_S.
- Re-emits every 10 s while persisting with the same hazard_id.
- Emits once more with `"cleared": true` when the hazard disappears.
- Drops `shadow_light` predictions and logs them.
- Reports `kind: "unknown"` when Layer 2 is disabled/unavailable or max prob < CLS_MIN_CONF.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import yaml

from board.vision.spill.classifier import SpillClassifier
from board.vision.spill.floor_change import FloorChangeDetector, SpillCandidate

logger = logging.getLogger("vision.spill")


def _spill_dataclass_to_dict(spill_obj: Any, policy_obj: Any = None) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key in (
        "SPILL_FPS",
        "REF_FRAMES",
        "REF_REFRESH_S",
        "DIFF_T",
        "W_L",
        "W_AB",
        "W_GRAD",
        "GLOBAL_CHANGE_FRAC",
        "PERSIST_S",
        "PERSON_MASK_EXPAND",
        "AREA_MIN",
        "MM_PER_PX",
        "BLOB_IOU_THRESH",
        "REPEAT_EMIT_S",
    ):
        if hasattr(spill_obj, key):
            out[key] = getattr(spill_obj, key)
    if hasattr(spill_obj, "classifier"):
        cls_obj = getattr(spill_obj, "classifier")
        if isinstance(cls_obj, dict):
            out["classifier"] = dict(cls_obj)
        else:
            cls_d: Dict[str, Any] = {}
            for ckey in ("enabled", "backend", "engine", "onnx", "input", "CLS_MIN_CONF", "classes"):
                if hasattr(cls_obj, ckey):
                    val = getattr(cls_obj, ckey)
                    if ckey == "onnx" and not val:
                        continue
                    cls_d[ckey] = list(val) if ckey == "classes" else val
            out["classifier"] = cls_d
    if "AREA_MIN" not in out and policy_obj is not None:
        thresholds = getattr(policy_obj, "thresholds", None)
        if thresholds is not None and hasattr(thresholds, "AREA_MIN"):
            out["AREA_MIN"] = float(getattr(thresholds, "AREA_MIN"))
    return out


def _load_yaml_or_dict(cfg: Any) -> Dict[str, Any]:
    if cfg is None:
        return {}
    if isinstance(cfg, dict):
        if "spill" in cfg and "SPILL_FPS" not in cfg:
            spill_val = cfg["spill"]
            out = dict(spill_val) if isinstance(spill_val, dict) else _spill_dataclass_to_dict(spill_val, cfg.get("policy"))
            if "AREA_MIN" in cfg and "AREA_MIN" not in out:
                out["AREA_MIN"] = cfg["AREA_MIN"]
            return out
        return cfg
    if isinstance(cfg, str):
        with open(cfg, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return data if isinstance(data, dict) else {}
    if hasattr(cfg, "spill"):
        spill_obj = getattr(cfg, "spill")
        policy_obj = getattr(cfg, "policy", None)
        if isinstance(spill_obj, dict):
            return dict(spill_obj)
        return _spill_dataclass_to_dict(spill_obj, policy_obj)
    if hasattr(cfg, "SPILL_FPS") or hasattr(cfg, "classifier"):
        return _spill_dataclass_to_dict(cfg)
    raise TypeError(f"Unsupported config type: {type(cfg)}")


class SpillDetector:
    """Stage 3 SpillDetector following section 2.4 & 18.3 lifecycle contract."""

    SOURCE_NAME = "vision.spill"

    def __init__(
        self,
        cfg: Any = None,
        zones_cfg: Any = None,
        source_mode: str = "shared",
        source_path: Optional[str] = None,
    ):
        if zones_cfg is None and cfg is not None and not isinstance(cfg, (dict, str)) and hasattr(cfg, "zones"):
            zones_cfg = getattr(cfg, "zones")
        elif zones_cfg is None and isinstance(cfg, dict) and "zones" in cfg:
            zones_cfg = cfg["zones"]
        self.cfg: Dict[str, Any] = _load_yaml_or_dict(cfg)
        self.zones_cfg = zones_cfg
        self.source_mode = source_mode
        self.source_path = source_path

        self.repeat_interval_s: float = float(self.cfg.get("REPEAT_EMIT_S", 10.0))
        self.spill_fps: float = float(self.cfg.get("SPILL_FPS", 4.0))

        self.layer1 = FloorChangeDetector(self.cfg, zones_cfg=zones_cfg)
        self.classifier = SpillClassifier(self.cfg)
        self._classifier_ready: bool = False

        self._seq: int = 0
        self._active_hazards: Dict[str, Dict[str, Any]] = {}
        self._pending_events: List[Dict[str, Any]] = []
        self._frame_source: Any = None
        self._started: bool = False
        self.dropped_shadow_count: int = 0

    def _next_seq(self) -> int:
        seq = self._seq
        self._seq += 1
        return seq

    def _make_hazard_event(
        self,
        ts: float,
        data: Dict[str, Any],
    ) -> Dict[str, Any]:
        return {
            "type": "floor_hazard",
            "ts": float(ts),
            "source": self.SOURCE_NAME,
            "seq": self._next_seq(),
            "data": data,
        }

    def _make_fault_event(self, ts: float, what: str, detail: str) -> Dict[str, Any]:
        return {
            "type": "fault",
            "ts": float(ts),
            "source": self.SOURCE_NAME,
            "seq": self._next_seq(),
            "data": {
                "proc": "p_vision",
                "what": what,
                "detail": detail,
            },
        }

    def start(self) -> None:
        """Initialize classifier backend (ONNXRuntime/TensorRT) and optional FrameSource."""
        if self.classifier.enabled:
            try:
                self.classifier.load()
                self._classifier_ready = True
            except Exception as exc:
                logger.error("Failed to load Layer 2 spill classifier: %s", exc)
                self._classifier_ready = False
                self._pending_events.append(
                    self._make_fault_event(
                        time.time(),
                        "spill_classifier_load_failed",
                        str(exc),
                    )
                )
        else:
            self._classifier_ready = False
        self._started = True

    def _ensure_classifier_started(self) -> None:
        if not self._started:
            self.start()

    def _classify_candidate(
        self, cand: SpillCandidate, ts: float
    ) -> Tuple[str, Optional[float]]:
        if not self.classifier.enabled or not self._classifier_ready:
            return "unknown", None
        try:
            kind, conf, _ = self.classifier.classify(cand.crop_rgb)
            return kind, conf
        except Exception as exc:
            logger.error("Layer 2 spill classification error: %s", exc)
            self._pending_events.append(
                self._make_fault_event(ts, "spill_classifier_infer_failed", str(exc))
            )
            return "unknown", None

    def process(
        self,
        frame: np.ndarray,
        person_boxes: List[Tuple[int, int, int, int]],
        ts: float,
    ) -> List[Dict[str, Any]]:
        """Run Layer 1 + Layer 2 on a single frame and return floor_hazard event dicts."""
        self._ensure_classifier_started()

        ready_candidates, gone_ids = self.layer1.update(
            frame, person_boxes=person_boxes, ts=ts
        )
        emitted: List[Dict[str, Any]] = []

        for cand in ready_candidates:
            kind, conf = self._classify_candidate(cand, ts)

            if kind == "shadow_light":
                self.dropped_shadow_count += 1
                logger.info(
                    "Dropped shadow_light candidate %s (zone=%s, conf=%s)",
                    cand.hazard_id,
                    cand.zone,
                    conf,
                )
                if cand.hazard_id in self._active_hazards:
                    prev = self._active_hazards.pop(cand.hazard_id)
                    cleared_data = dict(prev["data"])
                    cleared_data["cleared"] = True
                    emitted.append(self._make_hazard_event(ts, cleared_data))
                continue

            data: Dict[str, Any] = {
                "zone": cand.zone,
                "area_cm2": round(float(cand.area_cm2), 2),
                "kind": kind,
                "conf": conf,
                "bbox": [int(v) for v in cand.bbox],
                "persist_s": round(float(cand.persist_s), 3),
                "hazard_id": cand.hazard_id,
            }

            if cand.hazard_id not in self._active_hazards:
                self._active_hazards[cand.hazard_id] = {
                    "last_emit_ts": float(ts),
                    "data": dict(data),
                }
                emitted.append(self._make_hazard_event(ts, data))
            else:
                state = self._active_hazards[cand.hazard_id]
                state["data"] = dict(data)
                if (float(ts) - float(state["last_emit_ts"])) >= self.repeat_interval_s:
                    state["last_emit_ts"] = float(ts)
                    emitted.append(self._make_hazard_event(ts, data))

        for gid in gone_ids:
            if gid in self._active_hazards:
                prev = self._active_hazards.pop(gid)
                cleared_data = dict(prev["data"])
                cleared_data["cleared"] = True
                emitted.append(self._make_hazard_event(ts, cleared_data))

        return emitted

    def _open_frame_source(self) -> Any:
        if self._frame_source is not None:
            return self._frame_source
        from board.capture.frame_source import FrameSource  # lazy import

        kwargs: Dict[str, Any] = {"mode": self.source_mode}
        if self.source_path is not None:
            kwargs["path"] = self.source_path
        self._frame_source = FrameSource(**kwargs)
        if hasattr(self._frame_source, "start"):
            self._frame_source.start()
        return self._frame_source

    def step(self) -> None:
        """Read one frame from FrameSource and buffer emitted events."""
        self._ensure_classifier_started()
        src = self._open_frame_source()
        frame, ts, _seq = src.read()  # FrameSource.read() -> (frame, ts, seq)
        if frame is None:
            return
        evts = self.process(frame, person_boxes=[], ts=float(ts))
        self._pending_events.extend(evts)

    def events(self) -> List[Dict[str, Any]]:
        """Return and drain buffered events from start()/step()."""
        out = list(self._pending_events)
        self._pending_events.clear()
        return out

    def stop(self) -> None:
        if self._frame_source is not None and hasattr(self._frame_source, "stop"):
            self._frame_source.stop()
        self._frame_source = None
        self.classifier.close()
        self._started = False


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run SAHAY SpillDetector standalone.")
    parser.add_argument(
        "--source",
        choices=["camera", "file", "shared"],
        default="camera",
        help="Frame source mode",
    )
    parser.add_argument("--path", default=None, help="Video/image path when --source file")
    parser.add_argument("--config", default="config/spill.yaml", help="Path to spill.yaml")
    parser.add_argument("--zones", default="config/zones.yaml", help="Path to zones.yaml")
    parser.add_argument("--max-frames", type=int, default=0, help="Stop after N frames (0=unlimited)")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    zones_arg = args.zones if args.zones and os.path.exists(args.zones) else None
    if not os.path.exists(args.config):
        parser.error(f"spill config not found: {args.config}")
    det = SpillDetector(
        cfg=args.config,
        zones_cfg=zones_arg,
        source_mode=args.source,
        source_path=args.path,
    )
    det.start()
    count = 0
    try:
        while args.max_frames <= 0 or count < args.max_frames:
            det.step()
            for evt in det.events():
                print(json.dumps(evt), flush=True)
            count += 1
    except KeyboardInterrupt:
        pass
    finally:
        det.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
