#!/usr/bin/env python3
"""tools/bringup/check_face_models.py - Can this machine's OpenCV load and run the face models?

Checks each YuNet detector given with cv2.FaceDetectorYN at the frame sizes p_vision uses and at
odd person-crop sizes (face.py calls setInputSize with the crop size), and SFace with
cv2.FaceRecognizerSF. Uses one image (no faces need to be present: this checks the model runs,
not detection quality). Writes the raw outcome to results/face_model_compat_<UTC time>.json.

Example (on the Jetson):
  python3 tools/bringup/check_face_models.py \
      --yunet models/face/face_detection_yunet_2022mar.onnx models/face/face_detection_yunet_2023mar.onnx \
      --sface models/face/face_recognition_sface_2021dec.onnx \
      --image evidence/captures/sample_camera_frame.jpg
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import socket
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

FRAME_SIZES: List[Tuple[int, int]] = [(320, 240), (640, 480), (640, 640), (1280, 720)]
CROP_SIZES: List[Tuple[int, int]] = [(137, 211), (61, 97), (203, 359), (17, 23)]


def _platform() -> str:
    return "jetson" if os.path.exists("/etc/nv_tegra_release") else "lab-pc"


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _try_detect(cv2: Any, det: Any, img: Any, size: Tuple[int, int]) -> Dict[str, Any]:
    w, h = size
    try:
        det.setInputSize((w, h))
        t0 = time.perf_counter()
        _, faces = det.detect(cv2.resize(img, (w, h)))
        ms = (time.perf_counter() - t0) * 1000.0
        cols = None if faces is None else int(faces.shape[1])
        return {"size": [w, h], "ok": True, "faces": 0 if faces is None else int(len(faces)),
                "row_columns": cols, "ms_single_call": round(ms, 2)}
    except Exception as exc:
        return {"size": [w, h], "ok": False, "error": f"{type(exc).__name__}: {str(exc).strip()[:300]}"}


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--yunet", nargs="+", required=True, help="YuNet ONNX model(s) to check")
    ap.add_argument("--sface", required=True, help="SFace ONNX model")
    ap.add_argument("--image", required=True, help="Any BGR image readable by cv2.imread")
    ap.add_argument("--sweep", nargs=2, type=int, metavar=("MIN_PX", "MAX_PX"), default=None,
                    help="also sweep one side from MIN_PX to MAX_PX with the other side fixed at 200 px "
                         "(width and height separately) to find the smallest size detect() accepts")
    ap.add_argument("--out-dir", default="results")
    args = ap.parse_args(argv)

    import cv2  # type: ignore

    img = cv2.imread(args.image)
    if img is None:
        print(f"ERROR: cannot read image {args.image}", file=sys.stderr)
        return 2

    out: Dict[str, Any] = {
        "check": "face_model_compat",
        "platform": _platform(),
        "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "host": socket.gethostname(),
        "uname": " ".join(platform.uname()),
        "python": platform.python_version(),
        "cv2_version": cv2.__version__,
        "cv2_file": os.path.abspath(cv2.__file__),
        "image": {"path": os.path.abspath(args.image), "shape": list(img.shape)},
        "note": "Checks that the models load and detect() runs. Detection quality on real faces is NOT MEASURED here.",
        "yunet": [],
    }
    if os.path.exists("/etc/nv_tegra_release"):
        with open("/etc/nv_tegra_release", encoding="utf-8") as f:
            out["nv_tegra_release"] = f.readline().strip()

    for path in args.yunet:
        entry: Dict[str, Any] = {"model": os.path.abspath(path), "sha256": _sha256(path)}
        try:
            det = cv2.FaceDetectorYN.create(path, "", FRAME_SIZES[1], 0.6, 0.3, 5000)
            entry["create_ok"] = True
        except Exception as exc:
            entry["create_ok"] = False
            entry["create_error"] = f"{type(exc).__name__}: {str(exc).strip()[:300]}"
            out["yunet"].append(entry)
            continue
        entry["frame_sizes"] = [_try_detect(cv2, det, img, s) for s in FRAME_SIZES]
        entry["crop_sizes"] = [_try_detect(cv2, det, img, s) for s in CROP_SIZES]
        entry["all_sizes_ok"] = all(r["ok"] for r in entry["frame_sizes"] + entry["crop_sizes"])
        if args.sweep:
            lo, hi = args.sweep
            sweep: Dict[str, Any] = {"fixed_other_side_px": 200}
            for side in ("width", "height"):
                rows = []
                for px in range(lo, hi + 1):
                    size = (px, 200) if side == "width" else (200, px)
                    r = _try_detect(cv2, det, img, size)
                    rows.append({"px": px, "ok": r["ok"], "error": r.get("error")})
                sweep[side] = rows
                fails = [r["px"] for r in rows if not r["ok"]]
                sweep[f"{side}_max_failing_px"] = max(fails) if fails else None
                sweep[f"{side}_min_ok_px"] = min((r["px"] for r in rows if r["ok"]), default=None)
            entry["sweep"] = sweep
        out["yunet"].append(entry)

    sface: Dict[str, Any] = {"model": os.path.abspath(args.sface), "sha256": _sha256(args.sface)}
    try:
        rec = cv2.FaceRecognizerSF.create(args.sface, "")
        feat = rec.feature(cv2.resize(img, (112, 112)))
        sface.update({"create_ok": True, "feature_shape": list(feat.shape)})
    except Exception as exc:
        sface.update({"create_ok": False, "error": f"{type(exc).__name__}: {str(exc).strip()[:300]}"})
    out["sface"] = sface

    os.makedirs(args.out_dir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    path = os.path.join(args.out_dir, f"face_model_compat_{stamp}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
        f.write("\n")
    print(json.dumps(out, indent=2))
    print(f"wrote {os.path.abspath(path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
