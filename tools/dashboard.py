#!/usr/bin/env python3
"""Live demo dashboard: camera view and everything SAHAY currently sees, decides and says.

Run ON THE JETSON from the checkout root, next to the runtime:
    .venv/bin/python tools/dashboard.py
then open http://127.0.0.1:8765 in the Jetson's browser. To watch from the lab PC, tunnel it:
    ssh -L 8765:127.0.0.1:8765 orin@<jetson-ip>

It listens on the loopback address only, so video never leaves the device unless a person
opens that SSH tunnel. It is read-only: there is no control that can make SAHAY act.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from multiprocessing import resource_tracker
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from board.capture.frame_source import DEFAULT_SHM_NAME, FrameSource  # noqa: E402
from board.runtime.livestate import FILE_NAME  # noqa: E402

PAGE = Path(__file__).with_name("dashboard.html")
HOST = "127.0.0.1"
STATE_STALE_S = 2.0
FRAME_STALE_S = 2.0
PERSON_BOX_MAX_AGE_S = 6.0


def read_state(log_dir: Path, now: Optional[float] = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    try:
        state = json.loads((log_dir / FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"live": False, "reason": "no state file: the runtime has not been started", "now": now}
    age = now - float(state.get("written_at", 0))
    state["now"] = now
    state["live"] = bool(state.get("running")) and age <= STATE_STALE_S
    if not state["live"]:
        state["reason"] = "runtime stopped" if not state.get("running") else f"no update for {age:.0f} s"
    return state


def audit_tail(log_dir: Path, count: int = 15) -> List[Dict[str, Any]]:
    files = sorted(log_dir.glob("audit_*.jsonl"))
    if not files:
        return []
    with open(files[-1], "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 32768))
        lines = f.read().decode("utf-8", errors="ignore").splitlines()
    out = []
    for line in lines[-count:]:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def board_stats() -> Dict[str, Any]:
    stats: Dict[str, Any] = {}
    temps = []
    for zone in Path("/sys/class/thermal").glob("thermal_zone*/temp"):
        try:
            temps.append(int(zone.read_text()) / 1000.0)
        except (OSError, ValueError):
            continue
    if temps:
        stats["temp_c_max"] = round(max(temps), 1)
    try:
        mem = {line.split(":")[0]: int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines()}
        stats["ram_used_mb"] = (mem["MemTotal"] - mem["MemAvailable"]) // 1024
        stats["ram_total_mb"] = mem["MemTotal"] // 1024
    except (OSError, KeyError, ValueError, IndexError):
        pass
    return stats


def draw_overlay(frame: np.ndarray, state: Dict[str, Any]) -> np.ndarray:
    if not state.get("live"):
        return frame
    now = state["now"]
    persons = state.get("persons")
    if persons and now - persons.get("at", 0) <= PERSON_BOX_MAX_AGE_S:
        face = state.get("face") or {}
        who = face.get("name") or face.get("label") or "person"
        for x, y, w, h in persons.get("boxes") or []:
            cv2.rectangle(frame, (int(x), int(y)), (int(x + w), int(y + h)), (0, 200, 0), 2)
            cv2.putText(frame, str(who), (int(x), max(14, int(y) - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 0), 2)
    for hz in state.get("hazards") or []:
        x, y, w, h = (int(v) for v in hz["bbox"])
        cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 0, 255), 2)
        cv2.putText(frame, f"floor change: {hz.get('zone') or 'no zone'}", (x, max(14, y - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
    return frame


def message_frame(text: str) -> np.ndarray:
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    cv2.putText(frame, text, (40, 245), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (200, 200, 200), 1)
    return frame


class FrameFeed:
    """Reads the runtime's shared-memory frame without ever owning or removing it."""

    def __init__(self, shm_name: str = DEFAULT_SHM_NAME):
        self.shm_name = shm_name
        self._src: Optional[FrameSource] = None
        self._seq = -1
        self._changed = 0.0
        self._lock = threading.Lock()

    def _attach(self) -> None:
        self._src = FrameSource(mode="shared", shm_name=self.shm_name)
        # Python 3.10 would otherwise delete the segment when the dashboard exits.
        resource_tracker.unregister(self._src._shm._name, "shared_memory")
        self._seq, self._changed = -1, time.monotonic()

    def read(self) -> Optional[np.ndarray]:
        with self._lock:
            try:
                if self._src is None:
                    self._attach()
                frame, _ts, seq = self._src.read()
            except (FileNotFoundError, ValueError, OSError):
                self.close()
                return None
            now = time.monotonic()
            if seq != self._seq:
                self._seq, self._changed = seq, now
            elif now - self._changed > FRAME_STALE_S:
                self.close()  # a restarted runtime makes a new segment
                return None
            return frame

    def close(self) -> None:
        if self._src is not None:
            self._src.close()
            self._src = None


def make_server(log_dir: Path, feed: FrameFeed, port: int, fps: float = 10.0) -> ThreadingHTTPServer:
    stopping = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            pass

        def _send(self, code: int, ctype: str, body: bytes) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            # Refuse requests that reached loopback under another site's name (DNS rebinding).
            if self.headers.get("Host", "").rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
                self._send(403, "text/plain", b"forbidden")
            elif self.path == "/":
                self._send(200, "text/html; charset=utf-8", PAGE.read_bytes())
            elif self.path == "/state":
                body = {**read_state(log_dir), "audit": audit_tail(log_dir), "board": board_stats()}
                self._send(200, "application/json", json.dumps(body).encode("utf-8"))
            elif self.path == "/video":
                self._video()
            else:
                self._send(404, "text/plain", b"not found")

        def _video(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                while not stopping.is_set():
                    frame = feed.read()
                    frame = message_frame("no camera frame") if frame is None else draw_overlay(frame, read_state(log_dir))
                    ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
                    if ok:
                        data = jpg.tobytes()
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(data))
                        self.wfile.write(data + b"\r\n")
                    stopping.wait(1.0 / fps)
            except (BrokenPipeError, ConnectionResetError):
                pass

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def shutdown(self) -> None:
            stopping.set()
            super().shutdown()

    return Server((HOST, port), Handler)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--log-dir", default=str(ROOT / "logs"))
    args = ap.parse_args(argv)
    feed = FrameFeed()
    server = make_server(Path(args.log_dir), feed, args.port)
    print(f"SAHAY dashboard on http://{HOST}:{server.server_address[1]}  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        feed.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
