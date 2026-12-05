"""tests/test_vision_person_face.py - Unit & ONNXRuntime smoke tests for W2 Vision (M2).

Runs cleanly locally without requiring OpenCV (cv2) or GPU hardware.
"""

from __future__ import annotations

import os
import numpy as np
import pytest
import yaml

from board.vision.person import (
    PersonDetector,
    decode_yolox_outputs,
    letterbox_bgr,
    nms_boxes_xywh,
    unletterbox_boxes_xywh,
)
from board.vision.face import (
    FaceRecognizer,
    average_enroll_embeddings,
    compute_face_crop_box,
    cosine_similarity,
    l2_normalize,
    load_enrolled_gallery,
    match_embedding,
)
from tools.enroll_face import save_enrollment
from tools.delete_person import delete_person


def _base_vision_cfg() -> dict:
    return {
        "person": {
            "backend": "onnxruntime",
            "engine": "/nonexistent/yolox_nano.engine",
            "onnx": "models/yolox/yolox_nano.onnx",
            "PERSON_FPS": 10,
            "PERSON_CONF": 0.45,
            "PERSON_NMS": 0.45,
            "T_ABSENT": 3.0,
            "COUNT_MEDIAN_N": 5,
        },
        "face": {
            "detector": "models/face/face_detection_yunet_2022mar.onnx",
            "recognizer": "models/face/face_recognition_sface_2021dec.onnx",
            "backend": "cpu",
            "DET_SCORE": 0.8,
            "FACE_MIN_PX": 60,
            "DET_MIN_INPUT_PX": 64,
            "FACE_THRESH": 0.363,
            "FACE_RECHECK_S": 1.0,
            "FACE_MAX_CHECKS": 10,
            "UNKNOWN_CONFIRM_N": 3,
        },
    }


def _zones_cfg() -> dict:
    return {
        "homography": [
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, 0.0, 1.0],
        ],
        "zones": [
            {
                "name": "near_door",
                "spoken_as": "near the door",
                "polygon_mm": [[100.0, 100.0], [350.0, 100.0], [350.0, 450.0], [100.0, 450.0]],
                "exclusion": False,
            },
            {
                "name": "couch",
                "spoken_as": "by the couch",
                "polygon_mm": [[400.0, 100.0], [620.0, 100.0], [620.0, 450.0], [400.0, 450.0]],
                "exclusion": False,
            },
        ],
    }


def _make_raw_yolox_tensor(detections: list[tuple[int, int, int, float, float, float, float, float, float]]) -> np.ndarray:
    """Build (1, 3549, 85) raw YOLOX logits tensor.

    Each tuple: (stride, gx, gy, dx, dy, log_w, log_h, obj, cls0_prob).
    """
    out = np.zeros((1, 3549, 85), dtype=np.float32)
    offsets = {8: 0, 16: 52 * 52, 32: 52 * 52 + 26 * 26}
    widths = {8: 52, 16: 26, 32: 13}
    for stride, gx, gy, dx, dy, lw, lh, obj, cls0 in detections:
        idx = offsets[stride] + gy * widths[stride] + gx
        out[0, idx, 0] = dx
        out[0, idx, 1] = dy
        out[0, idx, 2] = lw
        out[0, idx, 3] = lh
        out[0, idx, 4] = obj
        out[0, idx, 5] = cls0
    return out


def test_yolox_letterbox_and_unletterbox():
    frame = np.full((480, 640, 3), 200, dtype=np.uint8)
    frame[:, :, 0] = 40  # B channel distinct from G/R

    blob, scale = letterbox_bgr(frame, input_size=(416, 416), pad_value=114)
    assert blob.shape == (1, 3, 416, 416)
    assert blob.dtype == np.float32
    assert scale == pytest.approx(0.65)
    # Active region (top 312 rows): 0-255 BGR without normalization
    assert float(blob[0, 0, 10, 10]) == pytest.approx(40.0, abs=1.0)
    assert float(blob[0, 1, 10, 10]) == pytest.approx(200.0, abs=1.0)
    # Bottom padded region (rows 312..415) == 114
    assert np.all(blob[0, :, 312:, :] == 114.0)

    # Un-letterbox back to 640x480
    lb_boxes = np.array([[65.0, 65.0, 130.0, 195.0], [-10.0, 10.0, 500.0, 400.0]], dtype=np.float32)
    restored = unletterbox_boxes_xywh(lb_boxes, scale=scale, frame_w=640, frame_h=480)
    assert restored[0] == (100, 100, 200, 300)
    assert restored[1][0] == 0
    assert restored[1][0] + restored[1][2] <= 640
    assert restored[1][1] + restored[1][3] <= 480


def test_yolox_raw_decode_auto_detect_and_nms():
    # Stride 16 cell (10, 8): cx=(10+0.5)*16=168, cy=(8+0.5)*16=136, w=exp(1.5)*16=71.71, h=exp(2.2)*16=144.4
    raw = _make_raw_yolox_tensor([
        (16, 10, 8, 0.5, 0.5, 1.5, 2.2, 0.95, 0.92),   # high score ~0.874
        (16, 10, 9, 0.5, -0.4, 1.5, 2.2, 0.90, 0.80),  # overlapping duplicate ~0.72 -> suppressed by NMS
        (32, 10, 5, 0.0, 0.0, 0.8, 1.8, 0.90, 0.85),   # distant second person ~0.765
    ])
    # Also put a non-person class detection (class 1 = bicycle) with high cls1 but cls0=0.05
    raw[0, 5, 4] = 0.99
    raw[0, 5, 5] = 0.05
    raw[0, 5, 6] = 0.98

    boxes_lb, scores = decode_yolox_outputs(raw, input_size=(416, 416), decode_mode="auto")
    assert boxes_lb.shape == (3549, 4)
    assert scores.shape == (3549,)

    keep = nms_boxes_xywh(boxes_lb, scores, iou_thresh=0.45, score_thresh=0.45)
    assert len(keep) == 2
    assert scores[keep[0]] == pytest.approx(0.95 * 0.92, abs=1e-4)

    # Verify pre-decoded tensor auto-detection works too
    pre = np.zeros((1, 3549, 85), dtype=np.float32)
    pre[0, 0, :4] = [208.0, 156.0, 104.0, 208.0]
    pre[0, 0, 4] = 0.9
    pre[0, 0, 5] = 0.9
    pre_boxes, pre_scores = decode_yolox_outputs(pre, decode_mode="auto")
    assert pre_boxes[0].tolist() == pytest.approx([208.0 - 52.0, 156.0 - 104.0, 104.0, 208.0])
    assert float(pre_scores[0]) == pytest.approx(0.81)


def test_person_detector_smoothing_zone_and_absent(monkeypatch):
    cfg = {"vision": _base_vision_cfg(), "zones": _zones_cfg()}
    det = PersonDetector(cfg)
    frame = np.zeros((480, 640, 3), dtype=np.uint8)

    # Person foot-point inside near_door [100..350, 100..450]:
    # In 416 space at scale 0.65: target foot (200, 390) -> lb (130, 253.5);
    # say center (130, 188.5), size (78, 130) -> stride 16 cell (8, 11) -> cx=130, cy=188.5
    dx = (130.0 / 16.0) - 8.0
    dy = (188.5 / 16.0) - 11.0
    lw = float(np.log(78.0 / 16.0))
    lh = float(np.log(130.0 / 16.0))
    one_person_raw = _make_raw_yolox_tensor([(16, 8, 11, dx, dy, lw, lh, 0.95, 0.90)])
    empty_raw = np.zeros((1, 3549, 85), dtype=np.float32)

    state = {"raw": one_person_raw}
    monkeypatch.setattr(det, "_infer", lambda blob: state["raw"])

    # Frame 1: person enters -> person_present count=1, zone=near_door
    evts1, boxes1 = det.process(frame, ts=10.0)
    assert len(boxes1) == 1
    assert len(evts1) == 1
    assert evts1[0]["type"] == "person_present"
    assert evts1[0]["data"]["count"] == 1
    assert evts1[0]["data"]["zone"] == "near_door"

    # Frame 2 (t=10.5): still 1, < 2s periodic -> no new event
    evts2, _ = det.process(frame, ts=10.5)
    assert evts2 == []

    # Frame 3 (t=11.0): single missed frame -> 5-frame median stays 1!
    state["raw"] = empty_raw
    evts3, boxes3 = det.process(frame, ts=11.0)
    assert len(boxes3) == 1
    assert evts3 == []

    # Frame 4 (t=12.1): person back -> >= 2.0s since last emit -> periodic person_present
    state["raw"] = one_person_raw
    evts4, _ = det.process(frame, ts=12.1)
    assert len(evts4) == 1
    assert evts4[0]["type"] == "person_present"

    # Drop to 0 detections for 3+ frames so median becomes 0
    state["raw"] = empty_raw
    det.process(frame, ts=13.0)
    det.process(frame, ts=13.2)
    evts_drop, boxes_drop = det.process(frame, ts=13.4)  # window [1, 1, 0, 0, 0] -> median 0
    assert boxes_drop == []
    assert evts_drop == []  # T_ABSENT (3.0 s) not elapsed yet

    # Still absent at t=15.0 (elapsed 1.6s < 3.0s)
    assert det.process(frame, ts=15.0)[0] == []

    # At t=16.5 (elapsed 3.1s >= 3.0s) -> person_absent emitted once
    evts_abs, _ = det.process(frame, ts=16.5)
    assert len(evts_abs) == 1
    assert evts_abs[0]["type"] == "person_absent"
    assert evts_abs[0]["data"]["since_s"] >= 3.0

    # No duplicate person_absent on subsequent empty frame
    assert det.process(frame, ts=18.0)[0] == []


def test_face_math_crop_matching_and_enroll_averaging():
    # Crop box: upper 60% of (100, 100, 200, 300) -> h=180; +20% pad -> (-40,-36) each side
    cx, cy, cw, ch = compute_face_crop_box((100, 100, 200, 300), frame_w=640, frame_h=480)
    assert (cx, cy, cw, ch) == (60, 64, 280, 252)

    # 8 cluster vectors near e0 + 2 outliers along e1 -> dropping 2 removes outliers
    rng = np.random.default_rng(42)
    base = np.zeros(128, dtype=np.float32)
    base[0] = 1.0
    inliers = [l2_normalize(base + rng.normal(0, 0.02, size=128).astype(np.float32)) for _ in range(8)]
    outlier1 = np.zeros(128, dtype=np.float32); outlier1[1] = 1.0
    outlier2 = np.zeros(128, dtype=np.float32); outlier2[2] = 1.0
    avg = average_enroll_embeddings(inliers + [outlier1, outlier2], drop_farthest=2)
    assert float(np.linalg.norm(avg)) == pytest.approx(1.0, abs=1e-5)
    assert cosine_similarity(avg, base) > 0.99

    gallery = [
        {"id": "person_01", "name": "Kamala", "role": "resident", "embedding": avg},
    ]
    matched, score = match_embedding(base, gallery, thresh=0.363)
    assert matched is not None and matched["id"] == "person_01"
    assert score > 0.99

    no_match, low_score = match_embedding(outlier1, gallery, thresh=0.363)
    assert no_match is None
    assert low_score < 0.363


def test_face_recognizer_state_machine(monkeypatch):
    v_resident = np.zeros(128, dtype=np.float32); v_resident[0] = 1.0
    v_helper = np.zeros(128, dtype=np.float32); v_helper[1] = 1.0
    v_stranger = np.zeros(128, dtype=np.float32); v_stranger[2] = 1.0

    cfg = {
        "vision": _base_vision_cfg(),
        "enrolled": [
            {"id": "person_01", "name": "Kamala", "role": "resident", "embedding": v_resident},
            {"id": "person_02", "name": "Shanthi", "role": "helper", "embedding": v_helper},
        ],
    }
    cfg["vision"]["face"]["FACE_ABSENT_RESET_S"] = 3.0  # the 4 s gap below is a real departure
    rec = FaceRecognizer(cfg)
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    box = [(150, 80, 180, 320)]

    probe = {"vec": v_resident}
    monkeypatch.setattr(rec, "_extract_face_embedding", lambda crop: probe["vec"])

    # 1. Resident recognized on first frame
    evts = rec.process(frame, box, ts=1.0, person_zones=["near_door"])
    assert len(evts) == 1
    assert evts[0]["type"] == "face_result"
    assert evts[0]["data"]["label"] == "resident"
    assert evts[0]["data"]["name"] == "Kamala"
    assert evts[0]["data"]["zone"] == "near_door"
    assert evts[0]["data"]["checks"] == 1

    # Remains quiet while present
    assert rec.process(frame, box, ts=5.0, person_zones=["near_door"]) == []

    # 2. Leave and stranger enters -> unknown confirmed after 3 checks spaced by FACE_RECHECK_S=1.0
    assert rec.process(frame, [], ts=6.0) == []
    probe["vec"] = v_stranger

    assert rec.process(frame, box, ts=10.0, person_zones=["couch"]) == []  # check 1
    assert rec.process(frame, box, ts=10.4, person_zones=["couch"]) == []  # < 1s recheck window
    assert rec.process(frame, box, ts=11.1, person_zones=["couch"]) == []  # check 2
    evts_u = rec.process(frame, box, ts=12.2, person_zones=["couch"])     # check 3 == UNKNOWN_CONFIRM_N
    assert len(evts_u) == 1
    assert evts_u[0]["data"]["label"] == "unknown"
    assert evts_u[0]["data"]["person_id"] is None
    assert evts_u[0]["data"]["name"] is None
    assert evts_u[0]["data"]["checks"] == 3
    assert evts_u[0]["data"]["zone"] == "couch"

    # Does not spam unknown again on next check
    assert rec.process(frame, box, ts=13.5, person_zones=["couch"]) == []

    # 3. Second person arrives (count 1 -> 2) and is helper
    probe["vec"] = v_helper
    evts_h = rec.process(frame, [box[0], (400, 90, 160, 300)], ts=14.0, person_zones=["couch", "near_door"])
    assert len(evts_h) == 1
    assert evts_h[0]["data"]["label"] == "helper"
    assert evts_h[0]["data"]["name"] == "Shanthi"


def test_enroll_and_delete_person_tools(tmp_path):
    enrolled_yaml = tmp_path / "enrolled.yaml"
    enrolled_yaml.write_text("enrolled: []\n", encoding="utf-8")

    embs = [np.eye(128, dtype=np.float32)[0] + 0.01 * i * np.eye(128, dtype=np.float32)[3] for i in range(10)]

    # Must refuse without consent_ref
    with pytest.raises(ValueError, match="consent"):
        save_enrollment(
            person_id="person_01",
            name="Kamala",
            role="resident",
            consent_date="2026-12-02",
            consent_ref="",
            embeddings=embs,
            enrolled_path=str(enrolled_yaml),
        )

    vec, npy_path = save_enrollment(
        person_id="person_01",
        name="Kamala",
        role="resident",
        consent_date="2026-12-02",
        consent_ref="C-001",
        embeddings=embs,
        enrolled_path=str(enrolled_yaml),
    )
    assert os.path.exists(npy_path)
    assert vec.shape == (128,)
    assert float(np.linalg.norm(vec)) == pytest.approx(1.0, abs=1e-5)

    gallery = load_enrolled_gallery(str(enrolled_yaml))
    assert len(gallery) == 1
    assert gallery[0]["name"] == "Kamala"
    assert gallery[0]["role"] == "resident"

    # Right to erase
    assert delete_person("person_01", enrolled_path=str(enrolled_yaml)) is True
    assert not os.path.exists(npy_path)
    data = yaml.safe_load(enrolled_yaml.read_text(encoding="utf-8"))
    assert data["enrolled"] == []


def test_yolox_onnxruntime_local_smoke():
    onnx_path = "models/yolox/yolox_nano.onnx"
    if not os.path.exists(onnx_path):
        pytest.skip("Local yolox_nano.onnx not present")

    cfg = {"vision": _base_vision_cfg(), "zones": _zones_cfg()}
    det = PersonDetector(cfg)
    det.start()
    blank = np.zeros((480, 640, 3), dtype=np.uint8)
    evts, boxes = det.process(blank, ts=1.0)
    assert evts == []
    assert boxes == []
    assert det._backend == "onnxruntime"
    det.stop()


class _RecordingDetector:
    """Test stand-in for cv2.FaceDetectorYN: records sizes, optionally raises like OpenCV 4.5.4."""

    def __init__(self, raise_error: bool = False):
        self.sizes = []
        self.raise_error = raise_error

    def setInputSize(self, size):
        self.sizes.append(tuple(size))

    def detect(self, crop):
        import cv2

        if self.raise_error:
            raise cv2.error("(-215:Assertion failed) total(os[i]) > 0 in function 'getLayerShapesRecursively'")
        return 1, None


def test_face_crops_below_detector_minimum_are_skipped(monkeypatch):
    rec = FaceRecognizer({"vision": _base_vision_cfg(), "zones": _zones_cfg()})
    det = _RecordingDetector()
    monkeypatch.setattr(rec, "_init_models", lambda: None)
    rec._detector = det
    assert rec.det_min_input_px == 64
    assert rec._extract_face_embedding(np.zeros((97, 61, 3), dtype=np.uint8)) is None
    assert det.sizes == []  # never handed to YuNet
    assert rec._extract_face_embedding(np.zeros((211, 137, 3), dtype=np.uint8)) is None
    assert det.sizes == [(137, 211)]


def test_face_detect_error_becomes_one_fault_not_a_crash(monkeypatch):
    rec = FaceRecognizer({"vision": _base_vision_cfg(), "zones": _zones_cfg()})
    monkeypatch.setattr(rec, "_init_models", lambda: None)
    rec._detector = _RecordingDetector(raise_error=True)
    crop = np.zeros((211, 137, 3), dtype=np.uint8)
    assert rec._extract_face_embedding(crop) is None
    assert rec._extract_face_embedding(crop) is None
    faults = [e for e in rec.events() if e["type"] == "fault"]
    assert [f["data"]["what"] for f in faults] == ["face_detect_failed"]


def test_face_detector_is_chosen_by_a_real_detect_and_logged(monkeypatch, tmp_path):
    """A YuNet file can load and still fail on its first detect() on a given OpenCV build
    (2023mar on the Jetson's 4.5.4, 2022mar on 4.11). The first candidate that runs a detection
    is used; if none does, start-up fails loudly."""
    import cv2

    from board.vision.face import FaceRecognizer

    a, b = tmp_path / "a.onnx", tmp_path / "b.onnx"
    a.write_bytes(b"x")
    b.write_bytes(b"x")

    class _Det:
        def __init__(self, path):
            self.path = path

        def setInputSize(self, size):
            pass

        def detect(self, img):
            if self.path.endswith("a.onnx"):
                raise cv2.error("Layer with requested id=-1 not found")
            return 1, None

    monkeypatch.setattr(cv2.FaceDetectorYN, "create", lambda path, *a, **k: _Det(path))
    monkeypatch.setattr(cv2.FaceRecognizerSF, "create", lambda *a, **k: object())
    cfg = {"vision": {"face": {"detector": str(a), "detector_alternatives": [str(b)],
                               "recognizer": str(a)}}}
    rec = FaceRecognizer(cfg)
    rec._init_models()
    assert rec.detector_used == str(b)

    cfg["vision"]["face"]["detector_alternatives"] = []
    rec = FaceRecognizer(cfg)
    with pytest.raises(RuntimeError, match="no YuNet detector runs"):
        rec._init_models()
    assert any(e["data"]["what"] == "face_detector_unusable" for e in rec.events())


def test_face_checks_survive_faceless_frames_and_reset_after_absence(monkeypatch):
    """Seen on the Jetson: ten checks without a face ended recognition for good."""
    import numpy as np

    from board.vision.face import FaceRecognizer

    rec = FaceRecognizer({"vision": _base_vision_cfg(), "zones": _zones_cfg()})
    rec.gallery = []
    face = [None]
    monkeypatch.setattr(rec, "_extract_face_embedding", lambda crop: face[0])
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    box = [(100, 100, 300, 500)]
    for i in range(30):  # back turned
        assert rec.process(frame, box, 100.0 + 2 * i) == []
    face[0] = np.ones(128, dtype=np.float32)
    out = [e for i in range(5) for e in rec.process(frame, box, 200.0 + 2 * i)]
    assert [e["data"]["label"] for e in out] == ["unknown"]
    rec.process(frame, [], 220.0)  # one missed detection: same visit
    assert [e for i in range(5) for e in rec.process(frame, box, 222.0 + 2 * i)] == []
    rec.process(frame, [], 240.0)
    rec.process(frame, [], 250.0)  # room empty long enough: new visit
    assert len([e for i in range(5) for e in rec.process(frame, box, 260.0 + 2 * i)]) == 1


def test_each_person_box_gets_its_own_name_on_video(monkeypatch):
    """Seen on the Jetson: every box on the live video carried the enrolled person's name."""
    import numpy as np

    from board.vision.face import FaceRecognizer
    from webapp import server

    me = np.zeros(128, dtype=np.float32); me[0] = 1.0
    other = np.zeros(128, dtype=np.float32); other[1] = 1.0
    cfg = {"vision": _base_vision_cfg(), "enrolled": [{"id": "p1", "name": "Asha", "role": "resident", "embedding": me}]}
    rec = FaceRecognizer(cfg)
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    boxes = [(50, 100, 300, 500), (700, 100, 300, 500)]
    vectors = {"left": me, "right": other}
    order = iter([])

    def _embed(crop):
        return vectors[next(order)]

    monkeypatch.setattr(rec, "_extract_face_embedding", _embed)
    events = []
    for i in range(4):
        order = iter(["left", "right"])
        events += rec.process(frame, boxes, 10.0 + 2 * i)
    assert [e["data"]["label"] for e in events] == ["resident", "unknown"]
    assert rec.labels_for(boxes) == ["Asha", "unknown"]
    assert rec.labels_for([(400, 600, 50, 50)]) == [None]  # a box never checked has no name
    vectors["left"] = other  # one weak view does not turn a recognised person into a stranger
    order = iter(["left", "right"])
    rec.process(frame, boxes, 30.0)
    assert rec.labels_for(boxes) == ["Asha", "unknown"]

    drawn = []
    monkeypatch.setattr(server.cv2, "putText", lambda img, text, *a, **k: drawn.append(text))
    state = {"live": True, "now": 100.0, "face": {"name": "Asha"},
             "persons": {"at": 100.0, "boxes": [list(b) for b in boxes]},
             "vision": {"at": 100.0, "boxes": [list(b) for b in boxes], "names": ["Asha", "unknown"]}}
    server.draw_overlay(frame.copy(), state)
    assert drawn == ["Asha", "unknown"]
    drawn.clear()
    del state["vision"]  # without per-box names nothing is guessed from the last face seen
    server.draw_overlay(frame.copy(), state)
    assert drawn == ["person", "person"]


def test_one_face_in_two_overlapping_boxes_is_not_a_stranger(monkeypatch):
    """Seen on the Jetson: a second box around the enrolled person announced a stranger (score 0.73)."""
    import numpy as np

    from board.vision.face import FaceRecognizer

    me = np.zeros(128, dtype=np.float32); me[0] = 1.0
    cfg = {"vision": _base_vision_cfg(), "enrolled": [{"id": "p1", "name": "Asha", "role": "resident", "embedding": me}]}
    rec = FaceRecognizer(cfg)
    monkeypatch.setattr(rec, "_extract_face_embedding", lambda crop: me)
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    boxes = [(50, 100, 300, 500), (80, 110, 330, 500)]
    events = [e for i in range(6) for e in rec.process(frame, boxes, 10.0 + 2 * i)]
    assert [e["data"]["label"] for e in events] == ["resident"]
    assert sorted(rec.labels_for(boxes), key=str) == ["Asha", None]
