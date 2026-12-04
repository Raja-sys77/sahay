"""Inference backends are an explicit config choice; TensorRT failure is loud, never a silent ONNX fallback."""

import os

import numpy as np
import pytest

from common.config import ConfigValidationError, load_vision_yaml
from board.vision.person import PersonDetector
from board.vision.spill.classifier import SpillClassifier
from board.vision.spill.detector import SpillDetector
from board.vision.trt_runner import TrtRunner, TrtUnavailableError

ONNX = "models/yolox/yolox_nano.onnx"


def _person_cfg(backend):
    person = {
        "engine": "/nonexistent/yolox_nano_416_fp16.engine",
        "onnx": ONNX,
        "PERSON_FPS": 10,
        "PERSON_CONF": 0.45,
        "PERSON_NMS": 0.45,
        "T_ABSENT": 3.0,
        "COUNT_MEDIAN_N": 5,
    }
    if backend is not None:
        person["backend"] = backend
    return {"vision": {"person": person}}


def test_config_rejects_missing_or_unknown_backend():
    text = open("config/vision.yaml", encoding="utf-8").read()
    with pytest.raises(ConfigValidationError, match="person missing 'backend'"):
        load_vision_yaml(text.replace("  backend: tensorrt\n", "", 1), is_content=True)
    with pytest.raises(ConfigValidationError, match="person.backend must be one of"):
        load_vision_yaml(text.replace("  backend: tensorrt\n", "  backend: cpu\n", 1), is_content=True)


@pytest.mark.parametrize("backend", [None, "", "auto", "cpu"])
def test_person_detector_requires_a_known_backend(backend):
    with pytest.raises(ValueError, match="vision.person.backend"):
        PersonDetector(_person_cfg(backend))


def test_person_tensorrt_failure_is_loud_even_when_onnx_exists():
    det = PersonDetector(_person_cfg("tensorrt"))
    with pytest.raises(RuntimeError, match="TensorRT backend failed"):
        det.start()
    assert det.backend is None  # did not quietly switch to ONNX
    faults = [e for e in det.events() if e["type"] == "fault"]
    assert faults and faults[0]["data"]["what"] == "backend_init_failed"
    with pytest.raises(RuntimeError):
        det.process(np.zeros((480, 640, 3), dtype=np.uint8), ts=1.0)


def test_person_onnxruntime_only_when_chosen():
    if not os.path.exists(ONNX):
        pytest.skip("yolox_nano.onnx not downloaded")
    det = PersonDetector(_person_cfg("onnxruntime"))
    det.start()
    assert det.backend == "onnxruntime"
    det.stop()


def test_trt_runner_missing_engine_raises():
    with pytest.raises(TrtUnavailableError, match="not found"):
        TrtRunner("/nonexistent/x.engine")


def test_spill_classifier_tensorrt_failure_is_a_fault_not_an_onnx_fallback():
    import yaml

    cfg = yaml.safe_load(open("config/spill.yaml", encoding="utf-8"))
    cfg["classifier"] = dict(cfg["classifier"], enabled=True, backend="tensorrt", engine="/nonexistent/spill.engine")
    cls = SpillClassifier(cfg)
    with pytest.raises(RuntimeError, match="TensorRT backend failed"):
        cls.load()
    assert cls._backend is None

    det = SpillDetector(cfg, zones_cfg="config/zones.yaml")
    det.start()
    faults = [e for e in det.events() if e["type"] == "fault"]
    assert [f["data"]["what"] for f in faults] == ["spill_classifier_load_failed"]
    assert det.classifier._backend is None


def test_person_non_trt_errors_are_also_loud(monkeypatch):
    """A CUDA/driver error that is not TrtUnavailableError must still fault and raise, not fall back."""

    def _cuinit_fails(self, path):
        raise RuntimeError("Failed to dlopen libcuda.so.1")

    monkeypatch.setattr("board.vision.trt_runner.TrtRunner.__init__", _cuinit_fails)
    det = PersonDetector(_person_cfg("tensorrt"))
    with pytest.raises(RuntimeError, match="TensorRT backend failed: Failed to dlopen"):
        det.start()
    assert det.backend is None
    assert [e["data"]["what"] for e in det.events() if e["type"] == "fault"] == ["backend_init_failed"]


def test_trt_runner_infer_after_close_raises():
    runner = TrtRunner.__new__(TrtRunner)
    runner._closed = True
    with pytest.raises(TrtUnavailableError, match="after close"):
        runner.infer(np.zeros((1,), dtype=np.float32))
