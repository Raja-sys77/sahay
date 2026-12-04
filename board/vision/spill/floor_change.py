"""board/vision/spill/floor_change.py - Layer 1 Floor-Change Detector

Detects persistent floor changes inside calibrated non-excluded zones using:
1. Lab color-space conversion with per-frame floor-mask L-mean normalization.
2. Weighted |dL|, |da|, |db|, and Sobel texture gradient difference.
3. Morphological open (5 px) and close (9 px).
4. Person bounding-box masking (+15% margin).
5. Global lighting-shift guard (> GLOBAL_CHANGE_FRAC triggers reference refresh).
6. Connected-component floor-plane warping at 10 mm/px for physical area (cm^2).
7. IoU (> 0.3) blob tracking for temporal persistence (PERSIST_S).

Runs purely on NumPy when OpenCV (cv2) is unavailable, and accelerates via cv2
when installed on Jetson/server.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

from board.grounding.homography import PlanarHomography
from board.grounding.locate import Point2D, SpatialGroundingEngine, load_grounding_from_zones_config

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None  # type: ignore

logger = logging.getLogger("vision.spill.floor_change")


def _bgr_to_lab_numpy(bgr: np.ndarray) -> np.ndarray:
    """Convert uint8 BGR (H, W, 3) image to OpenCV-scaled CIE Lab float32 (H, W, 3).

    L is in [0, 255] (= 2.55 * L*), a and b are in [0, 255] (= a* + 128, b* + 128).
    """
    rgb = bgr[..., ::-1].astype(np.float32) / 255.0
    # sRGB to linear RGB
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    # Linear RGB to XYZ (D65)
    r = linear[..., 0]
    g = linear[..., 1]
    b = linear[..., 2]
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = (0.2126729 * r + 0.7151522 * g + 0.0721750 * b) / 1.00000
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883

    eps = 0.008856
    kappa = 7.787
    offset = 16.0 / 116.0
    fx = np.where(x > eps, np.cbrt(np.maximum(x, 0.0)), kappa * x + offset)
    fy = np.where(y > eps, np.cbrt(np.maximum(y, 0.0)), kappa * y + offset)
    fz = np.where(z > eps, np.cbrt(np.maximum(z, 0.0)), kappa * z + offset)

    l_star = 116.0 * fy - 16.0
    a_star = 500.0 * (fx - fy)
    b_star = 200.0 * (fy - fz)

    lab = np.empty_like(rgb, dtype=np.float32)
    lab[..., 0] = np.clip(l_star * 2.55, 0.0, 255.0)
    lab[..., 1] = np.clip(a_star + 128.0, 0.0, 255.0)
    lab[..., 2] = np.clip(b_star + 128.0, 0.0, 255.0)
    return lab


def bgr_to_lab(bgr: np.ndarray) -> np.ndarray:
    """Convert BGR uint8 image to float32 Lab (L in [0, 255], a/b in [0, 255])."""
    if cv2 is not None:
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2Lab).astype(np.float32)
    return _bgr_to_lab_numpy(bgr)


def sobel_grad_mag(gray: np.ndarray) -> np.ndarray:
    """Compute normalized 3x3 Sobel gradient magnitude on a 2D float32 image."""
    if cv2 is not None:
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3) / 4.0
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3) / 4.0
        return np.hypot(gx, gy)

    padded = np.pad(gray.astype(np.float32), 1, mode="edge")
    gx = (
        -padded[:-2, :-2]
        + padded[:-2, 2:]
        - 2.0 * padded[1:-1, :-2]
        + 2.0 * padded[1:-1, 2:]
        - padded[2:, :-2]
        + padded[2:, 2:]
    ) / 4.0
    gy = (
        -padded[:-2, :-2]
        - 2.0 * padded[:-2, 1:-1]
        - padded[:-2, 2:]
        + padded[2:, :-2]
        + 2.0 * padded[2:, 1:-1]
        + padded[2:, 2:]
    ) / 4.0
    return np.hypot(gx, gy)


def _box_morph_numpy(mask: np.ndarray, ksize: int, mode: str) -> np.ndarray:
    """O(H*W) binary morphological erosion or dilation with a ksize x ksize square kernel."""
    if ksize <= 1:
        return mask.astype(bool)
    r = ksize // 2
    h, w = mask.shape
    pad_val = True if mode == "erode" else False
    padded = np.pad(mask.astype(np.int32), r, mode="constant", constant_values=int(pad_val))
    # Integral image with leading zero row/col
    integ = np.zeros((padded.shape[0] + 1, padded.shape[1] + 1), dtype=np.int32)
    integ[1:, 1:] = np.cumsum(np.cumsum(padded, axis=0), axis=1)
    k = 2 * r + 1
    win_sum = (
        integ[k : k + h, k : k + w]
        - integ[:h, k : k + w]
        - integ[k : k + h, :w]
        + integ[:h, :w]
    )
    if mode == "erode":
        return win_sum == (k * k)
    return win_sum > 0


def morph_open_close(mask: np.ndarray, open_k: int = 5, close_k: int = 9) -> np.ndarray:
    """Apply morphological open (open_k) followed by close (close_k)."""
    if cv2 is not None:
        m = mask.astype(np.uint8) * 255
        if open_k > 1:
            k_open = np.ones((open_k, open_k), dtype=np.uint8)
            m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k_open)
        if close_k > 1:
            k_close = np.ones((close_k, close_k), dtype=np.uint8)
            m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, k_close)
        return m > 0

    m_bool = mask.astype(bool)
    if open_k > 1:
        m_bool = _box_morph_numpy(m_bool, open_k, "erode")
        m_bool = _box_morph_numpy(m_bool, open_k, "dilate")
    if close_k > 1:
        m_bool = _box_morph_numpy(m_bool, close_k, "dilate")
        m_bool = _box_morph_numpy(m_bool, close_k, "erode")
    return m_bool


def _connected_components_numpy(
    mask: np.ndarray,
) -> Tuple[int, np.ndarray, List[Tuple[int, int, int, int, int]]]:
    """Run-length union-find 8-connected components for binary masks in pure Python/NumPy.

    Returns (num_labels_incl_bg, labels_array, stats_list[(x, y, w, h, area)]).
    Index 0 in stats_list is the background entry.
    """
    h, w = mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    if not np.any(mask):
        return 1, labels, [(0, 0, w, h, 0)]

    # Extract horizontal runs per row
    runs_per_row: List[List[Tuple[int, int, int]]] = []  # (c0, c1_incl, run_id)
    run_parents: List[int] = []
    run_boxes: List[List[int]] = []  # [min_x, min_y, max_x, max_y, area]

    def _find(x: int) -> int:
        while run_parents[x] != x:
            run_parents[x] = run_parents[run_parents[x]]
            x = run_parents[x]
        return x

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            if ra > rb:
                ra, rb = rb, ra
            run_parents[rb] = ra

    active_rows = np.nonzero(np.any(mask, axis=1))[0]
    row_to_runs: Dict[int, List[Tuple[int, int, int]]] = {}

    for r in active_rows:
        row = mask[r]
        # Find transitions in padded row
        padded = np.concatenate(([False], row, [False]))
        diffs = np.diff(padded.astype(np.int8))
        starts = np.nonzero(diffs == 1)[0]
        ends = np.nonzero(diffs == -1)[0] - 1
        cur_runs: List[Tuple[int, int, int]] = []
        prev_runs = row_to_runs.get(int(r) - 1, [])
        p_idx = 0
        for s, e in zip(starts, ends):
            s_i, e_i = int(s), int(e)
            rid = len(run_parents)
            run_parents.append(rid)
            run_boxes.append([s_i, int(r), e_i, int(r), e_i - s_i + 1])
            cur_runs.append((s_i, e_i, rid))
            # Check 8-connectivity overlap with previous row runs: [ps-1, pe+1]
            while p_idx < len(prev_runs) and prev_runs[p_idx][1] < s_i - 1:
                p_idx += 1
            j = p_idx
            while j < len(prev_runs) and prev_runs[j][0] <= e_i + 1:
                _union(rid, prev_runs[j][2])
                j += 1
        row_to_runs[int(r)] = cur_runs

    # Compress roots and assign dense component IDs
    root_to_cid: Dict[int, int] = {}
    stats: List[Tuple[int, int, int, int, int]] = [(0, 0, w, h, 0)]
    merged_boxes: Dict[int, List[int]] = {}

    for rid in range(len(run_parents)):
        root = _find(rid)
        if root not in root_to_cid:
            cid = len(stats)
            root_to_cid[root] = cid
            merged_boxes[cid] = list(run_boxes[rid])
            stats.append((0, 0, 0, 0, 0))
        else:
            cid = root_to_cid[root]
            bx = merged_boxes[cid]
            rb = run_boxes[rid]
            if rb[0] < bx[0]:
                bx[0] = rb[0]
            if rb[1] < bx[1]:
                bx[1] = rb[1]
            if rb[2] > bx[2]:
                bx[2] = rb[2]
            if rb[3] > bx[3]:
                bx[3] = rb[3]
            bx[4] += rb[4]

    for cid, bx in merged_boxes.items():
        stats[cid] = (bx[0], bx[1], bx[2] - bx[0] + 1, bx[3] - bx[1] + 1, bx[4])

    for r, cur_runs in row_to_runs.items():
        for s_i, e_i, rid in cur_runs:
            cid = root_to_cid[_find(rid)]
            labels[r, s_i : e_i + 1] = cid

    return len(stats), labels, stats


def connected_components(
    mask: np.ndarray,
) -> Tuple[int, np.ndarray, List[Tuple[int, int, int, int, int]]]:
    """Find 8-connected components in binary mask.

    Returns (num_labels, label_map, stats[(x, y, w, h, area_px)]).
    """
    if cv2 is not None:
        num, labels, stats_cv, _ = cv2.connectedComponentsWithStats(
            mask.astype(np.uint8), connectivity=8
        )
        stats = [
            (int(s[0]), int(s[1]), int(s[2]), int(s[3]), int(s[4])) for s in stats_cv
        ]
        return int(num), labels, stats
    return _connected_components_numpy(mask.astype(bool))


def resize_rgb_crop(rgb: np.ndarray, target_size: int = 128) -> np.ndarray:
    """Resize RGB uint8 crop to (target_size, target_size, 3)."""
    if rgb.shape[0] == target_size and rgb.shape[1] == target_size:
        return rgb
    if cv2 is not None:
        return cv2.resize(rgb, (target_size, target_size), interpolation=cv2.INTER_LINEAR)

    # Pure-NumPy bilinear resize
    src_h, src_w = rgb.shape[:2]
    y_coords = np.linspace(0, max(0, src_h - 1), target_size, dtype=np.float32)
    x_coords = np.linspace(0, max(0, src_w - 1), target_size, dtype=np.float32)
    y0 = np.floor(y_coords).astype(np.int32)
    x0 = np.floor(x_coords).astype(np.int32)
    y1 = np.minimum(y0 + 1, src_h - 1)
    x1 = np.minimum(x0 + 1, src_w - 1)
    wy = (y_coords - y0)[:, None, None]
    wx = (x_coords - x0)[None, :, None]

    top = (1.0 - wx) * rgb[y0[:, None], x0[None, :]] + wx * rgb[y0[:, None], x1[None, :]]
    bot = (1.0 - wx) * rgb[y1[:, None], x0[None, :]] + wx * rgb[y1[:, None], x1[None, :]]
    out = (1.0 - wy) * top + wy * bot
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def bbox_iou(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> float:
    """Compute IoU between two (x, y, w, h) bounding boxes."""
    ax0, ay0, aw, ah = a
    bx0, by0, bw, bh = b
    ax1, ay1 = ax0 + aw, ay0 + ah
    bx1, by1 = bx0 + bw, by0 + bh

    ix0 = max(ax0, bx0)
    iy0 = max(ay0, by0)
    ix1 = min(ax1, bx1)
    iy1 = min(ay1, by1)
    iw = max(0, ix1 - ix0)
    ih = max(0, iy1 - iy0)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    union = aw * ah + bw * bh - inter
    return float(inter) / float(max(1, union))


@dataclass
class SpillCandidate:
    hazard_id: str
    bbox: Tuple[int, int, int, int]
    area_cm2: float
    persist_s: float
    zone: Optional[str]
    centroid_floor_mm: Optional[Tuple[float, float]]
    crop_rgb: np.ndarray


@dataclass
class _TrackedBlob:
    hazard_id: str
    bbox: Tuple[int, int, int, int]
    first_seen_ts: float
    last_seen_ts: float
    area_cm2: float
    zone: Optional[str]
    centroid_floor_mm: Optional[Tuple[float, float]]


def _coerce_floor_change_cfg(cfg: Any) -> Tuple[Dict[str, Any], Optional[Any]]:
    """Normalize dict, YAML path, SpillConfig, or AllConfigs into (spill_dict, inferred_zones)."""
    if cfg is None:
        return {}, None
    if isinstance(cfg, str):
        import yaml

        with open(cfg, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return (data if isinstance(data, dict) else {}), None
    if isinstance(cfg, dict):
        if "spill" in cfg and "SPILL_FPS" not in cfg:
            spill_d, zones = _coerce_floor_change_cfg(cfg["spill"])
            if "AREA_MIN" in cfg and "AREA_MIN" not in spill_d:
                spill_d["AREA_MIN"] = cfg["AREA_MIN"]
            if zones is None and "zones" in cfg:
                zones = cfg["zones"]
            return spill_d, zones
        return dict(cfg), None

    inferred_zones: Optional[Any] = getattr(cfg, "zones", None) if hasattr(cfg, "spill") else None
    policy_obj = getattr(cfg, "policy", None) if hasattr(cfg, "spill") else None
    spill_obj = getattr(cfg, "spill", cfg)

    if isinstance(spill_obj, dict):
        out = dict(spill_obj)
    else:
        out = {}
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
                        cls_d[ckey] = list(val) if ckey == "classes" else val
                out["classifier"] = cls_d

    if "AREA_MIN" not in out and policy_obj is not None:
        thresholds = getattr(policy_obj, "thresholds", None)
        if thresholds is not None and hasattr(thresholds, "AREA_MIN"):
            out["AREA_MIN"] = float(getattr(thresholds, "AREA_MIN"))

    return out, inferred_zones


class FloorChangeDetector:
    """Layer 1 floor-change detector with Lab normalization, Sobel texture, and IoU tracking."""

    def __init__(
        self,
        cfg: Optional[Any] = None,
        zones_cfg: Optional[Any] = None,
        input_format: str = "bgr",
    ):
        cfg_dict, inferred_zones = _coerce_floor_change_cfg(cfg)
        if zones_cfg is None and inferred_zones is not None:
            zones_cfg = inferred_zones

        self.ref_frames: int = max(1, int(cfg_dict.get("REF_FRAMES", 30)))
        self.ref_refresh_s: float = float(cfg_dict.get("REF_REFRESH_S", 120.0))
        self.diff_t: float = float(cfg_dict.get("DIFF_T", 18.0))
        self.w_l: float = float(cfg_dict.get("W_L", 1.0))
        self.w_ab: float = float(cfg_dict.get("W_AB", 1.5))
        self.w_grad: float = float(cfg_dict.get("W_GRAD", 1.0))
        self.global_change_frac: float = float(cfg_dict.get("GLOBAL_CHANGE_FRAC", 0.35))
        self.persist_s: float = float(cfg_dict.get("PERSIST_S", 3.0))
        self.person_mask_expand: float = float(cfg_dict.get("PERSON_MASK_EXPAND", 0.15))
        self.area_min: float = float(cfg_dict.get("AREA_MIN", 100.0))
        cls_cfg = cfg_dict.get("classifier", {})
        if isinstance(cls_cfg, dict):
            crop_sz = cls_cfg.get("input", 128)
        else:
            crop_sz = getattr(cls_cfg, "input", 128)
        self.crop_size: int = int(crop_sz)
        self.mm_per_px: float = float(cfg_dict.get("MM_PER_PX", 10.0))
        self.iou_thresh: float = float(cfg_dict.get("BLOB_IOU_THRESH", 0.3))
        self.input_format: str = input_format.lower()

        self.grounding: Optional[SpatialGroundingEngine] = None
        if zones_cfg is not None:
            self.grounding = load_grounding_from_zones_config(zones_cfg)

        self._floor_mask: Optional[np.ndarray] = None
        self._floor_mask_shape: Optional[Tuple[int, int]] = None

        self._ref_buffer: List[np.ndarray] = []
        self._ref_frame_bgr: Optional[np.ndarray] = None
        self._ref_lab_norm: Optional[np.ndarray] = None
        self._ref_grad: Optional[np.ndarray] = None
        self._ref_l_mean: float = 0.0
        self._ref_ts: float = 0.0
        self.refresh_scheduled: bool = False

        self._tracked: Dict[str, _TrackedBlob] = {}
        self._hazard_seq: int = 0
        self.last_global_change_frac: float = 0.0
        # Last difference map and cleaned mask, shown by tools/tune_spill.py
        self.last_delta: Optional[np.ndarray] = None
        self.last_mask: Optional[np.ndarray] = None

    def _to_bgr(self, frame: np.ndarray) -> np.ndarray:
        if self.input_format == "rgb":
            return frame[..., ::-1]
        return frame

    def _build_floor_mask(self, h: int, w: int) -> np.ndarray:
        if (
            self._floor_mask is not None
            and self._floor_mask_shape == (h, w)
        ):
            return self._floor_mask

        if (
            self.grounding is None
            or self.grounding.homography is None
            or not self.grounding.named_zones
        ):
            mask = np.ones((h, w), dtype=bool)
            self._floor_mask = mask
            self._floor_mask_shape = (h, w)
            return mask

        yy, xx = np.mgrid[0:h, 0:w]
        uv = np.column_stack([xx.ravel().astype(np.float64), yy.ravel().astype(np.float64)])
        flr = self.grounding.homography.pixels_to_floor_batch(uv)
        fx = flr[:, 0]
        fy = flr[:, 1]

        def _points_in_poly_vec(poly: List[List[float]]) -> np.ndarray:
            n = len(poly)
            if n < 3:
                return np.zeros(len(fx), dtype=bool)
            inside = np.zeros(len(fx), dtype=bool)
            p1x, p1y = poly[0]
            for i in range(n + 1):
                p2x, p2y = poly[i % n]
                cond_y = (fy > min(p1y, p2y)) & (fy <= max(p1y, p2y)) & (fx <= max(p1x, p2x))
                if p1y != p2y:
                    xinters = (fy - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
                    cross = cond_y & ((p1x == p2x) | (fx <= xinters))
                else:
                    cross = cond_y & (p1x == p2x)
                inside ^= cross
                p1x, p1y = p2x, p2y
            return inside

        included = np.zeros(len(fx), dtype=bool)
        for z_data in self.grounding.named_zones.values():
            included |= _points_in_poly_vec(z_data.get("polygon", []))

        for ex in self.grounding.exclusion_zones:
            included &= ~_points_in_poly_vec(ex.polygon)

        mask = included.reshape((h, w))
        if not np.any(mask):
            logger.warning("Floor mask from zones.yaml is empty for %dx%d; using full frame", w, h)
            mask = np.ones((h, w), dtype=bool)

        self._floor_mask = mask
        self._floor_mask_shape = (h, w)
        return mask

    def _prepare_normalized_lab(
        self, frame_bgr: np.ndarray, floor_mask: np.ndarray
    ) -> Tuple[np.ndarray, np.ndarray, float]:
        lab = bgr_to_lab(frame_bgr)
        l_chan = lab[..., 0]
        l_mean = float(np.mean(l_chan[floor_mask])) if np.any(floor_mask) else float(np.mean(l_chan))
        lab_norm = lab.copy()
        lab_norm[..., 0] = l_chan - l_mean
        grad = sobel_grad_mag(lab_norm[..., 0])
        return lab_norm, grad, l_mean

    def set_reference(self, frame: np.ndarray, ts: float = 0.0) -> None:
        """Explicitly set the baseline empty-floor reference frame."""
        bgr = self._to_bgr(frame)
        h, w = bgr.shape[:2]
        floor_mask = self._build_floor_mask(h, w)
        self._ref_frame_bgr = bgr.copy()
        self._ref_lab_norm, self._ref_grad, self._ref_l_mean = self._prepare_normalized_lab(
            bgr, floor_mask
        )
        self._ref_ts = float(ts)
        self._ref_buffer.clear()
        self.refresh_scheduled = False

    def has_reference(self) -> bool:
        return self._ref_lab_norm is not None

    def _maybe_collect_reference(
        self,
        bgr: np.ndarray,
        floor_mask: np.ndarray,
        person_boxes: List[Tuple[int, int, int, int]],
        ts: float,
    ) -> bool:
        """Collect reference frames when empty. Returns True once reference is ready."""
        if person_boxes:
            return self._ref_lab_norm is not None

        if self._ref_lab_norm is None:
            if self._ref_buffer:
                prev = self._ref_buffer[-1].astype(np.float32)
                cur = bgr.astype(np.float32)
                mean_diff = float(np.mean(np.abs(cur[floor_mask] - prev[floor_mask])))
                if mean_diff > self.diff_t:
                    self._ref_buffer.clear()
            self._ref_buffer.append(bgr.copy())
            if len(self._ref_buffer) >= self.ref_frames:
                median_bgr = np.median(np.stack(self._ref_buffer, axis=0), axis=0).astype(
                    np.uint8
                )
                self.set_reference(median_bgr, ts=ts)
            return self._ref_lab_norm is not None

        # Periodic or scheduled reference refresh when room empty & no active hazard
        due_periodic = (ts - self._ref_ts) >= self.ref_refresh_s
        if (self.refresh_scheduled or due_periodic) and not self._tracked:
            lab_now = bgr_to_lab(bgr)
            l_mean_now = float(np.mean(lab_now[..., 0][floor_mask]))
            brightness_stable = abs(l_mean_now - self._ref_l_mean) < (self.diff_t * 0.5)
            if self.refresh_scheduled or brightness_stable:
                if self._ref_buffer:
                    prev = self._ref_buffer[-1].astype(np.float32)
                    mean_diff = float(
                        np.mean(np.abs(bgr.astype(np.float32)[floor_mask] - prev[floor_mask]))
                    )
                    if mean_diff > self.diff_t:
                        self._ref_buffer.clear()
                self._ref_buffer.append(bgr.copy())
                target_n = self.ref_frames if due_periodic else min(self.ref_frames, 5)
                if len(self._ref_buffer) >= max(1, target_n):
                    median_bgr = np.median(
                        np.stack(self._ref_buffer, axis=0), axis=0
                    ).astype(np.uint8)
                    self.set_reference(median_bgr, ts=ts)

        return True

    def _mask_person_boxes(
        self,
        h: int,
        w: int,
        person_boxes: List[Tuple[int, int, int, int]],
    ) -> np.ndarray:
        keep = np.ones((h, w), dtype=bool)
        for box in person_boxes:
            x, y, bw, bh = [int(v) for v in box]
            dx = int(round(bw * self.person_mask_expand))
            dy = int(round(bh * self.person_mask_expand))
            x0 = max(0, x - dx)
            y0 = max(0, y - dy)
            x1 = min(w, x + bw + dx)
            y1 = min(h, y + bh + dy)
            if x1 > x0 and y1 > y0:
                keep[y0:y1, x0:x1] = False
        return keep

    def _compute_area_cm2(
        self,
        comp_mask: np.ndarray,
        bbox: Tuple[int, int, int, int],
        area_px: int,
    ) -> float:
        if self.grounding is not None and self.grounding.homography is not None:
            return self.grounding.homography.blob_area_cm2(
                comp_mask, bbox, mm_per_px=self.mm_per_px
            )
        return round(float(area_px) * ((self.mm_per_px * self.mm_per_px) / 100.0), 2)

    def _extract_crop_rgb(self, bgr: np.ndarray, bbox: Tuple[int, int, int, int]) -> np.ndarray:
        h, w = bgr.shape[:2]
        bx, by, bw, bh = bbox
        pad_x = max(4, int(round(bw * 0.2)))
        pad_y = max(4, int(round(bh * 0.2)))
        x0 = max(0, bx - pad_x)
        y0 = max(0, by - pad_y)
        x1 = min(w, bx + bw + pad_x)
        y1 = min(h, by + bh + pad_y)
        crop_bgr = bgr[y0:y1, x0:x1]
        if crop_bgr.size == 0:
            return np.zeros((self.crop_size, self.crop_size, 3), dtype=np.uint8)
        crop_rgb = crop_bgr[..., ::-1]
        return resize_rgb_crop(crop_rgb, self.crop_size)

    def update(
        self,
        frame: np.ndarray,
        person_boxes: Optional[List[Tuple[int, int, int, int]]] = None,
        ts: float = 0.0,
    ) -> Tuple[List[SpillCandidate], List[str]]:
        """Process one frame and return (ready_candidates, gone_hazard_ids)."""
        boxes = person_boxes or []
        bgr = self._to_bgr(frame)
        h, w = bgr.shape[:2]
        floor_mask = self._build_floor_mask(h, w)

        if not self._maybe_collect_reference(bgr, floor_mask, boxes, ts):
            self.last_global_change_frac = 0.0
            return [], []

        assert self._ref_lab_norm is not None and self._ref_grad is not None
        lab_norm, grad, _ = self._prepare_normalized_lab(bgr, floor_mask)

        dl = np.abs(lab_norm[..., 0] - self._ref_lab_norm[..., 0])
        da = np.abs(lab_norm[..., 1] - self._ref_lab_norm[..., 1])
        db = np.abs(lab_norm[..., 2] - self._ref_lab_norm[..., 2])
        dgrad = np.abs(grad - self._ref_grad)

        delta = self.w_l * dl + self.w_ab * (da + db) + self.w_grad * dgrad

        non_person = self._mask_person_boxes(h, w, boxes)
        eval_mask = floor_mask & non_person
        raw_changed = (delta > self.diff_t) & eval_mask
        self.last_delta = delta
        self.last_mask = None

        denom = max(1, int(np.sum(eval_mask)))
        changed_frac = float(np.sum(raw_changed)) / float(denom)
        self.last_global_change_frac = changed_frac

        if changed_frac > self.global_change_frac:
            logger.info(
                "Global change guard triggered (frac=%.3f > %.3f); scheduling reference refresh",
                changed_frac,
                self.global_change_frac,
            )
            self.refresh_scheduled = True
            self._ref_buffer.clear()
            gone_ids = list(self._tracked.keys())
            self._tracked.clear()
            return [], gone_ids

        clean_mask = morph_open_close(raw_changed, open_k=5, close_k=9) & eval_mask
        self.last_mask = clean_mask

        num_labels, labels, stats = connected_components(clean_mask)

        detections: List[
            Tuple[Tuple[int, int, int, int], float, Optional[str], Optional[Tuple[float, float]]]
        ] = []
        for cid in range(1, num_labels):
            bx, by, bw, bh, area_px = stats[cid]
            if area_px < 16 or bw <= 0 or bh <= 0:
                continue
            comp_mask = labels == cid
            cx = bx + bw * 0.5
            cy = by + bh * 0.5

            zone: Optional[str] = None
            centroid_floor: Optional[Tuple[float, float]] = None
            if self.grounding is not None:
                loc = self.grounding.locate_pixel(cx, cy)
                if loc["excluded"]:
                    continue
                zone = loc["zone"]
                fpt: Optional[Point2D] = loc["floor_pt"]
                if fpt is not None:
                    centroid_floor = (fpt.x, fpt.y)

            area_cm2 = self._compute_area_cm2(comp_mask, (bx, by, bw, bh), area_px)
            if area_cm2 < self.area_min:
                continue

            detections.append(((bx, by, bw, bh), area_cm2, zone, centroid_floor))

        # Match detections to tracked blobs via IoU > 0.3
        matched_prev: set[str] = set()
        next_tracked: Dict[str, _TrackedBlob] = {}
        ready_candidates: List[SpillCandidate] = []

        for bbox, area_cm2, zone, centroid_floor in detections:
            best_id: Optional[str] = None
            best_iou = self.iou_thresh
            for hid, prev in self._tracked.items():
                if hid in matched_prev:
                    continue
                iou = bbox_iou(bbox, prev.bbox)
                if iou > best_iou:
                    best_iou = iou
                    best_id = hid

            if best_id is not None:
                matched_prev.add(best_id)
                prev_blob = self._tracked[best_id]
                first_ts = prev_blob.first_seen_ts
                hid = best_id
            else:
                self._hazard_seq += 1
                hid = f"hz_{self._hazard_seq:04d}"
                first_ts = ts

            persist_s = max(0.0, float(ts - first_ts))
            blob = _TrackedBlob(
                hazard_id=hid,
                bbox=bbox,
                first_seen_ts=first_ts,
                last_seen_ts=ts,
                area_cm2=area_cm2,
                zone=zone,
                centroid_floor_mm=centroid_floor,
            )
            next_tracked[hid] = blob

            if persist_s >= self.persist_s:
                crop_rgb = self._extract_crop_rgb(bgr, bbox)
                ready_candidates.append(
                    SpillCandidate(
                        hazard_id=hid,
                        bbox=bbox,
                        area_cm2=area_cm2,
                        persist_s=round(persist_s, 3),
                        zone=zone,
                        centroid_floor_mm=centroid_floor,
                        crop_rgb=crop_rgb,
                    )
                )

        gone_ids = [hid for hid in self._tracked if hid not in matched_prev]
        self._tracked = next_tracked
        return ready_candidates, gone_ids
