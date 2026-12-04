"""tools/learn_ir.py - Interactive AC/appliance IR code learning & backup CLI.

Usage:
  python3 tools/learn_ir.py --name ac_on
  python3 tools/learn_ir.py --all
  python3 tools/learn_ir.py --test ac_24
  python3 tools/learn_ir.py --restore
  python3 tools/learn_ir.py --list
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from board.io.esp32_link import ESP32Link


def load_io_yaml(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return dict(data)


def learn_one(link: ESP32Link, name: str, timeout_s: float = 11.5) -> bool:
    print(f"Aim the remote 5-10 cm from the IR receiver and press '{name}'...")
    link.ir_learn(name)
    deadline = time.time() + timeout_s
    waiter = threading.Event()
    while time.time() < deadline:
        link.step()
        for evt in link.events():
            if evt["type"] == "fault":
                print(f"  Fault: {evt['data']}", file=sys.stderr)
        if link.last_learned and link.last_learned.get("name") == name:
            n = link.last_learned["len"]
            out_path = link.ir_codes_dir / f"{name}.json"
            print(f"  Learned '{name}' ({n} timings) -> backed up to {out_path}")
            return True
        if link.last_learn_timeout == name:
            print(f"  Timed out waiting for IR remote signal for '{name}'.", file=sys.stderr)
            return False
        waiter.wait(0.05)
    print(f"  Host wait timed out for '{name}'.", file=sys.stderr)
    return False


def test_code(link: ESP32Link, name: str, timeout_s: float = 2.0) -> bool:
    cid = link.ir_send(name)
    deadline = time.time() + timeout_s
    waiter = threading.Event()
    while time.time() < deadline:
        link.step()
        for evt in link.events():
            if evt["type"] == "io_ack" and evt["data"].get("cmd_id") == cid:
                ok = bool(evt["data"].get("ok", False))
                if ok:
                    print(f"  Sent '{name}' -> ESP32 ack ok=true")
                else:
                    print(f"  Failed '{name}': {evt['data'].get('err')}", file=sys.stderr)
                return ok
        waiter.wait(0.03)
    print(f"  No ack received for '{name}'.", file=sys.stderr)
    return False


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SAHAY ESP32 IR code learning & backup tool")
    parser.add_argument("--config", default="config/io.yaml", help="Path to io.yaml")
    parser.add_argument("--port", help="Override ESP32 serial port")
    parser.add_argument("--name", help="Learn a single IR code name (e.g. ac_on, ac_24)")
    parser.add_argument("--all", action="store_true", help="Learn all ir_codes listed in io.yaml")
    parser.add_argument("--test", metavar="CODE", help="Send a stored IR code to verify response")
    parser.add_argument("--restore", action="store_true", help="Upload all config/ir_codes/*.json to ESP32")
    parser.add_argument("--list", action="store_true", help="List IR codes stored locally and on ESP32")
    args = parser.parse_args(argv)

    cfg = load_io_yaml(Path(args.config))
    if args.port:
        cfg.setdefault("esp32", {})["port"] = args.port

    link = ESP32Link(cfg)
    if args.list and not args.port:
        local_codes = sorted(p.stem for p in link.ir_codes_dir.glob("*.json"))
        print("Local backup codes:", local_codes)
        if not (args.name or args.all or args.test or args.restore):
            return 0

    link.start()
    waiter = threading.Event()
    # Allow boot / initial ping exchange
    waiter.wait(0.2)
    link.step()

    try:
        if args.restore:
            restored = link.restore_ir_codes()
            print(f"Restored {len(restored)} IR code(s) to ESP32: {restored}")
            return 0

        if args.test:
            return 0 if test_code(link, args.test) else 1

        if args.list:
            link.ir_list()
            deadline = time.time() + 2.0
            while time.time() < deadline and link.last_ir_list is None:
                link.step()
                waiter.wait(0.05)
            local_codes = sorted(p.stem for p in link.ir_codes_dir.glob("*.json"))
            print("ESP32 LittleFS codes:", link.last_ir_list)
            print("Local backup codes:  ", local_codes)
            return 0

        names: List[str] = []
        if args.all:
            names = [str(x) for x in cfg.get("ir_codes", [])]
        elif args.name:
            names = [args.name]
        else:
            parser.error("Specify --name, --all, --test, --restore, or --list")

        all_ok = True
        for code_name in names:
            if not learn_one(link, code_name):
                all_ok = False
        return 0 if all_ok else 1
    finally:
        link.stop()


if __name__ == "__main__":
    raise SystemExit(main())
