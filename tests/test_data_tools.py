"""Tests for Worker C Data Tooling and Homography Noise Fitting.
Verifies:
- Data capture sidecar generation
- Dataset split holding out 1 surface and 1 lighting condition (Master Brief 9.2)
- Evaluation metrics calculation
- 8-point noisy homography fit reporting error on 4 held-out points
"""

import pytest
import numpy as np
from tools.capture import DataCaptureSession
from tools.data.split_and_eval import DatasetSplitter
from board.grounding.homography import PlanarHomography

def test_data_capture_sidecar(tmp_path):
    session = DataCaptureSession(output_dir=str(tmp_path))
    meta = session.create_metadata_sidecar(
        frame_id="frame_001",
        surface="vitrified_tile",
        lighting="bright_daylight",
        liquid="water",
        volume_ml=200,
        is_confounder=False
    )
    assert meta["frame_id"] == "frame_001"
    assert meta["volume_ml"] == 200
    assert meta["status"] == "CAPTURED_RAW"

def test_dataset_split_and_eval():
    splitter = DatasetSplitter(held_out_surface="cement_red_oxide", held_out_lighting="warm_bulb_night")
    samples = [
        {"frame_id": "f1", "surface": "vitrified_tile", "lighting": "bright_daylight", "liquid": "water"},
        {"frame_id": "f2", "surface": "cement_red_oxide", "lighting": "bright_daylight", "liquid": "tea"},
        {"frame_id": "f3", "surface": "vitrified_tile", "lighting": "warm_bulb_night", "liquid": "oil"},
        {"frame_id": "f4", "surface": "matte_ceramic", "lighting": "overcast", "liquid": "none", "is_confounder": True}
    ]
    train, test = splitter.split_dataset(samples)
    assert len(train) == 2
    assert len(test) == 2
    assert all(s["surface"] == "cement_red_oxide" or s["lighting"] == "warm_bulb_night" for s in test)

    preds = [
        {"frame_id": "f2", "has_hazard": True},
        {"frame_id": "f3", "has_hazard": False}
    ]
    metrics = splitter.evaluate_metrics(test, preds)
    assert metrics["total_test_frames"] == 2
    assert metrics["tp"] == 1
    assert metrics["fn"] == 1
    assert metrics["recall"] == 0.5

def test_homography_8_point_noise_fit_and_4_held_out():
    """Fit homography with 8 points with synthetic noise; evaluate on 4 held-out points.
    Validates reprojection error reporting in mm.
    """
    # 8 training points (corners and midpoints of a 4m x 4m room)
    train_flr = [
        (500.0, 500.0), (2000.0, 500.0), (3500.0, 500.0),
        (500.0, 2000.0), (3500.0, 2000.0),
        (500.0, 3500.0), (2000.0, 3500.0), (3500.0, 3500.0)
    ]
    # Synthetic camera mapping with slight 0.5px noise
    np.random.seed(42)
    train_img = [(x * 0.4 + 100.0 + np.random.normal(0, 0.2), y * 0.3 + 50.0 + np.random.normal(0, 0.2)) for x, y in train_flr]

    homo, train_err = PlanarHomography.compute_from_points(train_img, train_flr)
    assert train_err > 0.0  # Real noise prevents 0.000 mm

    # 4 held-out test points
    test_flr = [(1000.0, 1000.0), (3000.0, 1000.0), (3000.0, 3000.0), (1000.0, 3000.0)]
    test_img = [(x * 0.4 + 100.0, y * 0.3 + 50.0) for x, y in test_flr]

    test_errors = []
    for (u, v), (x, y) in zip(test_img, test_flr):
        pred = homo.pixel_to_floor(u, v)
        err = np.hypot(pred.x - x, pred.y - y)
        test_errors.append(err)

    mean_held_out_err = np.mean(test_errors)
    assert mean_held_out_err < 15.0  # Sub-15mm error across 4 held-out points


def test_enrolment_skips_frames_where_the_nearest_face_is_ambiguous():
    import numpy as np

    from tools.enroll_face import _extract_high_conf_embedding

    class Det:
        def __init__(self, widths):
            self.rows = np.array([[0, 0, w, w] + [0] * 10 + [0.99] for w in widths], dtype=np.float32)

        def setInputSize(self, size):
            pass

        def detect(self, frame):
            return 1, self.rows

    class Rec:
        def alignCrop(self, frame, face):
            return face

        def feature(self, face):
            return np.ones((1, 128), dtype=np.float32)

    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    assert _extract_high_conf_embedding(frame, Det([100, 80]), Rec())[0] is None
    assert _extract_high_conf_embedding(frame, Det([160, 80]), Rec())[0] is not None
