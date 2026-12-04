"""tools/fit_test/run_fit_test.py - Jetson Orin Nano fit-test runner (§20)"""

from __future__ import annotations
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from common.config import load_all_configs


def _git_commit() -> str:
    try:
        out = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL)
        return out.decode("utf-8").strip()
    except Exception:
        return "unknown"


def _board_label() -> str:
    tegra_rel = "/etc/nv_tegra_release"
    if os.path.exists(tegra_rel):
        return "orin-nano-8gb"
    return "host-offline (Jetson 10.11.58.25 offline)"


def run_fit_checks(profile: str = "demo", config_dir: str = "config", out_path: str = "results/fit_all_together.json") -> Dict[str, Any]:
    cfg = load_all_configs(profile=profile, config_dir=config_dir)
    is_jetson = os.path.exists("/etc/nv_tegra_release")

    measures: Dict[str, Any] = {}
    gates: Dict[str, str] = {}
    notes: List[str] = []

    if not is_jetson:
        notes.append("NOT MEASURED (Jetson 10.11.58.25 offline)")
        gates = {
            "person_fps": "NOT MEASURED",
            "face_ms": "NOT MEASURED",
            "gesture_fps": "NOT MEASURED",
            "vosk_rtf": "NOT MEASURED",
            "ram_free_pct": "NOT MEASURED",
            "thermal": "NOT MEASURED",
        }
    else:
        # On Jetson, verify TensorRT/ONNX assets exist and benchmark available subsystems
        from board.capture.frame_source import FrameSource
        try:
            with FrameSource(mode="camera", width=cfg.io.camera.get("width", 640), height=cfg.io.camera.get("height", 480)) as src:
                t0 = time.monotonic()
                frames = 0
                while (time.monotonic() - t0) < 5.0:
                    frame, _, _ = src.read()
                    if frame is not None:
                        frames += 1
                measures["capture_fps"] = round(frames / max(1e-3, time.monotonic() - t0), 2)
        except Exception as exc:
            notes.append(f"camera_fit_error: {exc}")

    doc: Dict[str, Any] = {
        "test": "fit_all_together",
        "ts": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "git_commit": _git_commit(),
        "board": _board_label(),
        "conditions": {"profile": profile},
        "measures": measures,
        "gates": gates,
        "notes": "; ".join(notes),
        "raw_files": [],
    }
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
    return doc


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run SAHAY Jetson fit test (§20)")
    parser.add_argument("--profile", choices=["demo", "prod"], default="demo")
    parser.add_argument("--config-dir", default="config")
    parser.add_argument("--out", default="results/fit_all_together.json")
    args = parser.parse_args(argv)

    res = run_fit_checks(profile=args.profile, config_dir=args.config_dir, out_path=args.out)
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
