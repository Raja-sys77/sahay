"""board/io/esp32_link.py - Non-blocking serial link to the SAHAY ESP32 peripheral hub.

Handles newline-delimited JSON framing (115200 baud, Spec §15.5), periodic 1 Hz
pings, command validation & optional TokenAuthority consumption (§10.3),
event relay (§10.2: temp_reading, override, io_ack, fault), and local backup
of learned IR raw timings under config/ir_codes/<name>.json.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

VALID_RING_STATES = frozenset({
    "idle",
    "listening",
    "asking",
    "confirmed",
    "cancelled",
    "safe_idle",
})

_IR_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,47}$")


def _make_envelope(
    event_type: str,
    data: Dict[str, Any],
    seq: int,
    ts: float,
    source: str = "io.esp32",
) -> Dict[str, Any]:
    return {
        "type": event_type,
        "ts": float(ts),
        "source": source,
        "seq": int(seq),
        "data": data,
    }


def _extract_esp32_cfg(cfg: Any) -> Tuple[Dict[str, Any], Optional[Any]]:
    if cfg is None:
        return {}, None
    if isinstance(cfg, dict):
        if "io" in cfg and "esp32" not in cfg:
            return _extract_esp32_cfg(cfg["io"])
        esp_raw = cfg.get("esp32", cfg)
        esp_cfg = dict(esp_raw) if isinstance(esp_raw, dict) else {}
        ir_dir = cfg.get("ir_codes_dir", esp_cfg.get("ir_codes_dir"))
        return esp_cfg, ir_dir
    if hasattr(cfg, "io"):
        return _extract_esp32_cfg(getattr(cfg, "io"))
    if hasattr(cfg, "esp32"):
        esp_raw = getattr(cfg, "esp32")
        esp_cfg = dict(esp_raw) if isinstance(esp_raw, dict) else {}
        ir_dir = getattr(cfg, "ir_codes_dir", esp_cfg.get("ir_codes_dir"))
        return esp_cfg, ir_dir
    raw_cfg = dict(cfg)
    esp_raw = raw_cfg.get("esp32", raw_cfg)
    esp_cfg = dict(esp_raw) if isinstance(esp_raw, dict) else {}
    return esp_cfg, raw_cfg.get("ir_codes_dir", esp_cfg.get("ir_codes_dir"))


class ESP32Link:
    """Serial bridge between Jetson p_io process and ESP32 firmware."""

    def __init__(
        self,
        cfg: Optional[Any] = None,
        serial_port: Optional[Any] = None,
        authz: Optional[Any] = None,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        esp_cfg, ir_codes_dir = _extract_esp32_cfg(cfg)

        self.port: str = str(esp_cfg.get("port", "/dev/ttyUSB0"))
        self.baud: int = int(esp_cfg.get("baud", 115200))
        self.ping_s: float = float(esp_cfg.get("ping_s", 1.0))
        self.ack_timeout_s: float = float(esp_cfg.get("ack_timeout_s", 1.0))
        self.ir_codes_dir: Path = Path(ir_codes_dir or "config/ir_codes")

        self._serial: Optional[Any] = serial_port
        self._owns_serial: bool = serial_port is None
        self._authz: Optional[Any] = authz
        self._clock: Callable[[], float] = clock or time.time

        self._running: bool = False
        self._seq: int = 0
        self._next_cmd_id: int = 1
        self._rx_buf: str = ""
        self._events: List[Dict[str, Any]] = []
        self._pending_acks: Dict[int, Tuple[str, float]] = {}

        self._last_ping_sent_ts: float = 0.0
        self._last_pong_ts: float = 0.0
        self.fw_version: Optional[str] = None
        self.override_active: bool = False
        self.safe_idle: bool = False
        self.last_learned: Optional[Dict[str, Any]] = None
        self.last_ir_list: Optional[List[str]] = None
        self.last_learn_timeout: Optional[str] = None

    def _next_seq(self) -> int:
        val = self._seq
        self._seq += 1
        return val

    def _emit(self, event_type: str, data: Dict[str, Any], ts: Optional[float] = None) -> None:
        now = self._clock() if ts is None else float(ts)
        self._events.append(_make_envelope(event_type, data, self._next_seq(), now))

    def start(self) -> None:
        """Open the ESP32 serial port if not already injected."""
        if self._serial is None:
            try:
                import serial  # type: ignore
            except ImportError as exc:
                raise RuntimeError(
                    "pyserial is required to open a physical ESP32 serial port"
                ) from exc
            try:
                self._serial = serial.Serial(
                    port=self.port,
                    baudrate=self.baud,
                    timeout=0.05,
                    write_timeout=max(0.1, self.ack_timeout_s),
                )
            except Exception as exc:
                logger.error("Failed to open ESP32 serial port %s: %s", self.port, exc)
                self._emit(
                    "fault",
                    {
                        "proc": "p_io",
                        "what": "esp32_open_failed",
                        "detail": str(exc),
                    },
                )
                return

        self._running = True
        now = self._clock()
        self._last_ping_sent_ts = now - self.ping_s
        self.ping()

    @property
    def is_open(self) -> bool:
        """True when a serial port (real or injected) is attached."""
        return self._serial is not None

    @property
    def last_pong_ts(self) -> float:
        """Wall-clock time of the last pong from the ESP32 (0.0 = none yet)."""
        return self._last_pong_ts

    def stop(self) -> None:
        """Stop serial link and close port if owned."""
        self._running = False
        if self._serial is not None and self._owns_serial:
            try:
                self._serial.close()
            except Exception as exc:
                logger.warning("Error closing ESP32 serial port: %s", exc)
            finally:
                self._serial = None

    def events(self) -> List[Dict[str, Any]]:
        """Drain and return queued Section 10.2 event envelopes."""
        out = list(self._events)
        self._events.clear()
        return out

    def _alloc_cmd_id(self, cmd_id: Optional[int] = None) -> int:
        if cmd_id is not None:
            return int(cmd_id)
        cid = self._next_cmd_id
        self._next_cmd_id += 1
        return cid

    def _send_frame(self, payload: Dict[str, Any], track_ack: bool = True) -> int:
        cmd_id = int(payload["id"])
        cmd_name = str(payload["cmd"])
        if self._serial is None:
            self._emit(
                "io_ack",
                {"cmd": cmd_name, "ok": False, "cmd_id": cmd_id, "err": "not_connected"},
            )
            return cmd_id

        line = json.dumps(payload, separators=(",", ":")) + "\n"
        try:
            self._serial.write(line.encode("utf-8"))
            if hasattr(self._serial, "flush"):
                self._serial.flush()
            if track_ack:
                self._pending_acks[cmd_id] = (cmd_name, self._clock())
        except Exception as exc:
            logger.error("ESP32 serial write error for %s: %s", cmd_name, exc)
            self._emit(
                "fault",
                {"proc": "p_io", "what": "esp32_write_failed", "detail": str(exc)},
            )
            self._emit(
                "io_ack",
                {"cmd": cmd_name, "ok": False, "cmd_id": cmd_id, "err": "write_failed"},
            )
        return cmd_id

    def ping(self, cmd_id: Optional[int] = None) -> int:
        cid = self._alloc_cmd_id(cmd_id)
        self._last_ping_sent_ts = self._clock()
        return self._send_frame({"cmd": "ping", "id": cid}, track_ack=False)

    def lamp(self, on: bool, cmd_id: Optional[int] = None) -> int:
        cid = self._alloc_cmd_id(cmd_id)
        return self._send_frame({"cmd": "lamp", "on": bool(on), "id": cid})

    def ring(self, state: str, cmd_id: Optional[int] = None) -> int:
        if state not in VALID_RING_STATES:
            raise ValueError(f"Invalid ring state '{state}', expected one of {sorted(VALID_RING_STATES)}")
        cid = self._alloc_cmd_id(cmd_id)
        return self._send_frame({"cmd": "ring", "state": state, "id": cid})

    def ir_send(self, code: str, cmd_id: Optional[int] = None) -> int:
        if not _IR_NAME_RE.match(code):
            raise ValueError(f"Invalid IR code name: {code!r}")
        cid = self._alloc_cmd_id(cmd_id)
        return self._send_frame({"cmd": "ir_send", "code": code, "id": cid})

    def ir_learn(self, name: str, cmd_id: Optional[int] = None) -> int:
        if not _IR_NAME_RE.match(name):
            raise ValueError(f"Invalid IR code name: {name!r}")
        cid = self._alloc_cmd_id(cmd_id)
        self.last_learned = None
        self.last_learn_timeout = None
        return self._send_frame({"cmd": "ir_learn", "name": name, "id": cid}, track_ack=False)

    def ir_store(self, name: str, us: List[int], cmd_id: Optional[int] = None) -> int:
        if not _IR_NAME_RE.match(name):
            raise ValueError(f"Invalid IR code name: {name!r}")
        if not us:
            raise ValueError("IR timing array 'us' must not be empty")
        cid = self._alloc_cmd_id(cmd_id)
        return self._send_frame(
            {"cmd": "ir_store", "name": name, "us": [int(v) for v in us], "id": cid}
        )

    def ir_list(self, cmd_id: Optional[int] = None) -> int:
        cid = self._alloc_cmd_id(cmd_id)
        self.last_ir_list = None
        return self._send_frame({"cmd": "ir_list", "id": cid})

    def set_safe_idle(self, enabled: bool) -> None:
        new_state = bool(enabled)
        changed = new_state != self.safe_idle
        self.safe_idle = new_state
        if self.safe_idle and changed and self._serial is not None:
            self.lamp(False)
            self.ring("safe_idle")

    def _verify_token(self, token_obj: Any, expected_action: str, now: float) -> bool:
        if self._authz is None:
            return True
        if token_obj is None:
            return False
        if hasattr(self._authz, "verify_token_dict") and isinstance(token_obj, dict):
            return bool(self._authz.verify_token_dict(token_obj, expected_action, current_time=now))
        if isinstance(token_obj, dict):
            from board.actuation.authz import AuthToken

            try:
                tok = AuthToken(
                    token_id=str(token_obj["token_id"]),
                    plan_id=str(token_obj["plan_id"]),
                    action=str(token_obj["action"]),
                    tier=int(token_obj["tier"]),
                    issued_at=float(token_obj["issued_at"]),
                    expires_at=float(token_obj["expires_at"]),
                    signature=str(token_obj["signature"]),
                )
            except (KeyError, TypeError, ValueError):
                return False
            return bool(self._authz.verify_and_consume(tok, expected_action, current_time=now))
        return bool(self._authz.verify_and_consume(token_obj, expected_action, current_time=now))

    def execute_command(self, cmd_msg: Dict[str, Any], now: Optional[float] = None) -> Tuple[bool, str]:
        """Validate and dispatch a Section 10.3 command envelope from p_brain."""
        ts = self._clock() if now is None else float(now)
        cmd_type = str(cmd_msg.get("type", ""))
        cmd_id = int(cmd_msg.get("cmd_id", self._alloc_cmd_id()))
        data = dict(cmd_msg.get("data") or {})

        if self.safe_idle:
            if not (cmd_type == "ring" and data.get("state") == "safe_idle"):
                self._emit(
                    "io_ack",
                    {"cmd": cmd_type, "ok": False, "cmd_id": cmd_id, "err": "safe_idle"},
                    ts=ts,
                )
                return False, "safe_idle"

        if cmd_type == "ring":
            state = str(data.get("state", ""))
            if state not in VALID_RING_STATES:
                self._emit(
                    "io_ack",
                    {"cmd": "ring", "ok": False, "cmd_id": cmd_id, "err": "unknown_state"},
                    ts=ts,
                )
                return False, "unknown_state"
            self.ring(state, cmd_id=cmd_id)
            return True, "ok"

        if cmd_type == "lamp":
            on = bool(data.get("on", False))
            expected_action = "lamp_on" if on else "lamp_off"
            token = cmd_msg.get("token")
            # Accept either exact lamp_on/lamp_off or generic "lamp" token action
            ok_tok = self._verify_token(token, expected_action, ts)
            if not ok_tok and self._authz is not None:
                ok_tok = self._verify_token(token, "lamp", ts)
            if not ok_tok:
                self._emit(
                    "io_ack",
                    {"cmd": "lamp", "ok": False, "cmd_id": cmd_id, "err": "unauthorized"},
                    ts=ts,
                )
                return False, "unauthorized"
            self.lamp(on, cmd_id=cmd_id)
            return True, "ok"

        if cmd_type == "ir_send":
            code = str(data.get("code", ""))
            token = cmd_msg.get("token")
            if not self._verify_token(token, "ir_send", ts):
                self._emit(
                    "io_ack",
                    {"cmd": "ir_send", "ok": False, "cmd_id": cmd_id, "err": "unauthorized"},
                    ts=ts,
                )
                return False, "unauthorized"
            self.ir_send(code, cmd_id=cmd_id)
            return True, "ok"

        self._emit(
            "io_ack",
            {"cmd": cmd_type, "ok": False, "cmd_id": cmd_id, "err": "unsupported_cmd"},
            ts=ts,
        )
        return False, "unsupported_cmd"

    def save_ir_backup(self, name: str, us: List[int], ts: Optional[float] = None) -> Path:
        """Persist raw IR microsecond timings to config/ir_codes/<name>.json."""
        if not _IR_NAME_RE.match(name):
            raise ValueError(f"Invalid IR code name: {name!r}")
        self.ir_codes_dir.mkdir(parents=True, exist_ok=True)
        target = self.ir_codes_dir / f"{name}.json"
        tmp = self.ir_codes_dir / f".{name}.json.tmp"
        record = {
            "name": name,
            "freq_khz": 38,
            "len": len(us),
            "us": [int(v) for v in us],
            "saved_at": self._clock() if ts is None else float(ts),
        }
        tmp.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, target)
        return target

    def load_ir_backup(self, name: str) -> Optional[Dict[str, Any]]:
        if not _IR_NAME_RE.match(name):
            return None
        target = self.ir_codes_dir / f"{name}.json"
        if not target.exists():
            return None
        return json.loads(target.read_text(encoding="utf-8"))

    def restore_ir_codes(self) -> List[str]:
        """Upload all backed-up config/ir_codes/*.json files to ESP32 via ir_store."""
        restored: List[str] = []
        if not self.ir_codes_dir.exists():
            return restored
        for path in sorted(self.ir_codes_dir.glob("*.json")):
            try:
                rec = json.loads(path.read_text(encoding="utf-8"))
                name = str(rec["name"])
                us = [int(v) for v in rec["us"]]
                self.ir_store(name, us)
                restored.append(name)
            except Exception as exc:
                logger.warning("Skipping invalid IR backup %s: %s", path, exc)
        return restored

    def process_line(self, line: str, now: Optional[float] = None) -> None:
        """Parse one newline-stripped JSON line from ESP32 and emit Section 10.2 events."""
        raw = line.strip()
        if not raw:
            return
        ts = self._clock() if now is None else float(now)
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError as exc:
            logger.warning("Malformed JSON from ESP32: %s (%s)", raw[:120], exc)
            self._emit(
                "fault",
                {"proc": "p_io", "what": "bad_serial_json", "detail": str(exc)},
                ts=ts,
            )
            return

        if not isinstance(msg, dict):
            self._emit(
                "fault",
                {"proc": "p_io", "what": "bad_serial_json", "detail": "non-object JSON"},
                ts=ts,
            )
            return

        evt = msg.get("evt")
        if evt == "boot":
            self.fw_version = str(msg.get("fw", ""))
            return

        if evt == "pong":
            self._last_pong_ts = ts
            return

        if evt == "temp":
            try:
                celsius = float(msg["c"])
                humidity = float(msg["h"])
            except (KeyError, TypeError, ValueError) as exc:
                self._emit(
                    "fault",
                    {"proc": "p_io", "what": "bad_temp_payload", "detail": str(exc)},
                    ts=ts,
                )
                return
            self._emit("temp_reading", {"celsius": celsius, "humidity": humidity}, ts=ts)
            return

        if evt == "override":
            pressed = bool(msg.get("pressed", False))
            self.override_active = pressed
            self._emit("override", {"pressed": pressed}, ts=ts)
            return

        if evt == "ack":
            cmd_id = int(msg.get("id", 0))
            self._pending_acks.pop(cmd_id, None)
            ack_data: Dict[str, Any] = {
                "cmd": str(msg.get("cmd", "")),
                "ok": bool(msg.get("ok", False)),
                "cmd_id": cmd_id,
            }
            if "err" in msg and msg["err"] is not None:
                ack_data["err"] = str(msg["err"])
            self._emit("io_ack", ack_data, ts=ts)
            return

        if evt == "error":
            what = str(msg.get("what", "esp32_error"))
            self._emit(
                "fault",
                {"proc": "p_io", "what": what, "detail": str(msg.get("detail", what))},
                ts=ts,
            )
            return

        if evt == "ir_learned":
            name = str(msg.get("name", ""))
            us = [int(v) for v in msg.get("us", [])]
            self.last_learned = {"name": name, "len": len(us), "us": us}
            if name and us:
                self.save_ir_backup(name, us, ts=ts)
            return

        if evt == "ir_learn_timeout":
            self.last_learn_timeout = str(msg.get("name", ""))
            return

        if evt == "ir_codes":
            self.last_ir_list = [str(x) for x in msg.get("names", [])]
            return

    def _read_available_lines(self) -> List[str]:
        if self._serial is None:
            return []
        lines: List[str] = []
        try:
            in_waiting = getattr(self._serial, "in_waiting", None)
            if in_waiting is not None and int(in_waiting) > 0:
                chunk = self._serial.read(int(in_waiting))
                text = chunk.decode("utf-8", errors="replace") if isinstance(chunk, (bytes, bytearray)) else str(chunk)
                self._rx_buf += text
                while "\n" in self._rx_buf:
                    line, self._rx_buf = self._rx_buf.split("\n", 1)
                    lines.append(line)
                if len(self._rx_buf) > 4096:
                    self._rx_buf = ""
            elif in_waiting is None:
                # Stream-like object without in_waiting attribute: read until empty
                while True:
                    raw = self._serial.readline()
                    if not raw:
                        break
                    text = raw.decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
                    lines.append(text)
        except Exception as exc:
            logger.error("ESP32 serial read error: %s", exc)
            self._emit(
                "fault",
                {"proc": "p_io", "what": "esp32_read_failed", "detail": str(exc)},
            )
        return lines

    def step(self, now: Optional[float] = None) -> None:
        """Poll serial lines, send periodic 1 Hz ping, and check ack timeouts."""
        ts = self._clock() if now is None else float(now)

        for line in self._read_available_lines():
            self.process_line(line, now=ts)

        if self._serial is not None and (ts - self._last_ping_sent_ts) >= self.ping_s:
            self.ping()

        expired: List[int] = []
        for cid, (cmd_name, sent_ts) in self._pending_acks.items():
            if (ts - sent_ts) > self.ack_timeout_s:
                expired.append(cid)
                self._emit(
                    "fault",
                    {
                        "proc": "p_io",
                        "what": "esp32_ack_timeout",
                        "detail": f"{cmd_name} id={cid} exceeded {self.ack_timeout_s}s",
                    },
                    ts=ts,
                )
        for cid in expired:
            self._pending_acks.pop(cid, None)


def main() -> int:
    parser = argparse.ArgumentParser(description="SAHAY ESP32 serial link standalone runner")
    parser.add_argument("--source", choices=["serial", "file"], default="serial")
    parser.add_argument("--port", default="/dev/ttyUSB0")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--file", help="Path to recorded ESP32 JSONL log when --source file")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    link = ESP32Link({"esp32": {"port": args.port, "baud": args.baud}})

    if args.source == "file":
        if not args.file:
            parser.error("--file is required with --source file")
        with open(args.file, "r", encoding="utf-8") as fh:
            for line in fh:
                link.process_line(line)
        for evt in link.events():
            print(json.dumps(evt))
        return 0

    link.start()
    stop_evt = threading.Event()
    try:
        while not stop_evt.is_set():
            link.step()
            for evt in link.events():
                print(json.dumps(evt), flush=True)
            stop_evt.wait(0.02)
    except KeyboardInterrupt:
        pass
    finally:
        link.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
