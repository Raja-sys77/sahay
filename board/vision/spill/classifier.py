"""board/vision/spill/classifier.py - Layer 2 Spill Classifier (ONNXRuntime / TensorRT)

Classifies 128x128 RGB floor-change crops into [liquid, object, shadow_light]
using a trained MobileNetV3-Small model exported to ONNX (host/server/CPU) or
TensorRT FP16 engine (Jetson Orin Nano).
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

from board.vision.spill.floor_change import resize_rgb_crop

try:
    import onnxruntime as ort  # type: ignore
except ImportError:
    ort = None  # type: ignore

try:
    import tensorrt as trt  # type: ignore
except ImportError:
    trt = None  # type: ignore

try:
    import pycuda.driver as cuda  # type: ignore
    import pycuda.autoinit  # type: ignore  # noqa: F401
except ImportError:
    cuda = None  # type: ignore

logger = logging.getLogger("vision.spill.classifier")

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(1, 3, 1, 1)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(1, 3, 1, 1)


def softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exp = np.exp(shifted)
    return exp / np.sum(exp, axis=-1, keepdims=True)


def _coerce_classifier_cfg(cfg: Any) -> Dict[str, Any]:
    if cfg is None:
        return {}
    if isinstance(cfg, dict):
        if "spill" in cfg and "classifier" not in cfg and "CLS_MIN_CONF" not in cfg:
            return _coerce_classifier_cfg(cfg["spill"])
        if "classifier" in cfg:
            return _coerce_classifier_cfg(cfg["classifier"])
        return dict(cfg)
    if hasattr(cfg, "spill"):
        return _coerce_classifier_cfg(getattr(cfg, "spill"))
    if hasattr(cfg, "classifier"):
        return _coerce_classifier_cfg(getattr(cfg, "classifier"))
    out: Dict[str, Any] = {}
    for key in ("enabled", "engine", "onnx", "input", "CLS_MIN_CONF", "classes"):
        if hasattr(cfg, key):
            val = getattr(cfg, key)
            if key == "onnx" and not val:
                continue
            out[key] = list(val) if key == "classes" else val
    return out


class SpillClassifier:
    """Layer 2 spill crop classifier supporting TensorRT and ONNXRuntime."""

    def __init__(self, cfg: Optional[Any] = None):
        cls_cfg = _coerce_classifier_cfg(cfg)
        self.enabled: bool = bool(cls_cfg.get("enabled", True))
        self.engine_path: str = str(
            cls_cfg.get("engine", "models/spill/spill_cls_fp16.engine")
        )
        self.onnx_path: str = str(cls_cfg.get("onnx", "models/spill/spill_cls.onnx"))
        self.input_size: int = int(cls_cfg.get("input", 128))
        self.min_conf: float = float(cls_cfg.get("CLS_MIN_CONF", 0.6))
        self.classes: List[str] = list(
            cls_cfg.get("classes", ["liquid", "object", "shadow_light"])
        )

        self._backend: Optional[str] = None
        self._ort_session: Any = None
        self._ort_input_name: Optional[str] = None
        self._trt_engine: Any = None
        self._trt_context: Any = None

    def preprocess(self, crop_rgb: np.ndarray) -> np.ndarray:
        """Resize RGB uint8 crop to input_size and apply ImageNet normalization -> NCHW float32."""
        resized = resize_rgb_crop(crop_rgb, self.input_size)
        arr = resized.astype(np.float32) / 255.0
        nchw = np.transpose(arr, (2, 0, 1))[None, ...]
        return ((nchw - IMAGENET_MEAN) / IMAGENET_STD).astype(np.float32)

    def _resolve_onnx_path(self) -> Optional[str]:
        candidates = [self.onnx_path]
        if self.engine_path.endswith(".engine"):
            candidates.append(self.engine_path[: -len(".engine")] + ".onnx")
            candidates.append(
                os.path.join(os.path.dirname(self.engine_path), "spill_cls.onnx")
            )
        for path in candidates:
            if path and os.path.exists(path):
                return path
        return None

    def load(self) -> str:
        """Load TensorRT engine (if available) or ONNXRuntime session. Returns backend name."""
        if not self.enabled:
            self._backend = "disabled"
            return "disabled"

        # Prefer TensorRT engine if file exists and TensorRT + PyCUDA are installed
        if (
            self.engine_path
            and self.engine_path.endswith(".engine")
            and os.path.exists(self.engine_path)
            and trt is not None
            and cuda is not None
        ):
            trt_logger = trt.Logger(trt.Logger.WARNING)
            runtime = trt.Runtime(trt_logger)
            with open(self.engine_path, "rb") as f:
                engine = runtime.deserialize_cuda_engine(f.read())
            if engine is None:
                raise RuntimeError(f"Failed to deserialize TensorRT engine: {self.engine_path}")
            self._trt_engine = engine
            self._trt_context = engine.create_execution_context()
            self._backend = "tensorrt"
            logger.info("Loaded TensorRT spill classifier from %s", self.engine_path)
            return "tensorrt"

        onnx_file = self._resolve_onnx_path()
        if onnx_file is not None:
            if ort is None:
                raise RuntimeError(
                    "onnxruntime is not installed; cannot run ONNX spill classifier"
                )
            providers = ["CPUExecutionProvider"]
            avail = ort.get_available_providers()
            if "CUDAExecutionProvider" in avail:
                providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
            self._ort_session = ort.InferenceSession(onnx_file, providers=providers)
            self._ort_input_name = self._ort_session.get_inputs()[0].name
            self._backend = "onnxruntime"
            logger.info("Loaded ONNXRuntime spill classifier from %s", onnx_file)
            return "onnxruntime"

        raise FileNotFoundError(
            f"No spill classifier model found (tried engine='{self.engine_path}', onnx='{self.onnx_path}')"
        )

    def _infer_logits(self, tensor: np.ndarray) -> np.ndarray:
        if self._backend is None:
            self.load()

        if self._backend == "onnxruntime":
            assert self._ort_session is not None and self._ort_input_name is not None
            outputs = self._ort_session.run(None, {self._ort_input_name: tensor})
            return np.asarray(outputs[0], dtype=np.float32)

        if self._backend == "tensorrt":
            assert self._trt_context is not None and cuda is not None
            inp = np.ascontiguousarray(tensor, dtype=np.float32)
            out = np.empty((1, len(self.classes)), dtype=np.float32)
            d_in = cuda.mem_alloc(inp.nbytes)
            d_out = cuda.mem_alloc(out.nbytes)
            cuda.memcpy_htod(d_in, inp)
            self._trt_context.execute_v2([int(d_in), int(d_out)])
            cuda.memcpy_dtoh(out, d_out)
            d_in.free()
            d_out.free()
            return out

        raise RuntimeError("SpillClassifier is disabled")

    def predict_logits(self, crop_rgb: np.ndarray) -> np.ndarray:
        """Run model forward pass and return raw (3,) logits."""
        tensor = self.preprocess(crop_rgb)
        logits = self._infer_logits(tensor)
        return logits.reshape(-1)

    def classify(
        self, crop_rgb: np.ndarray
    ) -> Tuple[str, Optional[float], Dict[str, float]]:
        """Classify a single RGB crop.

        Returns (predicted_label_or_unknown, confidence_or_None, class_probabilities).
        """
        if not self.enabled:
            return "unknown", None, {}

        logits = self.predict_logits(crop_rgb)
        probs = softmax(logits)
        probs_dict = {
            cls_name: round(float(probs[i]), 6)
            for i, cls_name in enumerate(self.classes)
            if i < len(probs)
        }
        best_idx = int(np.argmax(probs))
        best_prob = float(probs[best_idx])
        best_cls = self.classes[best_idx] if best_idx < len(self.classes) else "unknown"

        if best_prob < self.min_conf:
            return "unknown", round(best_prob, 4), probs_dict
        return best_cls, round(best_prob, 4), probs_dict

    def close(self) -> None:
        self._ort_session = None
        self._trt_context = None
        self._trt_engine = None
        self._backend = None
