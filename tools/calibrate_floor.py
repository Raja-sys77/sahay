"""tools/calibrate_floor.py - Floor Homography Calibration Tool (Stage 3 §13.3)

Computes a 3x3 projective homography mapping camera pixels (u, v) to floor
coordinates (x, y) in mm from 4 taped floor markers, verifies reprojection
error on check points (target mean <= 30 mm, max <= 60 mm), updates
config/zones.yaml, and writes results/calib_<ts>.json.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import yaml

from board.grounding.homography import PlanarHomography

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None  # type: ignore


def compute_calibration(
    image_pts: List[Tuple[float, float]],
    floor_pts_mm: List[Tuple[float, float]],
    check_img_pts: Optional[List[Tuple[float, float]]] = None,
    check_floor_pts_mm: Optional[List[Tuple[float, float]]] = None,
) -> Dict[str, Any]:
    """Compute homography H (image -> floor mm) and reprojection error statistics."""
    if len(image_pts) < 4 or len(image_pts) != len(floor_pts_mm):
        raise ValueError("At least 4 matching (image, floor_mm) point pairs are required")

    if cv2 is not None:
        src = np.asarray(image_pts, dtype=np.float64)
        dst = np.asarray(floor_pts_mm, dtype=np.float64)
        h_mat, _ = cv2.findHomography(src, dst, method=0)
        if h_mat is None:
            raise RuntimeError("cv2.findHomography failed to solve homography")
        homo = PlanarHomography(h_mat)
    else:
        homo, _ = PlanarHomography.compute_from_points(image_pts, floor_pts_mm)

    eval_img = check_img_pts if check_img_pts else image_pts
    eval_flr = check_floor_pts_mm if check_floor_pts_mm else floor_pts_mm
    if len(eval_img) != len(eval_flr):
        raise ValueError("check_img_pts and check_floor_pts_mm must have equal length")

    errors_mm: List[float] = []
    for (u, v), (fx, fy) in zip(eval_img, eval_flr):
        pred = homo.pixel_to_floor(u, v)
        errors_mm.append(round(float(math.hypot(pred.x - fx, pred.y - fy)), 3))

    mean_err = round(float(np.mean(errors_mm)), 3) if errors_mm else 0.0
    max_err = round(float(np.max(errors_mm)), 3) if errors_mm else 0.0

    return {
        "homography": homo.to_list(),
        "reprojection_mm": {"mean": mean_err, "max": max_err},
        "errors_mm": errors_mm,
        "within_target": bool(mean_err <= 30.0 and max_err <= 60.0),
    }


def update_zones_yaml(
    zones_path: str,
    calibration_id: str,
    image_size: Tuple[int, int],
    floor_markers_mm: List[List[float]],
    homography: List[List[float]],
    reprojection_mm: Dict[str, float],
) -> None:
    """Update calibration fields inside config/zones.yaml while preserving zones."""
    if os.path.exists(zones_path):
        with open(zones_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    else:
        data = {}

    data["calibration_id"] = calibration_id
    data["image_size"] = [int(image_size[0]), int(image_size[1])]
    data["floor_markers_mm"] = floor_markers_mm
    data["homography"] = homography
    data["reprojection_mm"] = reprojection_mm

    with open(zones_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, sort_keys=False)


def _grab_frame(cam: Dict[str, Any], warmup: int = 15) -> np.ndarray:
    """One frame from the configured camera, after a few frames for auto exposure."""
    cap = cv2.VideoCapture(cam["device"])
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*str(cam.get("fourcc", "MJPG"))))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, int(cam["width"]))
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(cam["height"]))
    frame = None
    for _ in range(warmup):
        ok, got = cap.read()
        if ok:
            frame = got
    cap.release()
    if frame is None:
        raise RuntimeError(f"Failed to capture a frame from camera {cam['device']}")
    return frame


def _interactive_click_points(
    frame_bgr: np.ndarray,
    prompts: List[str],
    window_name: str = "SAHAY Floor Calibration",
) -> List[Tuple[float, float]]:
    if cv2 is None:
        raise RuntimeError("OpenCV (cv2) is required for interactive clicking; pass --points-json")

    clicked: List[Tuple[float, float]] = []
    display = frame_bgr.copy()

    def _on_mouse(event: int, x: int, y: int, _flags: int, _param: Any) -> None:
        if event == cv2.EVENT_LBUTTONDOWN and len(clicked) < len(prompts):
            clicked.append((float(x), float(y)))
            cv2.circle(display, (x, y), 5, (0, 255, 0), -1)
            cv2.putText(
                display,
                str(len(clicked)),
                (x + 8, y - 8),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 0),
                2,
            )

    cv2.namedWindow(window_name)
    cv2.setMouseCallback(window_name, _on_mouse)
    try:
        while len(clicked) < len(prompts):
            view = display.copy()
            msg = f"Click {len(clicked) + 1}/{len(prompts)}: {prompts[len(clicked)]}"
            cv2.putText(view, msg, (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 220, 255), 2)
            cv2.imshow(window_name, view)
            key = cv2.waitKey(20) & 0xFF
            if key == 27:  # ESC
                raise KeyboardInterrupt("Calibration cancelled by user")
    finally:
        cv2.destroyWindow(window_name)
    return clicked


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Calibrate camera-to-floor homography (§13.3).")
    parser.add_argument("--zones", default="config/zones.yaml", help="Path to zones.yaml")
    parser.add_argument("--points-json", default=None, help="JSON file with image_pts, floor_pts_mm, and optional check points")
    parser.add_argument("--image", default=None, help="Image path for interactive point selection")
    parser.add_argument("--io", default="config/io.yaml", help="io.yaml with the camera device and frame size")
    parser.add_argument("--check-mm", nargs="*", default=[], metavar="X,Y",
                        help="floor positions of extra markers, clicked after the 4 corners; the error is measured on them")
    parser.add_argument("--floor-type", default="matte_tile", help="Floor material description")
    parser.add_argument("--light-sources", default="indoor_led", help="Lighting description")
    parser.add_argument("--out-dir", default="results", help="Directory for calib_<ts>.json")
    args = parser.parse_args(argv)

    ts_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    calibration_id = f"calib_{ts_str}"

    if args.points_json:
        with open(args.points_json, "r", encoding="utf-8") as f:
            pts_cfg = json.load(f)
        img_pts = [tuple(map(float, p)) for p in pts_cfg["image_pts"]]
        flr_pts = [tuple(map(float, p)) for p in pts_cfg["floor_pts_mm"]]
        chk_img = [tuple(map(float, p)) for p in pts_cfg.get("check_img_pts", [])] or None
        chk_flr = [tuple(map(float, p)) for p in pts_cfg.get("check_floor_pts_mm", [])] or None
        img_size = tuple(int(v) for v in pts_cfg.get("image_size", [640, 480]))
    else:
        if cv2 is None:
            raise RuntimeError("cv2 not installed; provide --points-json for headless calibration")
        with open(args.io, "r", encoding="utf-8") as f:
            cam = yaml.safe_load(f)["camera"]
        if args.image:
            frame = cv2.imread(args.image)
            if frame is None:
                raise FileNotFoundError(f"Could not read image: {args.image}")
        else:
            frame = _grab_frame(cam)
        # Click in the same pixel space the runtime uses
        size = (int(cam["width"]), int(cam["height"]))
        if (frame.shape[1], frame.shape[0]) != size:
            frame = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
        img_size = (frame.shape[1], frame.shape[0])
        flr_pts = [(0.0, 0.0), (1500.0, 0.0), (1500.0, 1500.0), (0.0, 1500.0)]
        chk_flr = [tuple(float(v) for v in c.split(",")) for c in args.check_mm] or None
        clicks = _interactive_click_points(
            frame, [f"marker {p} mm" for p in flr_pts] + [f"CHECK marker {p} mm" for p in (chk_flr or [])]
        )
        img_pts = clicks[: len(flr_pts)]
        chk_img = clicks[len(flr_pts):] or None

    result = compute_calibration(img_pts, flr_pts, chk_img, chk_flr)
    # Four points fit a homography exactly, so their own error says nothing about accuracy.
    result["verified_on_check_points"] = bool(chk_img) or len(img_pts) > 4
    if not result["verified_on_check_points"]:
        result["within_target"] = None
        print("WARNING: no check markers (--check-mm), so the reprojection error is not a measurement")
    update_zones_yaml(
        zones_path=args.zones,
        calibration_id=calibration_id,
        image_size=(img_size[0], img_size[1]),
        floor_markers_mm=[[float(x), float(y)] for x, y in flr_pts],
        homography=result["homography"],
        reprojection_mm=result["reprojection_mm"],
    )

    os.makedirs(args.out_dir, exist_ok=True)
    out_path = os.path.join(args.out_dir, f"calib_{ts_str}.json")
    report = {
        "calibration_id": calibration_id,
        "timestamp_utc": ts_str,
        "unix_ts": time.time(),
        "floor_type": args.floor_type,
        "light_sources": args.light_sources,
        "image_size": list(img_size),
        "floor_markers_mm": [[float(x), float(y)] for x, y in flr_pts],
        "image_markers_px": [[float(u), float(v)] for u, v in img_pts],
        **result,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(json.dumps({"zones_updated": args.zones, "report": out_path, **result["reprojection_mm"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
