"""Watch a running SAHAY for hangs and growth. Run on the board, from the checkout:

    nohup setsid .venv/bin/python tools/bringup/soak_monitor.py --hours 12 > logs/soak.out 2>&1 &

Every sample goes to logs/soak_<stamp>.jsonl; the summary in results/ is rewritten each time,
so a partial run is still readable. It only reads: the web app state, ps and vision_view.json.
It does not check that the microphone is still delivering sound.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

PROCS = ("p_capture", "p_vision", "p_gesture", "p_audio", "p_io")
STALE_S = 3.0


def runtime_rss_mb() -> tuple[int | None, float]:
    """(runtime pid, resident MB of it and its children)."""
    rows = [line.split(None, 3) for line in
            subprocess.run(["ps", "-eo", "pid=,ppid=,rss=,args="], capture_output=True, text=True).stdout.splitlines()]
    root = next((r[0] for r in rows if len(r) == 4 and "-m board.runtime.main" in r[3]
                 and "bash" not in r[3]), None)
    if root is None:
        return None, 0.0
    return int(root), round(sum(int(r[2]) for r in rows if root in (r[0], r[1])) / 1024, 1)


def sample(url: str, view: Path) -> dict:
    out: dict = {"at": time.time()}
    try:
        data = json.loads(urllib.request.urlopen(url + "/api/state", timeout=10).read())
        state, board = data["state"], data.get("board") or {}
        brain = state.get("brain") or {}
        now = state.get("now") or out["at"]
        procs = state.get("processes") or {}
        out.update(live=state.get("live"), safe_idle=brain.get("safe_idle"), cause=brain.get("safe_idle_cause"),
                   fsm=brain.get("fsm"),
                   age={n: round(now - procs[n]["at"], 1) for n in procs},
                   hz={n: round(procs[n].get("loop_hz") or 0.0, 1) for n in procs},
                   faults=sorted({f"{f['proc']}: {f['what']}: {f['detail']}" for f in state.get("faults") or []
                                  if f.get("detail") != "device not connected"}),
                   temp_c=board.get("temp_c_max"), ram_mb=board.get("ram_used_mb"))
    except (OSError, ValueError, KeyError) as exc:
        out["error"] = repr(exc)
    try:
        out["view_age_s"] = round(time.time() - json.loads(view.read_text())["at"], 2)
    except (OSError, ValueError, KeyError):
        out["view_age_s"] = None
    out["runtime_pid"], out["runtime_rss_mb"] = runtime_rss_mb()
    return out


def problems(s: dict) -> list[str]:
    if "error" in s:
        return ["web app not answering"]
    found = []
    if s["runtime_pid"] is None or not s["live"]:
        found.append("runtime not running")
    if s["safe_idle"]:
        found.append(f"safe idle: {s['cause']}")
    found += [f"{n} silent" for n in PROCS if s["age"].get(n, 1e9) > STALE_S]
    if s["view_age_s"] is None or s["view_age_s"] > STALE_S:
        found.append("camera view stale")
    return found


def summarise(rows: list[dict], bad: list[dict]) -> dict:
    def span(key: str) -> dict:
        v = [r[key] for r in rows if r.get(key) is not None]
        return {"first": v[0], "last": v[-1], "min": min(v), "max": max(v)} if v else {}

    return {
        "platform": "jetson" if Path("/etc/nv_tegra_release").exists() else "lab-pc",
        "kind": "unattended run",
        "started_at": rows[0]["at"], "last_sample_at": rows[-1]["at"],
        "hours": round((rows[-1]["at"] - rows[0]["at"]) / 3600, 2),
        "samples": len(rows), "samples_with_problems": len(bad), "problems": bad[-50:],
        "runtime_pids": sorted({r["runtime_pid"] for r in rows if r["runtime_pid"]}),
        "other_faults": sorted({f for r in rows for f in r.get("faults", [])}),
        "temp_c": span("temp_c"), "ram_used_mb": span("ram_mb"), "runtime_rss_mb": span("runtime_rss_mb"),
        "view_age_s": span("view_age_s"), "p_vision_hz": {
            "min": min((r["hz"].get("p_vision", 0) for r in rows if "hz" in r), default=None)},
        "not_checked": "microphone audio delivery",
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=12.0)
    ap.add_argument("--every", type=float, default=30.0)
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log = Path(f"logs/soak_{stamp}.jsonl")
    result = Path(f"results/live_soak_{stamp}.json")
    result.parent.mkdir(exist_ok=True)
    rows: list[dict] = []
    bad: list[dict] = []
    end = time.monotonic() + args.hours * 3600
    pause = threading.Event()
    while time.monotonic() < end:
        s = sample(args.url, Path("logs/vision_view.json"))
        rows.append(s)
        found = problems(s)
        if found:
            bad.append({"at": s["at"], "what": found})
        with log.open("a") as fh:
            fh.write(json.dumps(s) + "\n")
        tmp = result.with_suffix(".tmp")
        tmp.write_text(json.dumps(summarise(rows, bad), indent=1))
        tmp.replace(result)
        pause.wait(args.every)


if __name__ == "__main__":
    main()
