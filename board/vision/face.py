"""board/vision/face.py - YuNet + SFace Face Recognition Pipeline (W2)

Implements Stage 3 Section 6 F1, Section 10.2, Section 12.3, Section 18.3:
- Searches upper 60% of each person box padded by 20%
- YuNet (face_detection_yunet_2022mar.onnx, DET_SCORE=0.8, FACE_MIN_PX=60)
- SFace (face_recognition_sface_2021dec.onnx, 112x112 alignCrop, 1x128 L2-normalized embedding)
- Cosine similarity vs enrolled.yaml + config/emb/<id>.npy vectors (FACE_THRESH=0.363)
- Runs on new person (count increases) or every FACE_RECHECK_S (1 s) while unknown up to
  FACE_MAX_CHECKS (10); emits face_result (resident, helper, or unknown when checks == UNKNOWN_CONFIRM_N)
"""

from __future__ import annotations

import argparse
from collections import deque
import json
import logging
import os
import threading
import time
from typing import Any, Deque, Dict, List, Optional, Sequence, Tuple

import numpy as np

logger = logging.getLogger(__name__)


def _cfg_get(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


LABEL_HOLD_S = 10.0  # how long a box keeps its identity while its face is not visible
LABEL_MIN_IOU = 0.3
UNKNOWN_LABEL_CHECKS = 2  # one unmatched look is not enough to write "unknown" on a box


def _best_overlap(box: Tuple[int, ...], tracks: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The track whose box overlaps `box` most (at least LABEL_MIN_IOU), or None."""
    best, best_iou = None, LABEL_MIN_IOU
    ax, ay, aw, ah = (float(v) for v in box)
    for track in tracks:
        bx, by, bw, bh = (float(v) for v in track["box"])
        inter = max(0.0, min(ax + aw, bx + bw) - max(ax, bx)) * max(0.0, min(ay + ah, by + bh) - max(ay, by))
        union = aw * ah + bw * bh - inter
        iou = inter / union if union > 0 else 0.0
        if iou >= best_iou:
            best, best_iou = track, iou
    return best


def l2_normalize(vec: np.ndarray) -> np.ndarray:
    """Return 1D float32 L2-normalized vector."""
    arr = np.asarray(vec, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(arr))
    if norm > 1e-12:
        return (arr / norm).astype(np.float32)
    return arr.astype(np.float32)


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity between two embedding vectors."""
    na = l2_normalize(a)
    nb = l2_normalize(b)
    if na.shape != nb.shape:
        raise ValueError(f"Embedding shape mismatch: {na.shape} vs {nb.shape}")
    return float(np.dot(na, nb))


def match_embedding(
    emb: np.ndarray,
    gallery: Sequence[Dict[str, Any]],
    thresh: float,
) -> Tuple[Optional[Dict[str, Any]], float]:
    """Match L2-normalized query embedding against gallery entries.

    Each gallery item must include 'embedding' (1D array), plus 'id', 'name', 'role'.
    Returns (best_entry_if_above_thresh_else_None, best_cosine_similarity).
    """
    if not gallery:
        return None, 0.0

    query = l2_normalize(emb)
    best_entry: Optional[Dict[str, Any]] = None
    best_score = -1.0
    for entry in gallery:
        vec = entry["embedding"]
        score = float(np.dot(query, l2_normalize(vec)))
        if score > best_score:
            best_score = score
            best_entry = entry

    if best_entry is not None and best_score >= float(thresh):
        return best_entry, float(best_score)
    return None, float(best_score)


def average_enroll_embeddings(
    embs: Sequence[np.ndarray],
    drop_farthest: int = 2,
) -> np.ndarray:
    """Drop the `drop_farthest` embeddings farthest from the mean, average the rest, L2-normalize."""
    if len(embs) == 0:
        raise ValueError("Cannot average an empty list of embeddings")
    if drop_farthest < 0 or len(embs) <= drop_farthest:
        raise ValueError(
            f"Need more than drop_farthest={drop_farthest} embeddings, got {len(embs)}"
        )

    normed = np.stack([l2_normalize(e) for e in embs], axis=0)
    if drop_farthest > 0:
        mean_vec = l2_normalize(np.mean(normed, axis=0))
        dists = np.linalg.norm(normed - mean_vec[None, :], axis=1)
        keep_count = len(embs) - drop_farthest
        keep_indices = np.argsort(dists)[:keep_count]
        selected = normed[keep_indices]
    else:
        selected = normed

    return l2_normalize(np.mean(selected, axis=0))


def compute_face_crop_box(
    person_box: Tuple[int, int, int, int],
    frame_w: int,
    frame_h: int,
) -> Tuple[int, int, int, int]:
    """Return clipped [x, y, w, h] for upper 60% of person_box padded by 20%."""
    px, py, pw, ph = [float(v) for v in person_box]
    if pw <= 0 or ph <= 0 or frame_w <= 0 or frame_h <= 0:
        return (0, 0, 0, 0)

    upper_w = pw
    upper_h = ph * 0.60
    pad_x = upper_w * 0.20
    pad_y = upper_h * 0.20

    x1 = max(0, int(round(px - pad_x)))
    y1 = max(0, int(round(py - pad_y)))
    x2 = min(int(frame_w), int(round(px + upper_w + pad_x)))
    y2 = min(int(frame_h), int(round(py + upper_h + pad_y)))
    return (x1, y1, max(0, x2 - x1), max(0, y2 - y1))


def load_enrolled_gallery(
    enrolled_cfg_or_path: Any = "config/enrolled.yaml",
) -> List[Dict[str, Any]]:
    """Load enrolled.yaml (or EnrolledConfig) and its .npy embeddings into memory."""
    if enrolled_cfg_or_path is None:
        return []

    base_dir = "config"
    entries_raw: List[Any] = []

    if isinstance(enrolled_cfg_or_path, str):
        if not os.path.exists(enrolled_cfg_or_path):
            return []
        base_dir = os.path.dirname(os.path.abspath(enrolled_cfg_or_path))
        import yaml

        with open(enrolled_cfg_or_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        entries_raw = list(data.get("enrolled", []))
    elif isinstance(enrolled_cfg_or_path, list):
        entries_raw = enrolled_cfg_or_path
    else:
        entries_raw = list(_cfg_get(enrolled_cfg_or_path, "enrolled", []))

    gallery: List[Dict[str, Any]] = []
    for item in entries_raw:
        if isinstance(item, dict) and "embedding" in item:
            gallery.append(
                {
                    "id": str(item["id"]),
                    "name": str(item.get("name") or item.get("label") or item["id"]),
                    "role": str(item.get("role") or _infer_role(item)),
                    "embedding": l2_normalize(np.asarray(item["embedding"], dtype=np.float32)),
                }
            )
            continue

        pid = str(_cfg_get(item, "id", ""))
        pname = str(_cfg_get(item, "name", "") or _cfg_get(item, "label", "") or pid)
        prole = str(_cfg_get(item, "role", "") or _infer_role(item))
        emb_rel = str(_cfg_get(item, "embedding_file", ""))
        if not pid or not emb_rel:
            continue

        candidates = [
            emb_rel,
            os.path.join(base_dir, emb_rel),
            os.path.join("config", emb_rel),
        ]
        emb_path = next((p for p in candidates if os.path.exists(p)), None)
        if emb_path is None:
            logger.warning("Enrolled embedding file missing for %s: %s", pid, emb_rel)
            continue
        vec = np.load(emb_path)
        gallery.append(
            {
                "id": pid,
                "name": pname,
                "role": prole,
                "embedding": l2_normalize(vec),
            }
        )
    return gallery


def _infer_role(item: Any) -> str:
    label = str(_cfg_get(item, "label", "")).lower()
    if "helper" in label:
        return "helper"
    return "resident"


class FaceRecognizer:
    """YuNet + SFace face recognizer emitting Section 10.2 face_result events."""

    def __init__(self, cfg: Any):
        raw_cfg = cfg
        vision_cfg = _cfg_get(raw_cfg, "vision", raw_cfg)
        face_cfg = _cfg_get(vision_cfg, "face", vision_cfg)

        self.detector_path: str = str(
            _cfg_get(face_cfg, "detector", "models/face/face_detection_yunet_2022mar.onnx")
        )
        self.detector_alternatives: List[str] = [str(x) for x in (_cfg_get(face_cfg, "detector_alternatives", ()) or ())]
        self.detector_used: Optional[str] = None
        self.recognizer_path: str = str(
            _cfg_get(face_cfg, "recognizer", "models/face/face_recognition_sface_2021dec.onnx")
        )
        self.backend: str = str(_cfg_get(face_cfg, "backend", "cpu")).lower()
        self.det_score: float = float(_cfg_get(face_cfg, "DET_SCORE", 0.8))
        self.face_min_px: int = int(_cfg_get(face_cfg, "FACE_MIN_PX", 60))
        self.det_min_input_px: int = int(_cfg_get(face_cfg, "DET_MIN_INPUT_PX", 64))
        self._detect_fault_sent: bool = False
        self.face_thresh: float = float(_cfg_get(face_cfg, "FACE_THRESH", 0.363))
        self.face_recheck_s: float = float(_cfg_get(face_cfg, "FACE_RECHECK_S", 1.0))
        self.face_max_checks: int = int(_cfg_get(face_cfg, "FACE_MAX_CHECKS", 10))
        self.absent_reset_s: float = float(_cfg_get(face_cfg, "FACE_ABSENT_RESET_S", 5.0))
        self._absent_since: Optional[float] = None
        self.unknown_confirm_n: int = int(_cfg_get(face_cfg, "UNKNOWN_CONFIRM_N", 3))

        enrolled_src = _cfg_get(raw_cfg, "enrolled", None)
        if enrolled_src is None:
            enrolled_src = _cfg_get(raw_cfg, "enrolled_path", "config/enrolled.yaml")
        self.gallery: List[Dict[str, Any]] = load_enrolled_gallery(enrolled_src)

        self._source_spec: Any = _cfg_get(raw_cfg, "source", None)
        self._frame_source: Any = None
        self._cv_cap: Any = None
        self._person_detector: Any = _cfg_get(raw_cfg, "person_detector", None)

        self._detector: Any = None
        self._recognizer: Any = None

        self.reset_state()

        self._seq: int = 0
        self._pending_events: Deque[Dict[str, Any]] = deque(maxlen=256)
        self._started: bool = False

    def _next_seq(self) -> int:
        seq = self._seq
        self._seq += 1
        return seq

    def _make_event(self, event_type: str, ts: float, data: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "type": event_type,
            "ts": float(ts),
            "source": "vision.face",
            "seq": self._next_seq(),
            "data": data,
        }

    def _emit_fault(self, what: str, detail: str, ts: Optional[float] = None) -> None:
        now = time.time() if ts is None else float(ts)
        evt = self._make_event(
            "fault",
            now,
            {"proc": "vision.face", "what": what, "detail": detail},
        )
        self._pending_events.append(evt)
        logger.error("FaceRecognizer fault [%s]: %s", what, detail)

    def _init_models(self) -> None:
        if self._detector is not None and self._recognizer is not None:
            return

        candidates = [self.detector_path] + [p for p in self.detector_alternatives if p != self.detector_path]
        if not any(os.path.exists(p) for p in candidates):
            detail = f"YuNet detector ONNX not found: {', '.join(candidates)}"
            self._emit_fault("model_missing", detail)
            raise FileNotFoundError(detail)
        if not os.path.exists(self.recognizer_path):
            detail = f"SFace recognizer ONNX not found: {self.recognizer_path}"
            self._emit_fault("model_missing", detail)
            raise FileNotFoundError(detail)

        try:
            import cv2  # type: ignore
        except ImportError as exc:
            self._emit_fault("opencv_missing", str(exc))
            raise RuntimeError("OpenCV (cv2) is required for YuNet/SFace inference") from exc

        backend_id = cv2.dnn.DNN_BACKEND_DEFAULT
        target_id = cv2.dnn.DNN_TARGET_CPU
        if self.backend == "cuda" and hasattr(cv2.dnn, "DNN_BACKEND_CUDA"):
            try:
                if cv2.cuda.getCudaEnabledDeviceCount() > 0:
                    backend_id = cv2.dnn.DNN_BACKEND_CUDA
                    target_id = cv2.dnn.DNN_TARGET_CUDA
            except Exception:
                backend_id = cv2.dnn.DNN_BACKEND_DEFAULT
                target_id = cv2.dnn.DNN_TARGET_CPU

        # A YuNet file can load on an OpenCV build and still fail on its first detect(), so each
        # candidate must run one detection on a blank frame before it is used.
        rejected = []
        for path in candidates:
            if not os.path.exists(path):
                rejected.append(f"{os.path.basename(path)}: missing")
                continue
            try:
                det = cv2.FaceDetectorYN.create(path, "", (320, 320), score_threshold=self.det_score,
                                                nms_threshold=0.3, top_k=50, backend_id=backend_id,
                                                target_id=target_id)
                det.setInputSize((320, 240))
                det.detect(np.zeros((240, 320, 3), dtype=np.uint8))
            except cv2.error as exc:
                rejected.append(f"{os.path.basename(path)}: {str(exc).strip().splitlines()[-1][:120]}")
                continue
            self._detector, self.detector_used = det, path
            break
        if self._detector is None:
            detail = f"no YuNet detector runs on OpenCV {cv2.__version__}: {'; '.join(rejected)}"
            self._emit_fault("face_detector_unusable", detail)
            raise RuntimeError(detail)
        if rejected:
            logger.warning("face detector %s chosen on OpenCV %s; rejected: %s",
                           os.path.basename(self.detector_used), cv2.__version__, "; ".join(rejected))
        self._recognizer = cv2.FaceRecognizerSF.create(
            self.recognizer_path,
            "",
            backend_id=backend_id,
            target_id=target_id,
        )
        logger.info("Loaded YuNet (%s) + SFace models (backend=%s)", os.path.basename(self.detector_used), self.backend)

    def _extract_face_embedding(self, crop: np.ndarray) -> Optional[np.ndarray]:
        """Detect largest qualifying face in BGR crop and return L2-normalized 128-d embedding."""
        # Crops below DET_MIN_INPUT_PX make YuNet 2022mar raise on OpenCV 4.5.4; such a crop
        # cannot hold a face of FACE_MIN_PX anyway.
        min_side = max(self.det_min_input_px, self.face_min_px)
        if crop is None or crop.size == 0 or crop.shape[0] < min_side or crop.shape[1] < min_side:
            return None

        self._init_models()
        import cv2  # type: ignore

        ch, cw = crop.shape[:2]
        try:
            self._detector.setInputSize((cw, ch))
            _, faces = self._detector.detect(crop)
        except cv2.error as exc:
            # Report the first failure per run (later ones would repeat every frame); this crop
            # gets no face result rather than crashing p_vision.
            if not self._detect_fault_sent:
                self._detect_fault_sent = True
                self._emit_fault("face_detect_failed", f"crop {cw}x{ch}: {str(exc).strip()[:200]}")
            return None
        if faces is None or len(faces) == 0:
            return None

        best_face = None
        best_area = -1.0
        for row in faces:
            fw = float(row[2])
            fh = float(row[3])
            score = float(row[14])
            if score < self.det_score or fw < float(self.face_min_px):
                continue
            area = fw * fh
            if area > best_area:
                best_area = area
                best_face = row

        if best_face is None:
            return None

        try:
            aligned = self._recognizer.alignCrop(crop, best_face)
            feat = self._recognizer.feature(aligned)
        except cv2.error as exc:
            if not self._detect_fault_sent:
                self._detect_fault_sent = True
                self._emit_fault("face_embed_failed", f"crop {cw}x{ch}: {str(exc).strip()[:200]}")
            return None
        return l2_normalize(feat)

    def reset_state(self) -> None:
        """Reset per-visit face identity state (called when room becomes absent)."""
        self._active_count = 0
        self._tracks: List[Dict[str, Any]] = []
        self._announced: set = set()
        self._steady_checks = 0
        self._total_checks = 0
        self._unknown_checks = 0
        self._unknown_emitted = False
        self._last_check_ts = None

    def start(self) -> None:
        self._init_models()
        if self._source_spec is not None and self._frame_source is None and self._cv_cap is None:
            if hasattr(self._source_spec, "read"):
                self._frame_source = self._source_spec
            else:
                try:
                    from board.capture.frame_source import FrameSource  # type: ignore

                    if isinstance(self._source_spec, dict):
                        self._frame_source = FrameSource(**self._source_spec)
                    else:
                        self._frame_source = FrameSource(source=str(self._source_spec))
                    if hasattr(self._frame_source, "start"):
                        self._frame_source.start()
                except Exception:
                    import cv2  # type: ignore

                    src_val = (
                        self._source_spec.get("path", self._source_spec.get("device", 0))
                        if isinstance(self._source_spec, dict)
                        else self._source_spec
                    )
                    if src_val == "camera":
                        src_val = 0
                    self._cv_cap = cv2.VideoCapture(src_val)
        self._started = True

    def stop(self) -> None:
        if self._frame_source is not None and hasattr(self._frame_source, "stop"):
            try:
                self._frame_source.stop()
            except Exception as exc:
                logger.warning("Error stopping FrameSource: %s", exc)
        if self._cv_cap is not None:
            try:
                self._cv_cap.release()
            except Exception as exc:
                logger.warning("Error releasing VideoCapture: %s", exc)
        self._frame_source = None
        self._cv_cap = None
        self._started = False

    def step(self) -> None:
        if not self._started:
            self.start()
        frame = None
        ts = time.time()
        if self._frame_source is not None:
            res = self._frame_source.read()
            if isinstance(res, tuple) and len(res) == 2:
                first, second = res
                if isinstance(first, bool):
                    frame = second if first else None
                else:
                    frame, ts = first, float(second)
            else:
                frame = res
        elif self._cv_cap is not None:
            ok, frame_cap = self._cv_cap.read()
            frame = frame_cap if ok else None

        if frame is None:
            return

        if self._person_detector is not None:
            _, boxes = self._person_detector.process(frame, ts)
            zones = [self._person_detector.lookup_zone(b) for b in boxes]
        else:
            fh, fw = frame.shape[:2]
            boxes = [(0, 0, fw, fh)]
            zones = [None]
        self.process(frame, boxes, ts, person_zones=zones)

    def events(self) -> List[Dict[str, Any]]:
        evts = list(self._pending_events)
        self._pending_events.clear()
        return evts

    def process(
        self,
        frame: np.ndarray,
        person_boxes: List[Tuple[int, int, int, int]],
        ts: float,
        person_zones: Optional[List[Optional[str]]] = None,
    ) -> List[Dict[str, Any]]:
        """Run face recognition on upper-60% padded crops of person_boxes.

        Call it for empty rooms too: after FACE_ABSENT_RESET_S without a person the visit ends.
        A shorter gap is treated as a missed detection, so a visitor is not announced twice.
        """
        if not person_boxes:
            if self._absent_since is None:
                self._absent_since = float(ts)
            elif float(ts) - self._absent_since >= self.absent_reset_s:
                self.reset_state()
            return []
        if self._absent_since is not None and float(ts) - self._absent_since >= self.absent_reset_s:
            self.reset_state()
        self._absent_since = None

        count = len(person_boxes)
        new_person = count > self._active_count
        self._active_count = count
        if new_person:
            self._steady_checks = 0

        interval = self.face_recheck_s
        if self._steady_checks >= self.face_max_checks:
            interval *= 3.0  # nothing has changed for a while: look less often, never stop
        if not new_person and self._last_check_ts is not None:
            if (float(ts) - self._last_check_ts) < interval:
                return []
        self._last_check_ts = float(ts)

        frame_h, frame_w = frame.shape[:2]
        seen: List[Dict[str, Any]] = []  # one per person box, this check
        for idx, box in enumerate(person_boxes):
            item: Dict[str, Any] = {"box": tuple(box), "face": False, "entry": None, "score": 0.0,
                                    "zone": person_zones[idx] if person_zones and idx < len(person_zones) else None}
            cx, cy, cw, ch = compute_face_crop_box(box, frame_w, frame_h)
            if cw > 0 and ch > 0:
                emb = self._extract_face_embedding(frame[cy : cy + ch, cx : cx + cw])
                if emb is not None:
                    item["face"] = True
                    item["match"], item["score"] = match_embedding(emb, self.gallery, self.face_thresh)
            seen.append(item)

        # One enrolled person can be only one of the people in view: best score wins.
        taken: set = set()
        for item in sorted(seen, key=lambda i: -i["score"]):
            match = item.get("match")
            if match is not None and str(match["id"]) not in taken:
                taken.add(str(match["id"]))
                item["entry"] = match

        previous, tracks, changed = list(self._tracks), [], False
        stranger: Optional[Dict[str, Any]] = None
        for item in seen:
            old = _best_overlap(item["box"], previous)
            if old is not None:
                previous.remove(old)
            track = {"box": item["box"], "entry": None, "unknown": False, "misses": 0, "strikes": 0, "face_ts": float(ts)}
            if item["entry"] is not None:
                track["entry"] = item["entry"]
            elif not item["face"]:
                # Face not visible: keep what this box was, for a limited time.
                if old is not None and float(ts) - old["face_ts"] <= LABEL_HOLD_S:
                    track.update(entry=old["entry"], unknown=old["unknown"], misses=old["misses"],
                                 strikes=old["strikes"], face_ts=old["face_ts"])
            elif (old is not None and old["entry"] is not None and str(old["entry"]["id"]) not in taken
                  and old["misses"] + 1 < self.unknown_confirm_n):
                # One weak view of a person already recognised does not make them a stranger.
                track.update(entry=old["entry"], misses=old["misses"] + 1)
                taken.add(str(old["entry"]["id"]))
            elif item.get("match") is not None:
                # Above the threshold but that person is already another box (usually the same
                # face inside two overlapping boxes): not a stranger, and not named twice.
                pass
            else:
                track["unknown"] = True
                track["strikes"] = (old["strikes"] if old is not None else 0) + 1
                if stranger is None or item["score"] > stranger["score"]:
                    stranger = item
            if old is None or (old["entry"] is None) != (track["entry"] is None) or old["unknown"] != track["unknown"]:
                changed = True
            tracks.append(track)
        self._tracks = tracks
        self._steady_checks = 0 if changed else self._steady_checks + 1

        if not any(i["face"] for i in seen):
            return []
        self._total_checks += 1
        emitted: List[Dict[str, Any]] = []
        for item in seen:
            match = item["entry"]
            if match is None or str(match["id"]) in self._announced:
                continue
            self._announced.add(str(match["id"]))
            emitted.append(self._make_event("face_result", ts, {
                "label": str(match["role"]), "person_id": str(match["id"]), "name": str(match["name"]),
                "score": round(float(item["score"]), 4), "zone": item["zone"], "checks": self._total_checks}))

        # Strangers need UNKNOWN_CONFIRM_N checks in a row, and are announced once per visit.
        self._unknown_checks = self._unknown_checks + 1 if stranger is not None else 0
        if stranger is not None and self._unknown_checks >= self.unknown_confirm_n and not self._unknown_emitted:
            self._unknown_emitted = True
            emitted.append(self._make_event("face_result", ts, {
                "label": "unknown", "person_id": None, "name": None,
                "score": round(max(0.0, float(stranger["score"])), 4), "zone": stranger["zone"],
                "checks": self._unknown_checks}))
        self._pending_events.extend(emitted)
        return emitted

    def labels_for(self, person_boxes: List[Tuple[int, int, int, int]]) -> List[Optional[str]]:
        """Name, "unknown" or None (not established) for each box, from the latest face check."""
        left = list(self._tracks)
        out: List[Optional[str]] = []
        for box in person_boxes:
            track = _best_overlap(tuple(box), left)
            if track is None:
                out.append(None)
                continue
            left.remove(track)
            out.append(str(track["entry"]["name"]) if track["entry"] is not None
                       else ("unknown" if track["unknown"] and track["strikes"] >= UNKNOWN_LABEL_CHECKS else None))
        return out


def _load_vision_yaml(path: str) -> Dict[str, Any]:
    import yaml

    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Standalone YuNet + SFace FaceRecognizer runner")
    parser.add_argument("--config", default="config/vision.yaml", help="Path to vision.yaml")
    parser.add_argument("--enrolled", default="config/enrolled.yaml", help="Path to enrolled.yaml")
    parser.add_argument("--source", choices=["camera", "file", "shared"], default="file")
    parser.add_argument("--path", default=None, help="Image/video path (required for --source file)")
    parser.add_argument("--max-frames", type=int, default=10)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    cfg = _load_vision_yaml(args.config)
    cfg["enrolled_path"] = args.enrolled

    if args.source == "file":
        if not args.path:
            parser.error("--path is required with --source file")
        import cv2  # type: ignore

        rec = FaceRecognizer(cfg)
        rec.start()
        if args.path.lower().endswith((".jpg", ".jpeg", ".png", ".bmp")):
            frame = cv2.imread(args.path)
            if frame is None:
                raise FileNotFoundError(f"Could not read image: {args.path}")
            fh, fw = frame.shape[:2]
            evts = rec.process(frame, [(0, 0, fw, fh)], time.time())
            print(json.dumps({"events": evts}, indent=2))
        else:
            cap = cv2.VideoCapture(args.path)
            try:
                for _ in range(args.max_frames):
                    ok, frame = cap.read()
                    if not ok:
                        break
                    fh, fw = frame.shape[:2]
                    evts = rec.process(frame, [(0, 0, fw, fh)], time.time())
                    for evt in evts:
                        print(json.dumps(evt))
            finally:
                cap.release()
        rec.stop()
        return 0

    cfg["source"] = {"source": args.source, "path": args.path}
    rec = FaceRecognizer(cfg)
    rec.start()
    try:
        for _ in range(args.max_frames):
            t_start = time.monotonic()
            rec.step()
            for evt in rec.events():
                print(json.dumps(evt))
            rem = 0.2 - (time.monotonic() - t_start)
            if rem > 0:
                threading.Event().wait(rem)
    finally:
        rec.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
