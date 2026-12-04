#!/usr/bin/env python3
"""Tune the floor-change detector (spill layer 1) on the demo spot.

Live window (run on the Jetson desktop, from the checkout root):
    .venv/bin/python tools/tune_spill.py
        r  take a new empty-floor reference     s  save values to config/spill.yaml
        + -  DIFF_T      ] [  PERSIST_S         g f  GLOBAL_CHANGE_FRAC up / down
        q  quit
Without a display (over SSH): add --headless --seconds 60. It takes the reference first,
prints every candidate, and writes the last overlay to logs/tune/.

It runs the same FloorChangeDetector as the runtime, on frames scaled to the io.yaml size.
Stop the runtime first: both need the camera.
"""

from __future__ import annotations

import argparse
import json
import platform as host
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import yaml  # noqa: E402

from board.capture.frame_source import BoardLock, FrameSource  # noqa: E402
from board.vision.spill.floor_change import FloorChangeDetector  # noqa: E402
from common.config import load_all_configs  # noqa: E402

TUNABLE = {"DIFF_T": "diff_t", "PERSIST_S": "persist_s", "GLOBAL_CHANGE_FRAC": "global_change_frac"}
KEYS = {
    "+": ("DIFF_T", 1.0), "=": ("DIFF_T", 1.0), "-": ("DIFF_T", -1.0),
    "]": ("PERSIST_S", 0.5), "[": ("PERSIST_S", -0.5),
    "g": ("GLOBAL_CHANGE_FRAC", 0.05), "f": ("GLOBAL_CHANGE_FRAC", -0.05),
}
LIMITS = {"DIFF_T": (4.0, 120.0), "PERSIST_S": (0.5, 20.0), "GLOBAL_CHANGE_FRAC": (0.1, 0.9)}


def adjust(det: FloorChangeDetector, key: str) -> Optional[str]:
    """Apply a tuning key. Returns the changed config name, or None."""
    if key not in KEYS:
        return None
    name, step = KEYS[key]
    low, high = LIMITS[name]
    setattr(det, TUNABLE[name], round(min(high, max(low, getattr(det, TUNABLE[name]) + step)), 2))
    return name


def save_values(path: Path, values: Dict[str, float], note: str) -> None:
    """Rewrite only the tuned lines of spill.yaml, keeping every other line and comment."""
    text = path.read_text(encoding="utf-8")
    for name, value in values.items():
        text, n = re.subn(rf"(?m)^{name}:.*$", f"{name}: {value:g}  # {note}", text)
        if n != 1:
            raise ValueError(f"expected exactly one '{name}:' line in {path}, found {n}")
    yaml.safe_load(text)
    path.write_text(text, encoding="utf-8")


def overlay(frame: np.ndarray, det: FloorChangeDetector, candidates: List[Any]) -> np.ndarray:
    view = frame.copy()
    for c in candidates:
        x, y, w, h = c.bbox
        cv2.rectangle(view, (x, y), (x + w, y + h), (0, 0, 255), 2)
        cv2.putText(view, f"{c.zone or 'no zone'} {c.area_cm2:.0f}cm2", (x, max(14, y - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)
    blank = np.zeros_like(frame)
    delta, mask = det.last_delta, det.last_mask
    heat = blank if delta is None else cv2.applyColorMap(
        np.clip(delta * (127.0 / det.diff_t), 0, 255).astype(np.uint8), cv2.COLORMAP_JET)
    mask_img = blank if mask is None else cv2.cvtColor(mask.astype(np.uint8) * 255, cv2.COLOR_GRAY2BGR)
    text = (f"DIFF_T={det.diff_t:g}  PERSIST_S={det.persist_s:g}  GLOBAL={det.global_change_frac:g}  "
            f"changed={det.last_global_change_frac:.1%}  {'REF OK' if det.has_reference() else 'taking reference'}")
    cv2.putText(view, text, (8, view.shape[0] - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
    return np.hstack([view, heat, mask_img])


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=["camera", "file"], default="camera")
    ap.add_argument("--path", help="image or frame folder for --source file")
    ap.add_argument("--config-dir", default=str(ROOT / "config"))
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--seconds", type=float, default=60.0, help="headless run time")
    args = ap.parse_args(argv)

    cfg = load_all_configs("demo", args.config_dir)
    cam = cfg.io.camera
    size = (int(cam["width"]), int(cam["height"]))
    det = FloorChangeDetector(cfg, zones_cfg=cfg.zones)
    period = 1.0 / max(0.5, cfg.spill.SPILL_FPS)

    lock = BoardLock(owner="tune_spill")
    if args.source == "camera":
        lock.acquire()
    src = FrameSource(mode=args.source, path=args.path, device=cam["device"], width=size[0],
                      height=size[1], fps=int(cam.get("fps", 30)), fourcc=cam.get("fourcc", "MJPG"),
                      acquire_lock=False, loop=True)
    seen: Dict[str, Dict[str, Any]] = {}
    shown = None
    start = last = time.monotonic()
    stop_wait = __import__("threading").Event()
    try:
        while True:
            frame, ts, _ = src.read()
            now = time.monotonic()
            if frame is not None and now - last >= period:
                last = now
                if (frame.shape[1], frame.shape[0]) != size:
                    frame = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
                ready, gone = det.update(frame, ts=ts)
                for c in ready:
                    if c.hazard_id not in seen:
                        seen[c.hazard_id] = {"zone": c.zone, "area_cm2": c.area_cm2, "persist_s": c.persist_s}
                        print(f"CANDIDATE {c.hazard_id} zone={c.zone} area={c.area_cm2:.0f}cm2", flush=True)
                for hid in gone:
                    if hid in seen:
                        print(f"gone {hid}", flush=True)
                shown = overlay(frame, det, ready)
            if args.headless:
                if now - start >= args.seconds:
                    break
                stop_wait.wait(0.01)
                continue
            if shown is not None:
                cv2.imshow("SAHAY spill tuning: camera | difference | mask", shown)
            key = chr(cv2.waitKey(10) & 0xFF)
            if key == "q":
                break
            if key == "r":
                det = FloorChangeDetector(
                    {**{n: getattr(det, a) for n, a in TUNABLE.items()}, **_rest(cfg)}, zones_cfg=cfg.zones)
                print("taking a new reference: keep the floor empty and step out of view")
            elif key == "s":
                values = {n: float(getattr(det, a)) for n, a in TUNABLE.items()}
                stamp = time.strftime("%Y-%m-%d %H:%M")
                save_values(Path(args.config_dir) / "spill.yaml", values, f"tuned {stamp}, tools/tune_spill.py")
                result = {"platform": _platform(), "test": "tune_spill", "saved": stamp, "values": values,
                          "candidates_seen": seen, "note": "tuning session, not a trial result"}
                out = ROOT / "results" / f"tune_spill_{time.strftime('%Y%m%d_%H%M%S')}.json"
                out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
                print(f"saved {values} and {out.relative_to(ROOT)}")
            else:
                adjust(det, key)
    finally:
        src.close()
        lock.release()
        if not args.headless:
            cv2.destroyAllWindows()
    if args.headless:
        if shown is not None:
            out_dir = ROOT / "logs" / "tune"
            out_dir.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(out_dir / "last_overlay.png"), shown)
        print(f"reference={'yes' if det.has_reference() else 'no'} candidates={len(seen)}")
    return 0


def _rest(cfg: Any) -> Dict[str, Any]:
    """The settings the tuner does not change, for building a fresh detector."""
    s = cfg.spill
    out = {k: getattr(s, k) for k in ("REF_FRAMES", "REF_REFRESH_S", "W_L", "W_AB", "W_GRAD", "PERSON_MASK_EXPAND")}
    area = getattr(cfg.policy.thresholds, "AREA_MIN", None)
    if area is not None:
        out["AREA_MIN"] = area
    return out


def _platform() -> str:
    return "jetson" if Path("/etc/nv_tegra_release").exists() else f"lab-pc ({host.machine()})"


if __name__ == "__main__":
    raise SystemExit(main())
