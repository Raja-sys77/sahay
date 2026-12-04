"""tools/run_trials.py - Interactive/CLI trial logger writing Stage 3 §21.8 JSON files"""

from __future__ import annotations
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _git_commit() -> str:
    try:
        out = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL)
        return out.decode("utf-8").strip()
    except Exception:
        return "unknown"


def _platform() -> str:
    """'jetson' only when run on the board (JetPack writes /etc/nv_tegra_release)."""
    return "jetson" if os.path.exists("/etc/nv_tegra_release") else "lab-pc"


def create_trial_document(
    test_name: str,
    owner: str,
    profile: str,
    conditions: Dict[str, Any],
    trials: List[Dict[str, Any]],
) -> Dict[str, Any]:
    now_iso = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    passed = sum(1 for t in trials if t.get("valid", True) and t.get("pass") is True)
    failed = sum(1 for t in trials if t.get("valid", True) and t.get("pass") is False)
    invalid = sum(1 for t in trials if not t.get("valid", True))
    return {
        "test": test_name,
        "platform": _platform(),
        "owner": owner,
        "ts_start": now_iso,
        "git_commit": _git_commit(),
        "profile": profile,
        "conditions": conditions,
        "trials": trials,
        "summary": {
            "pass": passed,
            "fail": failed,
            "invalid": invalid,
        },
    }


def run_interactive(test_name: str, owner: str, profile: str, count: int) -> Dict[str, Any]:
    print(f"SAHAY Trial Runner: test={test_name} owner={owner} profile={profile} count={count}")
    floor = input("Floor surface [matte tile]: ").strip() or "matte tile"
    light = input("Lighting [day/evening/dark]: ").strip() or "day"
    fan = input("Fan on? [y/N]: ").strip().lower() == "y"
    dist = input("Distance (m) [2.0]: ").strip() or "2.0"

    conditions = {
        "floor": floor,
        "light": light,
        "fan": fan,
        "distance_m": float(dist),
    }
    trials: List[Dict[str, Any]] = []
    for n in range(1, count + 1):
        raw_in = input(f"[{n}/{count}] Input note: ").strip()
        expected = input(f"[{n}/{count}] Expected: ").strip()
        result_note = input(f"[{n}/{count}] Observed result: ").strip()
        passed = input(f"[{n}/{count}] Pass? [y/n/invalid]: ").strip().lower()
        valid = passed != "invalid"
        note = ""
        if not valid:
            note = input("Reason invalid: ").strip()
        trials.append({
            "n": n,
            "input": {"description": raw_in},
            "expected": expected,
            "result": {"observed": result_note},
            "pass": passed == "y",
            "valid": valid,
            "note": note,
        })
    return create_trial_document(test_name, owner, profile, conditions, trials)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Record Stage 3 hardware trials to results/")
    parser.add_argument("--test", required=True, help="Trial identifier e.g. spill_real")
    parser.add_argument("--owner", required=True, help="Workstream owner W1..W5")
    parser.add_argument("--profile", choices=["demo", "prod"], default="demo")
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--out", default=None, help="Output JSON path (default results/<test>.json)")
    parser.add_argument("--from-json", default=None, help="Optional pre-recorded trials JSON list")
    args = parser.parse_args(argv)

    if args.from_json:
        with open(args.from_json, "r", encoding="utf-8") as f:
            payload = json.load(f)
        doc = create_trial_document(
            args.test,
            args.owner,
            args.profile,
            payload.get("conditions", {}),
            payload.get("trials", []),
        )
    else:
        doc = run_interactive(args.test, args.owner, args.profile, args.count)

    out_path = args.out or os.path.join("results", f"{args.test}.json")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
    print(f"Saved trial results to {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
