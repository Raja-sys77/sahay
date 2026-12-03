"""board/vision/person.py - YOLOX-Nano Person Detection Pipeline (W2)

Implements Stage 3 Section 12.2 & 18.3:
- Letterbox resize 640x480 BGR -> 416x416 (pad value 114), HWC->CHW float32 (0-255 BGR)
- Dual backend: TensorRT FP16 .engine on Jetson, ONNXRuntime .onnx fallback
- Real YOLOX grid decode (strides 8, 16, 32 -> 3549 anchors; auto-detects raw vs decoded)
- Class 0 (person) score = objectness * cls0 >= PERSON_CONF, NMS IoU <= PERSON_NMS
- Un-letterbox to 640x480 [x, y, w, h]
- 5-frame median count smoothing (COUNT_MEDIAN_N) & T_ABSENT absence timer
- Foot-point (x + w/2, y + h) homography -> floor mm -> zone lookup via board/grounding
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


def _resize_bilinear_numpy(img: np.ndarray, new_w: int, new_h: int) -> np.ndarray:
    """Pure-NumPy bilinear resize fallback when OpenCV is unavailable."""
    src_h, src_w = img.shape[:2]
    if src_h == new_h and src_w == new_w:
        return img.copy()
    x_idx = (np.arange(new_w, dtype=np.float32) + 0.5) * (src_w / new_w) - 0.5
    y_idx = (np.arange(new_h, dtype=np.float32) + 0.5) * (src_h / new_h) - 0.5
    x_idx = np.clip(x_idx, 0.0, max(0, src_w - 1))
    y_idx = np.clip(y_idx, 0.0, max(0, src_h - 1))

    x0 = np.floor(x_idx).astype(np.int32)
    y0 = np.floor(y_idx).astype(np.int32)
    x1 = np.minimum(x0 + 1, src_w - 1)
    y1 = np.minimum(y0 + 1, src_h - 1)

    wx = (x_idx - x0).reshape(1, new_w, 1)
    wy = (y_idx - y0).reshape(new_h, 1, 1)

    p00 = img[y0[:, None], x0[None, :]].astype(np.float32)
    p01 = img[y0[:, None], x1[None, :]].astype(np.float32)
    p10 = img[y1[:, None], x0[None, :]].astype(np.float32)
    p11 = img[y1[:, None], x1[None, :]].astype(np.float32)

    out = (
        p00 * (1.0 - wx) * (1.0 - wy)
        + p01 * wx * (1.0 - wy)
        + p10 * (1.0 - wx) * wy
        + p11 * wx * wy
    )
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def letterbox_bgr(
    frame: np.ndarray,
    input_size: Tuple[int, int] = (416, 416),
    pad_value: int = 114,
) -> Tuple[np.ndarray, float]:
    """Resize keeping aspect ratio, pad bottom/right with 114, convert HWC BGR -> NCHW float32."""
    if frame is None or frame.ndim != 3 or frame.shape[2] != 3:
        raise ValueError(f"Expected HxWx3 BGR frame, got shape {None if frame is None else frame.shape}")

    src_h, src_w = frame.shape[:2]
    target_w, target_h = int(input_size[0]), int(input_size[1])
    scale = min(target_w / float(src_w), target_h / float(src_h))
    new_w = max(1, int(round(src_w * scale)))
    new_h = max(1, int(round(src_h * scale)))

    try:
        import cv2  # type: ignore

        resized = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    except ImportError:
        resized = _resize_bilinear_numpy(frame, new_w, new_h)

    canvas = np.full((target_h, target_w, 3), int(pad_value), dtype=np.uint8)
    canvas[:new_h, :new_w, :] = resized
    chw = np.ascontiguousarray(canvas.transpose(2, 0, 1), dtype=np.float32)
    return chw[None, ...], float(scale)


def _build_yolox_grids_and_strides(
    input_size: Tuple[int, int] = (416, 416),
    strides: Sequence[int] = (8, 16, 32),
) -> Tuple[np.ndarray, np.ndarray]:
    """Generate YOLOX anchor grid offsets (N, 2) and strides (N,) across feature pyramid levels."""
    in_w, in_h = int(input_size[0]), int(input_size[1])
    grids: List[np.ndarray] = []
    stride_vecs: List[np.ndarray] = []
    for stride in strides:
        gw = in_w // int(stride)
        gh = in_h // int(stride)
        yv, xv = np.meshgrid(np.arange(gh), np.arange(gw), indexing="ij")
        grid = np.stack((xv, yv), axis=2).reshape(-1, 2).astype(np.float32)
        grids.append(grid)
        stride_vecs.append(np.full((grid.shape[0],), float(stride), dtype=np.float32))
    return np.concatenate(grids, axis=0), np.concatenate(stride_vecs, axis=0)


def decode_yolox_outputs(
    outputs: np.ndarray,
    input_size: Tuple[int, int] = (416, 416),
    strides: Sequence[int] = (8, 16, 32),
    decode_mode: str = "auto",
) -> Tuple[np.ndarray, np.ndarray]:
    """Decode YOLOX head output (1, 3549, 85) or (3549, 85) into (boxes_xywh, person_scores).

    Returns:
        boxes_xywh: float32 array (N, 4) in letterboxed input pixel space [x, y, w, h].
        person_scores: float32 array (N,) = objectness * class0_prob.
    """
    arr = np.asarray(outputs, dtype=np.float32)
    if arr.ndim == 3:
        if arr.shape[0] != 1:
            arr = arr[0]
        else:
            arr = arr.squeeze(0)
    if arr.ndim != 2 or arr.shape[1] < 6:
        raise ValueError(f"Expected YOLOX output shape (N, >=6), got {arr.shape}")

    if decode_mode not in {"auto", "raw", "decoded"}:
        raise ValueError(f"Unsupported decode_mode: {decode_mode}")

    is_raw = decode_mode == "raw"
    if decode_mode == "auto":
        max_xy = float(np.max(np.abs(arr[:, :2]))) if arr.shape[0] > 0 else 0.0
        max_wh = float(np.max(arr[:, 2:4])) if arr.shape[0] > 0 else 0.0
        is_raw = (max_xy <= 10.0) and (max_wh <= 15.0)

    if is_raw:
        grids, stride_vec = _build_yolox_grids_and_strides(input_size=input_size, strides=strides)
        if grids.shape[0] != arr.shape[0]:
            raise ValueError(
                f"Anchor count mismatch: YOLOX output has {arr.shape[0]} rows, "
                f"expected {grids.shape[0]} for input_size={input_size}, strides={strides}"
            )
        cx = (arr[:, 0] + grids[:, 0]) * stride_vec
        cy = (arr[:, 1] + grids[:, 1]) * stride_vec
        bw = np.exp(np.clip(arr[:, 2], -20.0, 20.0)) * stride_vec
        bh = np.exp(np.clip(arr[:, 3], -20.0, 20.0)) * stride_vec
    else:
        cx = arr[:, 0]
        cy = arr[:, 1]
        bw = arr[:, 2]
        bh = arr[:, 3]

    x1 = cx - bw * 0.5
    y1 = cy - bh * 0.5
    boxes_xywh = np.stack((x1, y1, bw, bh), axis=1).astype(np.float32)
    person_scores = (arr[:, 4] * arr[:, 5]).astype(np.float32)
    return boxes_xywh, person_scores


def nms_boxes_xywh(
    boxes_xywh: np.ndarray,
    scores: np.ndarray,
    iou_thresh: float,
    score_thresh: float = 0.0,
) -> List[int]:
    """Run Non-Maximum Suppression on [x, y, w, h] boxes using cv2.dnn.NMSBoxes or pure NumPy."""
    if len(boxes_xywh) == 0:
        return []

    boxes_arr = np.asarray(boxes_xywh, dtype=np.float32)
    scores_arr = np.asarray(scores, dtype=np.float32)
    valid_mask = scores_arr >= float(score_thresh)
    if not np.any(valid_mask):
        return []

    try:
        import cv2  # type: ignore

        indices = cv2.dnn.NMSBoxes(
            boxes_arr.tolist(),
            scores_arr.tolist(),
            float(score_thresh),
            float(iou_thresh),
        )
        if len(indices) == 0:
            return []
        flat = np.asarray(indices, dtype=np.int64).reshape(-1).tolist()
        flat.sort(key=lambda idx: float(scores_arr[idx]), reverse=True)
        return flat
    except ImportError:
        pass

    candidate_indices = np.where(valid_mask)[0]
    order = candidate_indices[np.argsort(-scores_arr[candidate_indices])]
    x1 = boxes_arr[:, 0]
    y1 = boxes_arr[:, 1]
    x2 = x1 + np.maximum(0.0, boxes_arr[:, 2])
    y2 = y1 + np.maximum(0.0, boxes_arr[:, 3])
    areas = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)

    keep: List[int] = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        rest = order[1:]
        xx1 = np.maximum(x1[i], x1[rest])
        yy1 = np.maximum(y1[i], y1[rest])
        xx2 = np.minimum(x2[i], x2[rest])
        yy2 = np.minimum(y2[i], y2[rest])
        inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
        union = areas[i] + areas[rest] - inter
        iou = np.where(union > 1e-9, inter / union, 0.0)
        order = rest[iou <= float(iou_thresh)]
    return keep


def unletterbox_boxes_xywh(
    boxes_xywh: np.ndarray,
    scale: float,
    frame_w: int,
    frame_h: int,
) -> List[Tuple[int, int, int, int]]:
    """Convert letterboxed [x, y, w, h] boxes back to clipped integer frame coordinates."""
    if len(boxes_xywh) == 0:
        return []
    inv_scale = 1.0 / float(scale)
    out: List[Tuple[int, int, int, int]] = []
    for bx, by, bw, bh in boxes_xywh:
        x1 = max(0, int(round(float(bx) * inv_scale)))
        y1 = max(0, int(round(float(by) * inv_scale)))
        x2 = min(int(frame_w), int(round((float(bx) + float(bw)) * inv_scale)))
        y2 = min(int(frame_h), int(round((float(by) + float(bh)) * inv_scale)))
        w = x2 - x1
        h = y2 - y1
        if w > 0 and h > 0:
            out.append((x1, y1, w, h))
    return out


class _ZoneLookup:
    """Foot-point (u, v) -> floor mm -> zone name adapter over board/grounding."""

    def __init__(self, zones_cfg: Any):
        from board.grounding.homography import PlanarHomography
        from board.grounding.locate import Point2D, SpatialGroundingEngine

        self._Point2D = Point2D
        self._engine: Optional[SpatialGroundingEngine] = None
        self._homography: Optional[PlanarHomography] = None
        self._polygons: List[Tuple[str, List[List[float]]]] = []

        if zones_cfg is None:
            return

        if isinstance(zones_cfg, str):
            if not os.path.exists(zones_cfg):
                return
            import yaml

            with open(zones_cfg, "r", encoding="utf-8") as f:
                zones_cfg = yaml.safe_load(f) or {}

        if isinstance(zones_cfg, SpatialGroundingEngine):
            self._engine = zones_cfg
            return

        H_raw = _cfg_get(zones_cfg, "homography", None)
        if H_raw is None:
            H_raw = _cfg_get(zones_cfg, "camera_homography", None)
        if H_raw is not None:
            self._homography = PlanarHomography(np.asarray(H_raw, dtype=np.float64))

        zones_raw = _cfg_get(zones_cfg, "zones", {})
        if isinstance(zones_raw, dict):
            for zname, zobj in zones_raw.items():
                poly = _cfg_get(zobj, "polygon_mm", None) or _cfg_get(zobj, "polygon", [])
                if poly:
                    self._polygons.append((str(_cfg_get(zobj, "name", zname)), [list(p) for p in poly]))
        elif isinstance(zones_raw, list):
            for zobj in zones_raw:
                zname = str(_cfg_get(zobj, "name", ""))
                poly = _cfg_get(zobj, "polygon_mm", None) or _cfg_get(zobj, "polygon", [])
                if zname and poly:
                    self._polygons.append((zname, [list(p) for p in poly]))

        self._engine = SpatialGroundingEngine({})

    def lookup_foot_point(self, foot_u: float, foot_v: float) -> Optional[str]:
        if self._engine is None:
            return None
        try:
            if self._homography is not None:
                pt = self._homography.pixel_to_floor(float(foot_u), float(foot_v))
            else:
                pt = self._Point2D(x=float(foot_u), y=float(foot_v))
        except ZeroDivisionError:
            return None

        if self._polygons:
            for zname, poly in self._polygons:
                if self._engine.is_point_in_polygon(pt, poly):
                    return zname
            return None
        return self._engine.get_zone_for_point(pt)


class PersonDetector:
    """YOLOX-Nano person detector emitting Section 10.2 person_present / person_absent events."""

    PERIODIC_PRESENT_S = 2.0

    def __init__(self, cfg: Any):
        raw_cfg = cfg
        vision_cfg = _cfg_get(raw_cfg, "vision", raw_cfg)
        person_cfg = _cfg_get(vision_cfg, "person", vision_cfg)

        self.engine_path: str = str(
            _cfg_get(person_cfg, "engine", "models/yolox/yolox_nano_416_fp16.engine")
        )
        self.onnx_path: str = str(
            _cfg_get(person_cfg, "onnx", "models/yolox/yolox_nano.onnx")
        )
        self.person_fps: float = float(_cfg_get(person_cfg, "PERSON_FPS", 10))
        self.person_conf: float = float(_cfg_get(person_cfg, "PERSON_CONF", 0.45))
        self.person_nms: float = float(_cfg_get(person_cfg, "PERSON_NMS", 0.45))
        self.t_absent: float = float(_cfg_get(person_cfg, "T_ABSENT", 3.0))
        self.count_median_n: int = max(1, int(_cfg_get(person_cfg, "COUNT_MEDIAN_N", 5)))
        self.decode_mode: str = str(_cfg_get(person_cfg, "decode_mode", "auto"))
        self.input_size: Tuple[int, int] = tuple(_cfg_get(person_cfg, "input_size", (416, 416)))  # type: ignore

        zones_cfg = _cfg_get(raw_cfg, "zones", None)
        if zones_cfg is None:
            zones_path = _cfg_get(raw_cfg, "zones_path", "config/zones.yaml")
            if zones_path and os.path.exists(str(zones_path)):
                zones_cfg = str(zones_path)
        self._zone_lookup = _ZoneLookup(zones_cfg)

        self._source_spec: Any = _cfg_get(raw_cfg, "source", None)
        self._frame_source: Any = None
        self._cv_cap: Any = None

        self._backend: Optional[str] = None
        self._ort_session: Any = None
        self._ort_input_name: Optional[str] = None
        self._trt_context: Any = None
        self._trt_engine: Any = None
        self._trt_bindings: Dict[str, Any] = {}

        self._count_window: Deque[int] = deque(maxlen=self.count_median_n)
        self._last_present_count: int = 0
        self._last_present_emit_ts: Optional[float] = None
        self._zero_since_ts: Optional[float] = None
        self._absent_sent: bool = True
        self._last_nonempty_boxes: List[Tuple[int, int, int, int]] = []
        self._last_nonempty_confs: List[float] = []

        self._seq: int = 0
        self._pending_events: Deque[Dict[str, Any]] = deque(maxlen=256)
        self._started: bool = False
        self._last_timing_ms: Dict[str, float] = {"pre": 0.0, "infer": 0.0, "post": 0.0}

    def _next_seq(self) -> int:
        seq = self._seq
        self._seq += 1
        return seq

    def _make_event(self, event_type: str, ts: float, data: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "type": event_type,
            "ts": float(ts),
            "source": "vision.person",
            "seq": self._next_seq(),
            "data": data,
        }

    def _emit_fault(self, what: str, detail: str, ts: Optional[float] = None) -> None:
        now = time.time() if ts is None else float(ts)
        evt = self._make_event(
            "fault",
            now,
            {"proc": "vision.person", "what": what, "detail": detail},
        )
        self._pending_events.append(evt)
        logger.error("PersonDetector fault [%s]: %s", what, detail)

    def _init_backend(self) -> None:
        if self._backend is not None:
            return

        if self.engine_path and os.path.exists(self.engine_path):
            try:
                import tensorrt as trt  # type: ignore
                import pycuda.driver as cuda  # type: ignore
                import pycuda.autoinit  # type: ignore # noqa: F401

                trt_logger = trt.Logger(trt.Logger.WARNING)
                runtime = trt.Runtime(trt_logger)
                with open(self.engine_path, "rb") as f:
                    engine = runtime.deserialize_cuda_engine(f.read())
                if engine is None:
                    raise RuntimeError(f"Failed to deserialize TensorRT engine: {self.engine_path}")
                context = engine.create_execution_context()
                self._trt_engine = engine
                self._trt_context = context
                self._trt_cuda = cuda
                self._backend = "tensorrt"
                logger.info("Loaded TensorRT person engine: %s", self.engine_path)
                return
            except Exception as exc:
                logger.warning("TensorRT backend unavailable (%s), trying ONNXRuntime fallback", exc)

        if self.onnx_path and os.path.exists(self.onnx_path):
            try:
                import onnxruntime as ort  # type: ignore

                so = ort.SessionOptions()
                so.log_severity_level = 3
                available = ort.get_available_providers()
                providers = (
                    ["CUDAExecutionProvider", "CPUExecutionProvider"]
                    if "CUDAExecutionProvider" in available
                    else ["CPUExecutionProvider"]
                )
                self._ort_session = ort.InferenceSession(
                    self.onnx_path, sess_options=so, providers=providers
                )
                self._ort_input_name = self._ort_session.get_inputs()[0].name
                self._backend = "onnxruntime"
                logger.info("Loaded ONNXRuntime person model: %s (%s)", self.onnx_path, providers)
                return
            except Exception as exc:
                self._emit_fault("backend_init_failed", str(exc))
                raise RuntimeError(f"Failed to initialize ONNXRuntime backend: {exc}") from exc

        detail = f"Neither TensorRT engine ({self.engine_path}) nor ONNX model ({self.onnx_path}) found"
        self._emit_fault("model_missing", detail)
        raise FileNotFoundError(detail)

    def _infer(self, blob: np.ndarray) -> np.ndarray:
        """Run inference on (1, 3, H, W) float32 BGR tensor and return raw YOLOX output."""
        self._init_backend()

        if self._backend == "onnxruntime":
            assert self._ort_session is not None and self._ort_input_name is not None
            outputs = self._ort_session.run(None, {self._ort_input_name: blob})
            return np.asarray(outputs[0], dtype=np.float32)

        if self._backend == "tensorrt":
            cuda = self._trt_cuda
            engine = self._trt_engine
            context = self._trt_context
            stream = cuda.Stream()

            if hasattr(engine, "num_io_tensors"):
                in_name = engine.get_tensor_name(0)
                out_name = engine.get_tensor_name(1)
                out_shape = tuple(context.get_tensor_shape(out_name))
                host_in = np.ascontiguousarray(blob, dtype=np.float32)
                host_out = np.empty(out_shape, dtype=np.float32)
                d_in = cuda.mem_alloc(host_in.nbytes)
                d_out = cuda.mem_alloc(host_out.nbytes)
                try:
                    cuda.memcpy_htod_async(d_in, host_in, stream)
                    context.set_tensor_address(in_name, int(d_in))
                    context.set_tensor_address(out_name, int(d_out))
                    context.execute_async_v3(stream_handle=stream.handle)
                    cuda.memcpy_dtoh_async(host_out, d_out, stream)
                    stream.synchronize()
                finally:
                    d_in.free()
                    d_out.free()
                return host_out

            host_in = np.ascontiguousarray(blob, dtype=np.float32)
            out_shape = tuple(engine.get_binding_shape(1))
            host_out = np.empty(out_shape, dtype=np.float32)
            d_in = cuda.mem_alloc(host_in.nbytes)
            d_out = cuda.mem_alloc(host_out.nbytes)
            try:
                cuda.memcpy_htod_async(d_in, host_in, stream)
                context.execute_async_v2([int(d_in), int(d_out)], stream.handle)
                cuda.memcpy_dtoh_async(host_out, d_out, stream)
                stream.synchronize()
            finally:
                d_in.free()
                d_out.free()
            return host_out

        raise RuntimeError(f"Unknown backend: {self._backend}")

    def _init_source(self) -> None:
        if self._source_spec is None or self._frame_source is not None or self._cv_cap is not None:
            return
        if hasattr(self._source_spec, "read"):
            self._frame_source = self._source_spec
            return
        try:
            from board.capture.frame_source import FrameSource  # type: ignore

            if isinstance(self._source_spec, dict):
                self._frame_source = FrameSource(**self._source_spec)
            else:
                self._frame_source = FrameSource(source=str(self._source_spec))
            if hasattr(self._frame_source, "start"):
                self._frame_source.start()
            return
        except Exception as exc:
            logger.debug("FrameSource unavailable (%s), trying cv2 source fallback", exc)

        import cv2  # type: ignore

        src_val = (
            self._source_spec.get("path", self._source_spec.get("device", 0))
            if isinstance(self._source_spec, dict)
            else self._source_spec
        )
        if src_val == "camera":
            src_val = 0
        self._cv_cap = cv2.VideoCapture(src_val)

    def start(self) -> None:
        self._init_backend()
        self._init_source()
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

    def _read_source_frame(self) -> Tuple[Optional[np.ndarray], float]:
        if self._frame_source is not None:
            res = self._frame_source.read()
            if isinstance(res, tuple) and len(res) == 2:
                first, second = res
                if isinstance(first, bool):
                    return (second if first else None), time.time()
                return first, float(second)
            return res, time.time()
        if self._cv_cap is not None:
            ok, frame = self._cv_cap.read()
            return (frame if ok else None), time.time()
        return None, time.time()

    def step(self) -> None:
        if not self._started:
            self.start()
        frame, ts = self._read_source_frame()
        if frame is None:
            return
        self.process(frame, ts)

    def events(self) -> List[Dict[str, Any]]:
        evts = list(self._pending_events)
        self._pending_events.clear()
        return evts

    def lookup_zone(self, box_xywh: Tuple[int, int, int, int]) -> Optional[str]:
        x, y, w, h = box_xywh
        foot_u = float(x) + float(w) * 0.5
        foot_v = float(y) + float(h)
        return self._zone_lookup.lookup_foot_point(foot_u, foot_v)

    def process(
        self,
        frame: np.ndarray,
        ts: float,
    ) -> Tuple[List[Dict[str, Any]], List[Tuple[int, int, int, int]]]:
        """Run YOLOX-Nano person detection on one BGR frame and emit Section 10.2 events."""
        frame_h, frame_w = frame.shape[:2]

        t0 = time.perf_counter()
        blob, scale = letterbox_bgr(frame, input_size=self.input_size, pad_value=114)
        t1 = time.perf_counter()

        raw_out = self._infer(blob)
        t2 = time.perf_counter()

        boxes_lb, scores = decode_yolox_outputs(
            raw_out,
            input_size=self.input_size,
            decode_mode=self.decode_mode,
        )
        keep = nms_boxes_xywh(
            boxes_lb,
            scores,
            iou_thresh=self.person_nms,
            score_thresh=self.person_conf,
        )

        kept_boxes_lb = boxes_lb[keep] if keep else np.empty((0, 4), dtype=np.float32)
        kept_scores = [round(float(scores[i]), 4) for i in keep]
        boxes_xywh = unletterbox_boxes_xywh(kept_boxes_lb, scale, frame_w, frame_h)
        if len(boxes_xywh) < len(kept_scores):
            kept_scores = kept_scores[: len(boxes_xywh)]

        self._count_window.append(len(boxes_xywh))
        smoothed_count = int(np.median(list(self._count_window)))

        emitted: List[Dict[str, Any]] = []
        if smoothed_count > 0:
            self._zero_since_ts = None
            self._absent_sent = False
            if len(boxes_xywh) > 0:
                report_boxes = boxes_xywh
                report_confs = kept_scores
                self._last_nonempty_boxes = list(boxes_xywh)
                self._last_nonempty_confs = list(kept_scores)
            else:
                report_boxes = list(self._last_nonempty_boxes)
                report_confs = list(self._last_nonempty_confs)

            zone = self.lookup_zone(report_boxes[0]) if report_boxes else None
            count_changed = smoothed_count != self._last_present_count
            periodic_due = (
                self._last_present_emit_ts is None
                or (float(ts) - self._last_present_emit_ts) >= self.PERIODIC_PRESENT_S
            )
            if count_changed or periodic_due:
                evt = self._make_event(
                    "person_present",
                    ts,
                    {
                        "count": smoothed_count,
                        "boxes": [list(b) for b in report_boxes],
                        "zone": zone,
                        "conf": report_confs,
                    },
                )
                emitted.append(evt)
                self._pending_events.append(evt)
                self._last_present_emit_ts = float(ts)
            self._last_present_count = smoothed_count
            returned_boxes = report_boxes
        else:
            if self._last_present_count > 0 or not self._absent_sent:
                if self._zero_since_ts is None:
                    self._zero_since_ts = float(ts)
                elapsed = float(ts) - self._zero_since_ts
                if elapsed >= self.t_absent and not self._absent_sent:
                    evt = self._make_event(
                        "person_absent",
                        ts,
                        {"since_s": round(elapsed, 3)},
                    )
                    emitted.append(evt)
                    self._pending_events.append(evt)
                    self._absent_sent = True
                    self._last_present_count = 0
                    self._last_present_emit_ts = None
                    self._last_nonempty_boxes = []
                    self._last_nonempty_confs = []
            returned_boxes = []

        t3 = time.perf_counter()
        self._last_timing_ms = {
            "pre": round((t1 - t0) * 1000.0, 3),
            "infer": round((t2 - t1) * 1000.0, 3),
            "post": round((t3 - t2) * 1000.0, 3),
        }
        return emitted, returned_boxes


def _load_vision_yaml(path: str) -> Dict[str, Any]:
    import yaml

    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Standalone YOLOX-Nano PersonDetector runner")
    parser.add_argument("--config", default="config/vision.yaml", help="Path to vision.yaml")
    parser.add_argument("--zones", default="config/zones.yaml", help="Path to zones.yaml")
    parser.add_argument("--source", choices=["camera", "file", "shared"], default="file")
    parser.add_argument("--path", default="evidence/captures/sample_camera_frame.jpg", help="Image/video path for --source file")
    parser.add_argument("--max-frames", type=int, default=10, help="Frames to process before exit")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    cfg = _load_vision_yaml(args.config)
    if os.path.exists(args.zones):
        cfg["zones"] = args.zones

    if args.source == "file":
        import cv2  # type: ignore

        detector = PersonDetector(cfg)
        detector.start()
        if args.path.lower().endswith((".jpg", ".jpeg", ".png", ".bmp")):
            frame = cv2.imread(args.path)
            if frame is None:
                raise FileNotFoundError(f"Could not read image: {args.path}")
            evts, boxes = detector.process(frame, time.time())
            print(json.dumps({"boxes": [list(b) for b in boxes], "events": evts}, indent=2))
        else:
            cap = cv2.VideoCapture(args.path)
            try:
                for _ in range(args.max_frames):
                    ok, frame = cap.read()
                    if not ok:
                        break
                    evts, _ = detector.process(frame, time.time())
                    for evt in evts:
                        print(json.dumps(evt))
            finally:
                cap.release()
        detector.stop()
        return 0

    cfg["source"] = {"source": args.source, "path": args.path}
    detector = PersonDetector(cfg)
    detector.start()
    try:
        interval = 1.0 / max(1.0, detector.person_fps)
        for _ in range(args.max_frames):
            t_start = time.monotonic()
            detector.step()
            for evt in detector.events():
                print(json.dumps(evt))
            rem = interval - (time.monotonic() - t_start)
            if rem > 0:
                threading.Event().wait(rem)
    finally:
        detector.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
