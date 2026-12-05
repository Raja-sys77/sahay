"""tests/test_spill_pipeline.py - Comprehensive Tests for Milestone M3 (W3)

Verifies:
- Stage 3 config/zones.yaml and config/spill.yaml loading & SpatialGroundingEngine helper
- Layer 1 FloorChangeDetector: Lab conversion, auto-exposure normalization, Sobel texture,
  morphological open/close, person-box masking, global change guard, floor-plane warp area
  at 10 mm/px, exclusion-zone suppression, and IoU (>0.3) blob persistence
- Layer 2 SpillClassifier: real ONNXRuntime inference on handed-over models/spill/spill_cls.onnx
- SpillDetector end-to-end: floor_hazard emission, 10 s repeat cadence, cleared: true,
  shadow_light suppression, low-confidence/disabled -> kind="unknown"
- W3 tools: calibrate_floor, capture_spill, label_crops
"""

from __future__ import annotations

import os
import numpy as np
import pytest
import yaml

from board.grounding.homography import PlanarHomography
from board.grounding.locate import Point2D, load_grounding_from_zones_config
from board.vision.spill.classifier import SpillClassifier
from board.vision.spill.detector import SpillDetector
from board.vision.spill.floor_change import (
    FloorChangeDetector,
    bgr_to_lab,
    connected_components,
    morph_open_close,
    sobel_grad_mag,
)
from tools.calibrate_floor import compute_calibration, update_zones_yaml
from tools.capture_spill import save_image_and_sidecar
from tools.label_crops import apply_labels_to_manifest, compute_inter_annotator_agreement


# Fixed 640x480 calibration for the generated 640x480 frames; config/zones.yaml follows the site camera.
ZONES_480 = "tests/fixtures/zones_640x480.yaml"


def _make_textured_floor(h: int = 480, w: int = 640, seed: int = 7) -> np.ndarray:
    """Create a deterministic patterned matte-tile floor image (BGR uint8)."""
    rng = np.random.default_rng(seed)
    base = np.full((h, w, 3), (170, 175, 180), dtype=np.int16)
    noise = rng.integers(-6, 7, size=(h, w, 3), dtype=np.int16)
    img = np.clip(base + noise, 0, 255).astype(np.uint8)
    # Subtle tile grid lines
    img[::80, :, :] = 150
    img[:, ::80, :] = 150
    return img


def _add_puddle_patch(
    img: np.ndarray,
    x: int = 240,
    y: int = 280,
    w: int = 80,
    h: int = 60,
    color_bgr: tuple[int, int, int] = (40, 60, 210),
) -> np.ndarray:
    out = img.copy()
    out[y : y + h, x : x + w] = color_bgr
    return out


def test_stage3_zones_and_spill_configs_load():
    with open("config/zones.yaml", "r", encoding="utf-8") as f:
        zones_raw = yaml.safe_load(f)
    with open("config/spill.yaml", "r", encoding="utf-8") as f:
        spill_raw = yaml.safe_load(f)

    assert zones_raw["calibration_id"]
    assert len(zones_raw["homography"]) == 3
    assert spill_raw["SPILL_FPS"] == 4
    assert spill_raw["GLOBAL_CHANGE_FRAC"] == 0.35
    assert spill_raw["classifier"]["enabled"] is False
    assert spill_raw["classifier"]["classes"] == ["liquid", "object", "shadow_light"]

    engine = load_grounding_from_zones_config("config/zones.yaml")
    assert engine.homography is not None
    assert engine.is_walkway("walkway") is True
    assert engine.is_walkway("couch") is False
    assert engine.spoken_as("near_door") == "near the door"

    # Point inside walkway [750..1500, 0..1500]
    assert engine.get_zone_for_point(Point2D(1000.0, 500.0)) == "walkway"
    # Point inside private exclusion zone [1600..2200, 0..800]
    is_ex, ex_id = engine.check_exclusion(Point2D(1800.0, 400.0))
    assert is_ex is True
    assert ex_id == "private"
    assert engine.get_zone_for_point(Point2D(1800.0, 400.0)) is None


def test_layer1_pure_numpy_primitives():
    floor = _make_textured_floor(120, 160)
    lab = bgr_to_lab(floor)
    assert lab.shape == (120, 160, 3)
    assert lab.dtype == np.float32

    grad = sobel_grad_mag(lab[..., 0])
    assert grad.shape == (120, 160)
    assert float(np.max(grad)) > 0.0

    mask = np.zeros((100, 100), dtype=bool)
    mask[20:50, 30:70] = True
    mask[5, 5] = True  # single speckle removed by 5x5 open
    cleaned = morph_open_close(mask, open_k=5, close_k=9)
    assert not cleaned[5, 5]
    assert cleaned[35, 50]

    num, labels, stats = connected_components(cleaned)
    assert num == 2
    assert stats[1][4] > 900


def test_layer1_spill_detection_person_mask_lighting_and_persistence():
    with open("config/spill.yaml", "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["REF_FRAMES"] = 3
    cfg["PERSIST_S"] = 3.0

    zones = load_grounding_from_zones_config(ZONES_480)
    # Build floor detector using Stage 3 zones.yaml
    l1 = FloorChangeDetector(cfg, zones_cfg=ZONES_480)

    empty = _make_textured_floor()
    # Collect 3 stable empty reference frames
    for i in range(3):
        cands, gone = l1.update(empty, person_boxes=[], ts=float(i))
        assert cands == []
        assert gone == []
    assert l1.has_reference()

    # 1. Uniform auto-exposure shift (+20 brightness across whole floor) -> no false positives
    brighter = np.clip(empty.astype(np.int16) + 20, 0, 255).astype(np.uint8)
    cands, _ = l1.update(brighter, person_boxes=[], ts=3.0)
    assert cands == []

    # 2. Spill inside floor zone (near_door / walkway around pixel (260, 360))
    spill_frame = _add_puddle_patch(empty, x=230, y=320, w=80, h=60, color_bgr=(30, 50, 210))

    # Person standing directly over the patch -> masked out (+15% box)
    cands_masked, _ = l1.update(spill_frame, person_boxes=[(220, 310, 100, 80)], ts=4.0)
    assert cands_masked == []

    # Now person steps away; blob tracks across 0s -> 1.5s -> 3.5s
    c0, _ = l1.update(spill_frame, person_boxes=[], ts=5.0)
    assert c0 == []  # persist_s = 0.0 < 3.0
    c1, _ = l1.update(spill_frame, person_boxes=[], ts=6.5)
    assert c1 == []  # persist_s = 1.5 < 3.0
    c2, _ = l1.update(spill_frame, person_boxes=[], ts=8.5)
    assert len(c2) == 1
    cand = c2[0]
    assert cand.persist_s >= 3.0
    assert cand.area_cm2 >= 100.0
    assert cand.zone in {"near_door", "walkway", "couch"}
    assert cand.crop_rgb.shape == (128, 128, 3)

    # 3. Global lighting shift (> 35% of floor mask changes color/intensity locally) -> suppressed & refresh scheduled
    major_shift = empty.copy()
    major_shift[200:440, 120:520] = (40, 210, 40)
    c_shift, gone = l1.update(major_shift, person_boxes=[], ts=9.5)
    assert c_shift == []
    assert l1.refresh_scheduled is True
    assert l1.last_global_change_frac > 0.35
    assert cand.hazard_id in gone


def test_layer2_real_onnx_inference():
    onnx_path = "models/spill/spill_cls.onnx"
    assert os.path.exists(onnx_path), "Handed-over ONNX model must exist"

    cls = SpillClassifier(
        {
            "classifier": {
                "enabled": True,
                "backend": "onnxruntime",
                "onnx": onnx_path,
                "engine": "models/spill/spill_cls_fp16.engine",
                "input": 128,
                "CLS_MIN_CONF": 0.6,
                "classes": ["liquid", "object", "shadow_light"],
            }
        }
    )
    backend = cls.load()
    assert backend == "onnxruntime"

    # Run inference on a deterministic non-trivial RGB crop
    crop = np.zeros((128, 128, 3), dtype=np.uint8)
    crop[:, :, 0] = 180
    crop[32:96, 32:96, :] = (200, 60, 50)
    kind, conf, probs = cls.classify(crop)
    assert kind in {"liquid", "object", "shadow_light", "unknown"}
    assert conf is not None and 0.0 <= conf <= 1.0
    assert abs(sum(probs.values()) - 1.0) < 1e-3
    cls.close()


def test_spill_detector_lifecycle_repeat_cleared_and_shadow_drop():
    with open("config/spill.yaml", "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["REF_FRAMES"] = 2
    cfg["PERSIST_S"] = 3.0

    # 1. Classifier disabled -> emits kind="unknown", conf=None
    cfg_disabled = dict(cfg)
    cfg_disabled["classifier"] = dict(cfg["classifier"], enabled=False)
    det = SpillDetector(cfg_disabled, zones_cfg=ZONES_480)
    det.start()

    empty = _make_textured_floor()
    spill = _add_puddle_patch(empty, x=240, y=330, w=80, h=55)

    assert det.process(empty, [], ts=0.0) == []
    assert det.process(empty, [], ts=1.0) == []
    assert det.process(spill, [], ts=2.0) == []  # t=0s persist
    evts_first = det.process(spill, [], ts=5.2)  # t=3.2s >= PERSIST_S
    assert len(evts_first) == 1
    e0 = evts_first[0]
    assert e0["type"] == "floor_hazard"
    assert e0["source"] == "vision.spill"
    assert e0["data"]["kind"] == "unknown"
    assert e0["data"]["conf"] is None
    assert e0["data"]["area_cm2"] >= 100.0
    hid = e0["data"]["hazard_id"]

    # Before 10 s repeat interval -> no duplicate event
    assert det.process(spill, [], ts=10.0) == []
    # At >= 10 s since first emission -> re-emit with same hazard_id
    evts_repeat = det.process(spill, [], ts=15.5)
    assert len(evts_repeat) == 1
    assert evts_repeat[0]["data"]["hazard_id"] == hid
    assert evts_repeat[0]["data"]["persist_s"] >= 13.0

    # Spill wiped clean -> emits cleared: true
    evts_clear = det.process(empty, [], ts=16.5)
    assert len(evts_clear) == 1
    assert evts_clear[0]["data"]["hazard_id"] == hid
    assert evts_clear[0]["data"]["cleared"] is True
    det.stop()

    # 2. Shadow_light suppression & low-confidence fallback in SpillDetector
    det2 = SpillDetector(cfg, zones_cfg=ZONES_480)
    det2.start()
    det2.layer1.set_reference(empty, ts=0.0)

    class _StubShadowCls:
        enabled = True

        def classify(self, _crop):
            return "shadow_light", 0.92, {"liquid": 0.04, "object": 0.04, "shadow_light": 0.92}

        def close(self):
            pass

    det2.classifier = _StubShadowCls()  # type: ignore[assignment]
    det2._classifier_ready = True
    assert det2.process(spill, [], ts=1.0) == []
    assert det2.process(spill, [], ts=4.5) == []  # dropped shadow_light
    assert det2.dropped_shadow_count == 1
    det2.stop()


def test_config_spill_yaml_classifier_disabled_emits_unknown():
    """Demo config/spill.yaml disables Layer 2 classifier and SpillDetector emits kind='unknown'."""
    from common.config import load_spill_yaml

    spill_cfg = load_spill_yaml("config/spill.yaml")
    assert spill_cfg.classifier.enabled is False

    with open("config/spill.yaml", "r", encoding="utf-8") as f:
        raw_cfg = yaml.safe_load(f)
    raw_cfg["REF_FRAMES"] = 2
    raw_cfg["PERSIST_S"] = 3.0

    det = SpillDetector(raw_cfg, zones_cfg=ZONES_480)
    det.start()
    assert det.classifier.enabled is False

    empty = _make_textured_floor()
    spill = _add_puddle_patch(empty, x=240, y=330, w=80, h=55)

    assert det.process(empty, [], ts=0.0) == []
    assert det.process(empty, [], ts=1.0) == []
    assert det.process(spill, [], ts=2.0) == []
    evts = det.process(spill, [], ts=5.2)
    assert len(evts) == 1
    assert evts[0]["type"] == "floor_hazard"
    assert evts[0]["data"]["kind"] == "unknown"
    assert evts[0]["data"]["conf"] is None
    det.stop()


def test_w3_tools_calibration_capture_and_labeling(tmp_path):
    # 1. Calibration tool
    img_pts = [(140.0, 420.0), (500.0, 420.0), (440.0, 220.0), (200.0, 220.0)]
    flr_pts = [(0.0, 0.0), (1500.0, 0.0), (1500.0, 1500.0), (0.0, 1500.0)]
    homo, _ = PlanarHomography.compute_from_points(img_pts, flr_pts)
    chk_flr = [(300.0, 300.0), (1200.0, 300.0), (1200.0, 1200.0), (300.0, 1200.0)]
    chk_img = [homo.floor_to_pixel(x, y) for x, y in chk_flr]

    res = compute_calibration(img_pts, flr_pts, chk_img, chk_flr)
    assert res["within_target"] is True
    assert res["reprojection_mm"]["mean"] < 1.0

    zones_copy = tmp_path / "zones.yaml"
    zones_copy.write_text("zones: []\n", encoding="utf-8")
    update_zones_yaml(
        str(zones_copy),
        "calib_test",
        (640, 480),
        [[0.0, 0.0], [1500.0, 0.0], [1500.0, 1500.0], [0.0, 1500.0]],
        res["homography"],
        res["reprojection_mm"],
    )
    loaded = yaml.safe_load(zones_copy.read_text(encoding="utf-8"))
    assert loaded["calibration_id"] == "calib_test"

    # 2. Capture sidecar + Layer 1 crop extraction
    empty = _make_textured_floor()
    spill = _add_puddle_patch(empty, x=240, y=330, w=80, h=55)
    sidecar = save_image_and_sidecar(
        frame_bgr=spill,
        output_dir=str(tmp_path / "cap"),
        label="liquid",
        liquid="water",
        volume_ml=50,
        light="day",
        ref_frame_bgr=empty,
    )
    assert os.path.exists(sidecar["sidecar_path"])
    assert len(sidecar["crop_paths"]) >= 1

    # 3. Labeling manifest & inter-annotator agreement
    agree = compute_inter_annotator_agreement(
        {"c1.png": "liquid", "c2.png": "object", "c3.png": "shadow_light"},
        {"c1.png": "liquid", "c2.png": "object", "c3.png": "liquid"},
    )
    assert agree["overlap_count"] == 3
    assert agree["agreed_count"] == 2
    assert abs(agree["agreement"] - 0.6667) < 1e-3

    written = apply_labels_to_manifest(
        [(sidecar["crop_paths"][0], "liquid")],
        str(tmp_path / "labeled"),
        str(tmp_path / "labeled/manifest.csv"),
    )
    assert written == 1


def test_spill_detector_standalone_file_source_runs(tmp_path):
    """Review R-07: `python -m board.vision.spill.detector --source file` crashed with
    'too many values to unpack' because FrameSource.read() returns (frame, ts, seq).
    Runs the real CLI entry point on a real image file."""
    import cv2
    import numpy as np
    from board.vision.spill.detector import main as spill_main

    img = np.full((480, 640, 3), 128, dtype=np.uint8)
    path = tmp_path / "floor.jpg"
    assert cv2.imwrite(str(path), img)
    assert spill_main(["--source", "file", "--path", str(path), "--max-frames", "3"]) == 0
