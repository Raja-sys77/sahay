"""tools/lidar_view.py - Diagnostic viewer and empty-room reference calibrator for 2D LiDAR.

Usage:
  python3 tools/lidar_view.py --source serial --calibrate 50
  python3 tools/lidar_view.py --source file --file tests/data/lidar_sample.jsonl --no-gui
  python3 tools/lidar_view.py --source serial
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from board.io.lidar import LidarProcessor


def load_io_yaml(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return dict(yaml.safe_load(fh) or {})


def _print_scan_summary(idx: int, proc: LidarProcessor, emitted: List[Dict[str, Any]]) -> None:
    clusters = proc.last_clusters
    summary = f"[scan {idx}] clusters={len(clusters)}"
    if clusters:
        details = ", ".join(
            f"(angle={c['angle_deg']:.1f}deg, d={c['nearest_mm']:.0f}mm, w={c['width_mm']:.0f}mm)"
            for c in clusters
        )
        summary += f" [{details}]"
    print(summary)
    for evt in emitted:
        print(f"  EVENT {evt['type']}: {json.dumps(evt['data'])}")


def _render_polar_plot(proc: LidarProcessor) -> None:
    try:
        import matplotlib.pyplot as plt  # type: ignore
    except ImportError as exc:
        raise RuntimeError("matplotlib is required for GUI polar display; pass --no-gui for text output") from exc

    fig, ax = plt.subplots(subplot_kw={"projection": "polar"}, figsize=(7, 7))
    angles_rad = np.radians(np.arange(360) + 0.5)

    if proc.ref_bins is not None:
        ref_valid = np.isfinite(proc.ref_bins)
        ax.scatter(angles_rad[ref_valid], proc.ref_bins[ref_valid], s=8, c="gray", alpha=0.5, label="Reference")

    if proc.last_bins is not None:
        live_valid = np.isfinite(proc.last_bins)
        ax.scatter(angles_rad[live_valid], proc.last_bins[live_valid], s=10, c="tab:blue", label="Live")

    for cl in proc.last_clusters:
        cl_angles = [math.radians(b + 0.5) for b in cl["bins"]]
        cl_dists = [float(proc.last_bins[b]) for b in cl["bins"]] if proc.last_bins is not None else []
        if cl_dists:
            ax.scatter(cl_angles, cl_dists, s=28, c="tab:red")

    ax.set_rmax(proc.lidar_range_mm)
    ax.set_title("SAHAY 2D LiDAR Polar View (mm)")
    ax.legend(loc="upper right")
    plt.tight_layout()
    plt.show()


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SAHAY 2D LiDAR diagnostic viewer & calibrator")
    parser.add_argument("--config", default="config/io.yaml", help="Path to io.yaml")
    parser.add_argument("--source", choices=["serial", "file"], default="file")
    parser.add_argument("--port", help="Override LiDAR serial port")
    parser.add_argument("--ref", default="config/lidar_ref.npy", help="Path to reference .npy")
    parser.add_argument("--file", help="Path to JSONL file of recorded scans when --source file")
    parser.add_argument("--calibrate", type=int, default=0, help="Capture N empty-room scans and save reference")
    parser.add_argument("--no-gui", action="store_true", help="Print text diagnostics without matplotlib window")
    args = parser.parse_args(argv)

    cfg = load_io_yaml(Path(args.config))
    lidar_cfg = dict(cfg.get("lidar", cfg))
    if args.port:
        lidar_cfg["port"] = args.port
    lidar_cfg["ref_path"] = args.ref

    proc = LidarProcessor(lidar_cfg)

    if args.source == "file":
        if not args.file:
            parser.error("--file is required with --source file")
        scans_loaded: List[tuple] = []
        with open(args.file, "r", encoding="utf-8") as fh:
            for line in fh:
                raw = line.strip()
                if not raw:
                    continue
                rec = json.loads(raw)
                scan = rec["scan"] if isinstance(rec, dict) else rec
                ts = rec.get("ts") if isinstance(rec, dict) else None
                scans_loaded.append((scan, ts))

        if args.calibrate > 0:
            cal_scans = [s for s, _ in scans_loaded[: args.calibrate]]
            proc.build_reference(cal_scans, save_path=args.ref)
            print(f"Saved empty-room reference from {len(cal_scans)} scans to {args.ref}")
        elif Path(args.ref).exists():
            proc.load_reference(args.ref)

        for idx, (scan, ts) in enumerate(scans_loaded):
            emitted = proc.process(scan, ts=ts)
            _print_scan_summary(idx, proc, emitted)

        if not args.no_gui and scans_loaded:
            _render_polar_plot(proc)
        return 0

    # Serial mode
    proc.start()
    try:
        if args.calibrate > 0:
            if proc._scan_iter is None:
                print("LiDAR serial stream unavailable.", file=sys.stderr)
                return 1
            cal_scans = []
            for _ in range(args.calibrate):
                raw_scan = next(proc._scan_iter)
                cal_scans.append([(float(pt[1]), float(pt[2]), float(pt[0])) for pt in raw_scan])
            proc.build_reference(cal_scans, save_path=args.ref)
            print(f"Saved empty-room reference from {len(cal_scans)} scans to {args.ref}")
            return 0

        idx = 0
        while True:
            proc.step()
            emitted = proc.events()
            _print_scan_summary(idx, proc, emitted)
            idx += 1
    except KeyboardInterrupt:
        pass
    finally:
        proc.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
