#!/usr/bin/env python3
"""SAHAY web app: watch and operate SAHAY from a browser.

Run ON THE JETSON from the checkout root (standard library + OpenCV only, nothing to install):
    .venv/bin/python -m webapp.server
then open http://127.0.0.1:8765 on the Jetson, or from the lab PC through an SSH tunnel:
    ssh -L 8765:127.0.0.1:8765 orin@<jetson-ip>

What it shows: the camera with what SAHAY detects drawn on it, the LiDAR scan as a floor map,
what SAHAY heard and said, the prompt it is waiting on, every decision from the audit log,
process health, the boot self-test and board temperature / memory.

What it can do (and nothing else):
- start and stop the runtime (board/runtime/main.py) with the usual flags;
- STOP / resume: the same effect as the physical override (SAFE-IDLE, every token revoked);
- type a command ("lights on"): parsed by the same grammar as speech and decided by the same
  policy, so a Tier 1 action still waits for a spoken "yes" or a thumbs-up.
Requests reach the runtime only through board/runtime/operator_inbox.py and are audited.

Security: listens on 127.0.0.1 by default. Every POST needs the per-run token embedded in the
page (blocks other websites from driving it). --lan listens on all interfaces and then every
request needs the access key printed at start-up; video then leaves the device, so use it only
on a network you trust.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import signal
import subprocess
import sys
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import yaml  # noqa: E402

from board.capture.frame_source import DEFAULT_SHM_NAME, FrameSource  # noqa: E402
from board.runtime import operator_inbox  # noqa: E402
from board.runtime.livestate import FILE_NAME  # noqa: E402

DIST = Path(__file__).with_name("dist")  # built by `npm run build` in webapp/ui (committed)
ASSET_TYPES = {".js": "application/javascript", ".css": "text/css", ".woff2": "font/woff2", ".svg": "image/svg+xml",
               ".png": "image/png"}
STATE_STALE_S = 2.0
FRAME_STALE_S = 2.0
LIDAR_STALE_S = 2.0
PERSON_BOX_MAX_AGE_S = 6.0
MAX_BODY = 4096


# --------------------------------------------------------------------------- reading state
def read_state(log_dir: Path, now: Optional[float] = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    try:
        state = json.loads((log_dir / FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"live": False, "reason": "the runtime has not been started", "now": now}
    age = now - float(state.get("written_at", 0))
    state["now"] = now
    state["live"] = bool(state.get("running")) and age <= STATE_STALE_S
    if not state["live"]:
        state["reason"] = "runtime stopped" if not state.get("running") else f"no update for {age:.0f} s"
    return state


def read_lidar(log_dir: Path, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    now = time.time() if now is None else now
    try:
        view = json.loads((log_dir / "lidar_view.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    view["stale"] = now - float(view.get("at", 0)) > LIDAR_STALE_S
    return view


def audit_tail(log_dir: Path, count: int = 200) -> List[Dict[str, Any]]:
    files = sorted(log_dir.glob("audit_*.jsonl"))
    if not files:
        return []
    with open(files[-1], "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 262144))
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
    try:
        stats["load_1m"] = round(os.getloadavg()[0], 2)
        stats["cpus"] = os.cpu_count()
    except OSError:
        pass
    stats["platform"] = "jetson" if Path("/etc/nv_tegra_release").exists() else "lab-pc"
    return stats


def command_phrases(config_dir: Path) -> Dict[str, Any]:
    try:
        cfg = yaml.safe_load((config_dir / "commands.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {"wake": [], "phrases": []}
    phrases: List[str] = []
    for rule in cfg.get("commands", []) or []:
        if rule.get("phrases"):
            phrases.append(str(rule["phrases"][0]))
        elif rule.get("pattern"):
            phrases.append(str(rule["pattern"]))
    return {"wake": list(cfg.get("wake", []) or []), "phrases": phrases}


def app_info(config_dir: Path) -> Dict[str, Any]:
    commit = "unknown"
    synced = ROOT / ".synced_commit"  # written by tools/bringup/sync_to_board.sh on the board
    try:
        commit = synced.read_text().strip() if synced.exists() else subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        pass
    return {"platform": board_stats()["platform"], "git_commit": commit, **command_phrases(config_dir)}


def enrolled_people(config_dir: Path) -> List[Dict[str, Any]]:
    """Names, roles and consent dates only. The face signatures (.npy) are never sent."""
    path = config_dir / "enrolled.yaml"
    if not path.exists():
        return []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return []
    out = []
    for p in data.get("enrolled", []) or []:
        emb = p.get("embedding_file")
        out.append({"id": str(p.get("id")), "name": str(p.get("name") or p.get("label") or p.get("id")),
                    "role": str(p.get("role") or p.get("label") or "resident"),
                    "consented_on": p.get("consented_on"),
                    "has_embedding": bool(emb) and (config_dir / str(emb)).exists()})
    return out


def config_view(config_dir: Path, profile: str = "demo") -> Dict[str, Dict[str, Any]]:
    """The thresholds SAHAY decides with, read from config/*.yaml (read-only)."""
    import dataclasses

    from common.config import load_all_configs

    try:
        cfg = load_all_configs(profile=profile, config_dir=str(config_dir))
    except Exception as exc:  # shown to the user rather than hidden
        return {"error": {"detail": str(exc)}}
    pick = lambda obj, keys: {k: getattr(obj, k) for k in keys if hasattr(obj, k)}  # noqa: E731
    t = cfg.policy.timings
    return {
        f"Policy ({profile} profile)": {**dataclasses.asdict(cfg.policy.thresholds)},
        "Timings": pick(t, ("HEARTBEAT_S", "DEAD_AFTER_S", "T_BOOT_STABLE", "T_CONFIRM", "CONFLICT_WINDOW_S", "TOKEN_TTL_S")),
        "Person detector": pick(cfg.vision.person, ("backend", "PERSON_FPS", "PERSON_CONF", "PERSON_NMS", "T_ABSENT")),
        "Faces": pick(cfg.vision.face, ("detector", "FACE_THRESH", "FACE_MIN_PX", "DET_SCORE", "UNKNOWN_CONFIRM_N")),
        "Spill": {**pick(cfg.spill, ("SPILL_FPS", "DIFF_T", "AREA_MIN", "PERSIST_S")), "classifier": cfg.spill.classifier.enabled},
    }


# --------------------------------------------------------------------------- camera
VIEW_MAX_AGE_S = 1.0
VIDEO_MAX_WIDTH = 640  # the stream is scaled down: lighter to encode and to carry over SSH


def read_vision_view(log_dir: Path) -> Dict[str, Any]:
    try:
        return json.loads((Path(log_dir) / "vision_view.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def draw_overlay(frame: np.ndarray, state: Dict[str, Any]) -> np.ndarray:
    if not state.get("live"):
        return frame
    now = state["now"]
    view = state.get("vision") or {}
    persons = state.get("persons")
    if now - view.get("at", 0) <= VIEW_MAX_AGE_S:
        boxes, names = view.get("boxes") or [], view.get("names") or []
    elif persons and now - persons.get("at", 0) <= PERSON_BOX_MAX_AGE_S:
        boxes, names = persons.get("boxes") or [], []
    else:
        boxes, names = [], []
    for i, (x, y, w, h) in enumerate(boxes):
        # Only the name established for this very box; otherwise just "person".
        who = (names[i] if i < len(names) else None) or "person"
        colour = (40, 170, 240) if who == "unknown" else (90, 200, 60)
        cv2.rectangle(frame, (int(x), int(y)), (int(x + w), int(y + h)), colour, 3)
        cv2.putText(frame, str(who), (int(x) + 4, max(30, int(y) - 8)), cv2.FONT_HERSHEY_SIMPLEX, 1.0, colour, 2)
    for hz in state.get("hazards") or []:
        x, y, w, h = (int(v) for v in hz["bbox"])
        cv2.rectangle(frame, (x, y), (x + w, y + h), (40, 60, 230), 2)
        cv2.putText(frame, f"floor change: {hz.get('zone') or 'no zone'}", (x, max(16, y - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (40, 60, 230), 2)
    return frame


def message_frame(text: str) -> np.ndarray:
    frame = np.full((480, 640, 3), 24, dtype=np.uint8)
    size = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 1)[0]
    cv2.putText(frame, text, ((640 - size[0]) // 2, 245), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (170, 170, 170), 1)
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
            return None if frame is None else frame.copy()

    def close(self) -> None:
        if self._src is not None:
            self._src.close()
            self._src = None


# --------------------------------------------------------------------------- runtime process
class RuntimeManager:
    """Starts and stops board/runtime/main.py as a child process of the web app."""

    def __init__(self, log_dir: Path, python: str = sys.executable):
        self.log_dir = log_dir
        self.python = python
        self.proc: Optional[subprocess.Popen] = None
        self.options: Dict[str, Any] = {}
        self.started_at: Optional[float] = None
        self.log_path: Optional[Path] = None
        self._lock = threading.Lock()

    @staticmethod
    def check_options(opts: Any) -> Dict[str, Any]:
        if not isinstance(opts, dict):
            raise ValueError("options must be an object")
        profile = opts.get("profile", "demo")
        if profile not in ("demo", "prod"):
            raise ValueError("profile must be demo or prod")
        clean: Dict[str, Any] = {"profile": profile}
        for flag in ("no_esp32", "no_lidar", "no_gesture"):
            clean[flag] = bool(opts.get(flag, False))
        source = opts.get("source", "camera")
        if source not in ("camera", "file"):
            raise ValueError("source must be camera or file")
        clean["source"] = source

        def inside(key: str) -> str:
            path = (ROOT / str(opts.get(key, ""))).resolve()
            if ROOT not in path.parents or not path.is_file():
                raise ValueError(f"{key} must be an existing file inside the checkout")
            return str(path.relative_to(ROOT))

        if source == "file":
            clean["path"] = inside("path")
        if opts.get("audio_path"):
            clean["audio_path"] = inside("audio_path")
        clean["loop_file"] = bool(opts.get("loop_file", False))
        backend = opts.get("person_backend")
        if backend not in (None, "", "tensorrt", "onnxruntime"):
            raise ValueError("person_backend must be tensorrt or onnxruntime")
        if backend:
            clean["person_backend"] = backend
        return clean

    def command(self, opts: Dict[str, Any]) -> List[str]:
        cmd = [self.python, "-m", "board.runtime.main", "--profile", opts["profile"]]
        cmd += [f"--{f.replace('_', '-')}" for f in ("no_esp32", "no_lidar", "no_gesture") if opts[f]]
        if opts["source"] == "file":
            cmd += ["--source", "file", "--path", opts["path"]]
        if opts.get("audio_path"):
            cmd += ["--audio-path", opts["audio_path"]]
        if opts.get("loop_file"):
            cmd += ["--loop-file"]
        if opts.get("person_backend"):
            cmd += ["--person-backend", opts["person_backend"]]
        return cmd

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, opts: Any) -> Dict[str, Any]:
        clean = self.check_options(opts)
        with self._lock:
            if self.running():
                raise RuntimeError("the runtime is already running from this web app")
            if read_state(self.log_dir).get("live"):
                raise RuntimeError("a runtime started elsewhere is already running; stop it there first")
            self.log_dir.mkdir(parents=True, exist_ok=True)
            self.log_path = self.log_dir / time.strftime("runtime_web_%Y%m%d_%H%M%S.log")
            log = open(self.log_path, "wb")
            self.proc = subprocess.Popen(self.command(clean), cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT,
                                         start_new_session=True)
            log.close()
            self.options, self.started_at = clean, time.time()
        return self.status()

    def stop(self, timeout_s: float = 15.0) -> Dict[str, Any]:
        with self._lock:
            if not self.running():
                raise RuntimeError("the runtime is not running from this web app")
            self.proc.send_signal(signal.SIGINT)  # main.py shuts down cleanly: lamp off, ring idle
            try:
                self.proc.wait(timeout=timeout_s)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGTERM)
                self.proc.wait(timeout=5.0)
        return self.status()

    def status(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"managed": self.proc is not None, "running": self.running()}
        if self.proc is not None:
            out.update({"pid": self.proc.pid, "options": self.options, "started_at": self.started_at,
                        "exit_code": self.proc.poll(), "command": " ".join(self.command(self.options)[1:])})
        return out

    def log_tail(self, lines: int = 80) -> List[str]:
        if self.log_path is None or not self.log_path.exists():
            return []
        with open(self.log_path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 32768))
            return f.read().decode("utf-8", errors="replace").splitlines()[-lines:]


# --------------------------------------------------------------------------- HTTP
def make_server(log_dir: Path, config_dir: Path, feed: FrameFeed, runtime: RuntimeManager, host: str = "127.0.0.1",
                port: int = 8765, access_key: Optional[str] = None, fps: float = 15.0) -> ThreadingHTTPServer:
    stopping = threading.Event()
    page_token = secrets.token_urlsafe(18)  # per run; POSTs must echo it (blocks cross-site requests)
    loopback_only = access_key is None

    def snapshot(full: bool) -> Dict[str, Any]:
        body: Dict[str, Any] = {"state": read_state(log_dir), "lidar": read_lidar(log_dir), "board": board_stats(),
                                "runtime": runtime.status()}
        if full:
            body["audit"] = audit_tail(log_dir, 60)
        return body

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args: Any) -> None:
            pass

        # ---- helpers
        def _send(self, code: int, ctype: str, body: bytes, extra: Optional[Dict[str, str]] = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            if "Cache-Control" not in (extra or {}):
                self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: Any) -> None:
            self._send(code, "application/json", json.dumps(obj, default=str).encode("utf-8"))

        def _allowed(self) -> bool:
            if loopback_only:
                # Refuse requests that reached loopback under another site's name (DNS rebinding).
                if self.headers.get("Host", "").rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
                    self._send(403, "text/plain", b"forbidden")
                    return False
                return True
            q = parse_qs(urlparse(self.path).query)
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            given = (q.get("key") or [None])[0] or (cookie["sahay_key"].value if "sahay_key" in cookie else None)
            if given is None or not secrets.compare_digest(given, access_key):
                self._send(401, "text/plain", b"access key required: open the URL printed at start-up")
                return False
            return True

        def _body(self) -> Any:
            n = int(self.headers.get("Content-Length", "0") or 0)
            if n > MAX_BODY:
                raise ValueError("request too large")
            raw = self.rfile.read(n) if n else b"{}"
            return json.loads(raw.decode("utf-8") or "{}")

        # ---- GET
        def do_GET(self) -> None:
            if not self._allowed():
                return
            path = urlparse(self.path).path
            if path == "/" or path == "/index.html":
                index = DIST / "index.html"
                if not index.exists():
                    self._send(503, "text/plain", b"web app not built: run npm run build in webapp/ui")
                    return
                html = index.read_text(encoding="utf-8").replace("__SAHAY_TOKEN__", page_token)
                extra = {}
                if not loopback_only:
                    extra["Set-Cookie"] = f"sahay_key={access_key}; HttpOnly; SameSite=Strict; Path=/"
                self._send(200, "text/html; charset=utf-8", html.encode("utf-8"), extra)
            elif path.startswith("/assets/"):
                name = path[len("/assets/"):]
                f = DIST / "assets" / name
                if "/" in name or name.startswith(".") or f.suffix not in ASSET_TYPES or not f.is_file():
                    self._send(404, "text/plain", b"not found")
                else:
                    self._send(200, ASSET_TYPES[f.suffix], f.read_bytes(), {"Cache-Control": "public, max-age=31536000, immutable"})
            elif path == "/api/info":
                self._json(200, app_info(config_dir))
            elif path == "/api/people":
                self._json(200, enrolled_people(config_dir))
            elif path == "/api/config":
                self._json(200, config_view(config_dir, read_state(log_dir).get("profile") or "demo"))
            elif path == "/api/state":
                self._json(200, snapshot(full=True))
            elif path == "/api/audit":
                q = parse_qs(urlparse(self.path).query)
                n = max(1, min(1000, int((q.get("limit") or ["200"])[0])))
                self._json(200, audit_tail(log_dir, n))
            elif path == "/api/commands":
                self._json(200, command_phrases(config_dir))
            elif path == "/api/runtime":
                self._json(200, {**runtime.status(), "log": runtime.log_tail()})
            elif path == "/api/stream":
                self._stream()
            elif path == "/video":
                self._video()
            else:
                self._send(404, "text/plain", b"not found")

        # ---- POST
        def do_POST(self) -> None:
            if not self._allowed():
                return
            if not secrets.compare_digest(self.headers.get("X-Sahay-Token", ""), page_token):
                self._json(403, {"ok": False, "error": "missing or wrong page token; reload the page"})
                return
            path = urlparse(self.path).path
            try:
                body = self._body()
                if path == "/api/control":
                    rid = operator_inbox.submit(log_dir, body)
                    if not read_state(log_dir).get("live"):
                        self._json(202, {"ok": True, "id": rid,
                                         "note": "queued, but the runtime is not running, so nothing will act on it"})
                    else:
                        self._json(200, {"ok": True, "id": rid})
                elif path == "/api/runtime/start":
                    self._json(200, {"ok": True, **runtime.start(body)})
                elif path == "/api/runtime/stop":
                    self._json(200, {"ok": True, **runtime.stop()})
                else:
                    self._json(404, {"ok": False, "error": "not found"})
            except (ValueError, operator_inbox.OperatorRequestError, RuntimeError) as exc:
                self._json(400, {"ok": False, "error": str(exc)})

        # ---- streams
        def _stream(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            last_full = 0.0
            try:
                while not stopping.is_set():
                    now = time.monotonic()
                    full = now - last_full >= 1.0
                    if full:
                        last_full = now
                    data = json.dumps(snapshot(full), default=str)
                    self.wfile.write(f"event: {'full' if full else 'state'}\ndata: {data}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    stopping.wait(0.25)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _video(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                while not stopping.is_set():
                    frame = feed.read()
                    if frame is None:
                        frame = message_frame("no camera frame: runtime not running")
                    else:
                        state = read_state(log_dir)
                        state["vision"] = read_vision_view(log_dir)
                        frame = draw_overlay(frame, state)
                        if frame.shape[1] > VIDEO_MAX_WIDTH:
                            height = round(frame.shape[0] * VIDEO_MAX_WIDTH / frame.shape[1])
                            frame = cv2.resize(frame, (VIDEO_MAX_WIDTH, height), interpolation=cv2.INTER_AREA)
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

    server = Server((host, port), Handler)
    server.page_token = page_token  # type: ignore[attr-defined]
    return server


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--log-dir", default=str(ROOT / "logs"))
    ap.add_argument("--config-dir", default=str(ROOT / "config"))
    ap.add_argument("--lan", action="store_true",
                    help="listen on all interfaces (needs the printed access key; video leaves the device)")
    args = ap.parse_args(argv)
    key = secrets.token_urlsafe(12) if args.lan else None
    host = "0.0.0.0" if args.lan else "127.0.0.1"
    log_dir = Path(args.log_dir)
    feed, runtime = FrameFeed(), RuntimeManager(log_dir)
    server = make_server(log_dir, Path(args.config_dir), feed, runtime, host=host, port=args.port, access_key=key)
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/" if key is None else f"http://<this-device-ip>:{port}/?key={key}"
    print(f"SAHAY web app on {url}  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if runtime.running():
            print("stopping the runtime started from the web app...", flush=True)
            runtime.stop()
        server.server_close()
        feed.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
