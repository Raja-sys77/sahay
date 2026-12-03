"""tools/capture_spill.py - Spill Dataset Capture Tool (Stage 3 §13.5)

Captures a floor frame from camera/file/shared FrameSource along with a structured
JSON sidecar recording label, liquid type, volume (ml), lighting condition, and
surface type, and optionally extracts Layer 1 candidate crops.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import numpy as np

from board.vision.spill.floor_change import FloorChangeDetector

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None  # type: ignore


def save_image_and_sidecar(
    frame_bgr: np.ndarray,
    output_dir: str,
    label: str,
    liquid: str,
    volume_ml: int,
    light: str,
    surface: str = "matte_tile",
    ref_frame_bgr: Optional[np.ndarray] = None,
    spill_cfg: Optional[Dict[str, Any]] = None,
    zones_cfg: Optional[Any] = None,
) -> Dict[str, Any]:
    """Save frame image, optional Layer 1 candidate crops, and JSON sidecar."""
    os.makedirs(output_dir, exist_ok=True)
    ts = time.time()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    stem = f"{label}_{liquid}_{volume_ml}ml_{light}_{stamp}"

    raw_dir = os.path.join(output_dir, "raw")
    os.makedirs(raw_dir, exist_ok=True)

    if cv2 is not None:
        img_path = os.path.join(raw_dir, f"{stem}.png")
        cv2.imwrite(img_path, frame_bgr)
    else:
        img_path = os.path.join(raw_dir, f"{stem}.npy")
        np.save(img_path, frame_bgr)

    crop_paths: List[str] = []
    if ref_frame_bgr is not None:
        cfg = dict(spill_cfg or {})
        cfg["PERSIST_S"] = 0.0
        l1 = FloorChangeDetector(cfg, zones_cfg=zones_cfg)
        l1.set_reference(ref_frame_bgr, ts=ts - 1.0)
        candidates, _ = l1.update(frame_bgr, person_boxes=[], ts=ts)
        crop_dir = os.path.join(output_dir, "crops", label)
        os.makedirs(crop_dir, exist_ok=True)
        for idx, cand in enumerate(candidates):
            if cv2 is not None:
                cpath = os.path.join(crop_dir, f"{stem}_crop{idx}.png")
                cv2.imwrite(cpath, cand.crop_rgb[..., ::-1])
            else:
                cpath = os.path.join(crop_dir, f"{stem}_crop{idx}.npy")
                np.save(cpath, cand.crop_rgb)
            crop_paths.append(cpath)

    sidecar = {
        "stem": stem,
        "timestamp": ts,
        "label": label,
        "liquid": liquid,
        "volume_ml": int(volume_ml),
        "light": light,
        "surface": surface,
        "image_path": img_path,
        "crop_paths": crop_paths,
    }
    meta_path = os.path.join(raw_dir, f"{stem}.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(sidecar, f, indent=2)
    sidecar["sidecar_path"] = meta_path
    return sidecar


def _read_frame(source: str, path: Optional[str]) -> np.ndarray:
    if source == "file":
        if not path:
            raise ValueError("--path is required when --source file")
        if path.endswith(".npy"):
            return np.load(path)
        if cv2 is None:
            raise RuntimeError("cv2 is required to read image/video files")
        img = cv2.imread(path)
        if img is None:
            raise FileNotFoundError(f"Could not read frame from {path}")
        return img

    from board.capture.frame_source import FrameSource

    fs = FrameSource(mode=source, path=path)
    if hasattr(fs, "start"):
        fs.start()
    try:
        frame, _ = fs.read()
        if frame is None:
            raise RuntimeError(f"No frame available from FrameSource(mode={source})")
        return frame
    finally:
        if hasattr(fs, "stop"):
            fs.stop()


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Capture labeled spill frames + JSON sidecar (§13.5).")
    parser.add_argument("--label", required=True, choices=["liquid", "object", "shadow_light"])
    parser.add_argument("--liquid", default="water", help="Substance or item name")
    parser.add_argument("--volume", type=int, default=50, help="Volume in ml (0 for non-liquid)")
    parser.add_argument("--light", default="day", choices=["day", "evening"])
    parser.add_argument("--surface", default="matte_tile")
    parser.add_argument("--source", default="camera", choices=["camera", "file", "shared"])
    parser.add_argument("--path", default=None, help="Input file path for --source file")
    parser.add_argument("--ref", default=None, help="Optional empty-floor reference frame path")
    parser.add_argument("--out-dir", default="data/spill", help="Output dataset root")
    args = parser.parse_args(argv)

    frame = _read_frame(args.source, args.path)
    ref_frame = _read_frame("file", args.ref) if args.ref else None
    sidecar = save_image_and_sidecar(
        frame_bgr=frame,
        output_dir=args.out_dir,
        label=args.label,
        liquid=args.liquid,
        volume_ml=args.volume,
        light=args.light,
        surface=args.surface,
        ref_frame_bgr=ref_frame,
    )
    print(json.dumps(sidecar))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
