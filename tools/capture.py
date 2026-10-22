"""tools/capture.py - Hazard Data Capture Tool (Master Brief 9.1)

Status: WRITTEN, NOT RUN.
Requires human to stage spills safely on an agreed floor surface.
Records synchronized video frames with metadata sidecar:
- Surface: vitrified tile (glossy), matte ceramic, cement/red-oxide, rug edge
- Lighting: bright daylight, overcast daylight, warm bulb at night
- Liquid: water, tea with milk, plain milk, cooking oil, fizzy drink
- Volume: 50ml, 200ml, 500ml
- Confounders: sun patches, shadows, dark mats, glossy magazine, wet footprint, reflective bowl
"""

from __future__ import annotations
import json
import time
import os
from typing import Dict, Any


class DataCaptureSession:
    def __init__(self, output_dir: str = "data/raw"):
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)
        self.status = "WRITTEN, NOT RUN (Awaiting human safe spill staging)"

    def create_metadata_sidecar(
        self,
        frame_id: str,
        surface: str,
        lighting: str,
        liquid: str,
        volume_ml: int,
        is_confounder: bool = False,
        confounder_type: str = "none"
    ) -> Dict[str, Any]:
        """Create structured JSON sidecar for recorded frame."""
        metadata = {
            "frame_id": frame_id,
            "timestamp": time.time(),
            "surface": surface,
            "lighting": lighting,
            "liquid": liquid,
            "volume_ml": volume_ml,
            "is_confounder": is_confounder,
            "confounder_type": confounder_type,
            "status": "CAPTURED_RAW"
        }
        path = os.path.join(self.output_dir, f"{frame_id}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2)
        return metadata
