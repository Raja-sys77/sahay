#!/usr/bin/env python3
"""Run the real runtime for a fixed time on the Jetson and save what the boot self-test did.

Run ON THE JETSON from /home/orin/sahay-stage3:
    .venv/bin/python tools/bringup/boot_check.py                 # live camera and microphone
    .venv/bin/python tools/bringup/boot_check.py --image F.jpg   # saved image; camera and mic NOT tested
Writes results/boot_selftest_<timestamp>.json from the audit records this run added.
"""

from __future__ import annotations

import argparse
import json
import platform
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def audit_lines() -> list:
    out = []
    for path in sorted((ROOT / "logs").glob("audit_*.jsonl")):
        out += path.read_text(encoding="utf-8").splitlines()
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--image", help="use this saved image as the frame source")
    ap.add_argument("--seconds", type=float, default=60.0)
    args = ap.parse_args()

    cmd = [sys.executable, "-m", "board.runtime.main", "--profile", "demo", "--no-esp32", "--no-lidar"]
    if args.image:
        cmd += ["--source", "file", "--path", args.image]
    (ROOT / "logs").mkdir(exist_ok=True)
    seen = len(audit_lines())
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = ROOT / "logs" / f"boot_{stamp}.log"
    shutdown = "clean"
    with open(log_path, "w", encoding="utf-8") as log:
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            proc.wait(timeout=args.seconds)
            shutdown = "exited early"
        except subprocess.TimeoutExpired:
            import os

            os.killpg(proc.pid, signal.SIGINT)  # what Ctrl+C in a terminal does
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
                shutdown = "HUNG: killed after 30 s"

    records = [json.loads(line) for line in audit_lines()[seen:]]
    checks = {r["check"]: {"ok": r["ok"], "detail": r.get("detail", "")} for r in records if r.get("event") == "boot_check"}
    skipped = [r.get("check") for r in records if r.get("event") == "boot_check_skipped"]
    safe_idle = [r.get("result") for r in records if r.get("action") in ("enter_safe_idle", "safe_idle_cleared")
                 or r.get("event") == "safe_idle_cleared"]
    result = {
        "platform": "jetson",
        "test": "boot_selftest",
        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "uname": " ".join(platform.uname()[:3]),
        "commit": (ROOT / ".synced_commit").read_text().strip() if (ROOT / ".synced_commit").exists() else "unknown",
        "frame_source": f"saved image {args.image} (camera and microphone NOT tested)" if args.image else "live camera",
        "command": " ".join(cmd[1:]),
        "run_s": args.seconds,
        "shutdown": shutdown,
        "boot_checks": checks,
        "boot_checks_skipped": skipped,
        "safe_idle_records": safe_idle,
        "exit_code": proc.returncode,
        "log": str(log_path.relative_to(ROOT)),
    }
    (ROOT / "results").mkdir(exist_ok=True)
    out = ROOT / "results" / f"boot_selftest_{stamp}.json"
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    print(f"saved {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
