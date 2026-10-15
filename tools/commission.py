"""tools/commission.py - Spatial Grounding Commissioning CLI Tool

Used to calibrate camera-to-floor homography and mark 12 ground reference points.
Exports calibration parameters and zone definitions to config/zones.yaml.
"""

from __future__ import annotations
import argparse
import yaml
import sys
from typing import List, Tuple, Dict, Any


def generate_commissioning_template(output_path: str = "config/zones.yaml"):
    template = {
        "camera": {
            "height_mm": 1200.0,
            "pitch_deg": 35.0,
            "resolution": [1920, 1080]
        },
        "reference_points_12": [
            {"id": i, "u": 100 * i, "v": 200, "floor_x_mm": float(500 * (i % 4)), "floor_y_mm": float(1000 * (i // 4))}
            for i in range(1, 13)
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
    print(f"Commissioning template successfully written to {output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SAHAY Spatial Grounding Commissioning Tool")
    parser.add_argument("--export-template", action="store_true", help="Export default calibration template")
    parser.add_argument("--output", type=str, default="config/zones.yaml", help="Output YAML path")
    args = parser.parse_args()

    if args.export_template:
        generate_commissioning_template(args.output)
    else:
        print("Run with --export-template to initialize default calibration map.")
