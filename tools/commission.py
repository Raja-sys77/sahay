"""tools/commission.py - Spatial Grounding Commissioning CLI Tool

Used to calibrate camera-to-floor homography and mark ground reference points.
Computes planar homography using pure NumPy DLT and exports calibration parameters
and zone definitions to config/zones.yaml.
"""

from __future__ import annotations
import argparse
import yaml
import sys
from typing import List, Tuple, Dict, Any
from board.grounding.homography import PlanarHomography


def calibrate_camera_homography(
    image_points: List[Tuple[float, float]],
    floor_points_mm: List[Tuple[float, float]]
) -> Tuple[PlanarHomography, float]:
    """Calibrate homography from point correspondences and report mean reprojection error."""
    homography, mean_err = PlanarHomography.compute_from_points(image_points, floor_points_mm)
    return homography, mean_err


def generate_commissioning_template(output_path: str = "config/zones.yaml"):
    # Default 4 synthetic floor calibration points
    # Camera at ~1.8m height overlooking 4m x 4m area
    img_pts = [(480.0, 720.0), (1440.0, 720.0), (1200.0, 360.0), (720.0, 360.0)]
    flr_pts = [(500.0, 1000.0), (3500.0, 1000.0), (3500.0, 3500.0), (500.0, 3500.0)]
    
    homo, err_mm = calibrate_camera_homography(img_pts, flr_pts)

    template = {
        "camera": {
            "height_mm": 1800.0,
            "pitch_deg": 35.0,
            "resolution": [1920, 1080],
            "camera_homography": homo.to_list(),
            "mean_reprojection_error_mm": err_mm
        },
        "calibration_points": [
            {"u": u, "v": v, "floor_x_mm": x, "floor_y_mm": y}
            for (u, v), (x, y) in zip(img_pts, flr_pts)
        ],
        "zones": {
            "doorway": {
                "polygon": [[0.0, 0.0], [1500.0, 0.0], [1500.0, 1500.0], [0.0, 1500.0]],
                "spoken_name": "near the door"
            },
            "dining_table": {
                "polygon": [[2000.0, 1000.0], [3500.0, 1000.0], [3500.0, 2500.0], [2000.0, 2500.0]],
                "spoken_name": "around the dining table"
            }
        },
        "exclusion_zones": [
            {
                "zone_id": "pooja_shrine",
                "polygon": [[3500.0, 0.0], [4500.0, 0.0], [4500.0, 1000.0], [3500.0, 1000.0]],
                "reason": "Sacred area - no automated cleaning or alarms"
            }
        ]
    }
    with open(output_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(template, f, sort_keys=False)
    print(f"Commissioning template successfully written to {output_path} (reprojection error: {err_mm} mm)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SAHAY Spatial Grounding Commissioning Tool")
    parser.add_argument("--export-template", action="store_true", help="Export default calibration template")
    parser.add_argument("--output", type=str, default="config/zones.yaml", help="Output YAML path")
    args = parser.parse_args()

    if args.export_template:
        generate_commissioning_template(args.output)
    else:
        print("Run with --export-template to initialize default calibration map.")
