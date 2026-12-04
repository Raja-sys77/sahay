"""tools/show_audit.py - Large-text terminal viewer for SAHAY audit logs (§8.5, §11.5)"""

from __future__ import annotations
import argparse
import glob
import json
import os
import sys
from typing import Any, Dict, List, Optional


def find_latest_audit_log(log_dir: str = "logs") -> Optional[str]:
    files = sorted(glob.glob(os.path.join(log_dir, "audit_*.jsonl")))
    return files[-1] if files else None


def load_entries(log_path: str, last_n: int = 10) -> List[Dict[str, Any]]:
    if not os.path.exists(log_path):
        return []
    rows: List[Dict[str, Any]] = []
    with open(log_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return rows[-last_n:] if last_n > 0 else rows


def format_audit_rows(rows: List[Dict[str, Any]], big: bool = False) -> str:
    if not rows:
        return "NO AUDIT RECORDS FOUND."

    profiles = {r.get("profile") for r in rows if r.get("profile")}
    lines: List[str] = []
    if "demo" in profiles:
        lines.append("=== DEMO PROFILE (shortened timers) ===")
    elif profiles:
        lines.append(f"=== PROFILE: {', '.join(sorted(str(p) for p in profiles))} ===")

    for r in rows:
        ts = str(r.get("ts", ""))
        ts_short = ts[11:19] if len(ts) >= 19 else ts
        rule = r.get("rule", "-")
        tier = r.get("tier", "-")
        zone = r.get("zone") or "-"
        action = r.get("action") or r.get("event") or "-"
        outcome = r.get("outcome") or r.get("result") or "-"
        by = r.get("confirmed_by") or "-"
        ok = r.get("executed")
        lat = r.get("latency_ms") or {}
        lat_str = ""
        if isinstance(lat, dict) and lat:
            lat_str = " " + " ".join(f"{k}={int(v)}ms" for k, v in lat.items())

        if big:
            lines.append(
                f"[{ts_short}]  T{tier} R{rule}  |  {action.upper()} ({zone})  ->  "
                f"{str(outcome).upper()}  by={by}  ok={ok}{lat_str}"
            )
            lines.append("-" * 78)
        else:
            lines.append(
                f"{ts_short} T{tier} R{rule} zone={zone} action={action} "
                f"outcome={outcome} by={by} ok={ok}{lat_str}"
            )
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Display SAHAY audit log records")
    parser.add_argument("--last", type=int, default=10, help="Number of recent records")
    parser.add_argument("--big", action="store_true", help="Large-format terminal view for filming")
    parser.add_argument("--log-path", type=str, default=None, help="Explicit JSONL path")
    parser.add_argument("--log-dir", type=str, default="logs", help="Directory containing audit_*.jsonl")
    args = parser.parse_args(argv)

    path = args.log_path or find_latest_audit_log(args.log_dir)
    if not path:
        print(f"No audit logs found in {args.log_dir}")
        return 0
    rows = load_entries(path, last_n=args.last)
    print(format_audit_rows(rows, big=args.big))
    return 0


if __name__ == "__main__":
    sys.exit(main())
