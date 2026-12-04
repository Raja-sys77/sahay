"""board/runtime/livestate.py - what the brain currently sees, written to a local file.

p_brain feeds every event it receives and every command it sends into LiveState, which
rewrites logs/live_state.json a few times a second. webapp/server.py only reads that file.
Nothing here changes a decision, and nothing here uses the network. A write failure is logged
and ignored.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections import deque
from typing import Any, Callable, Deque, Dict, Optional

logger = logging.getLogger("sahay.runtime.livestate")

FILE_NAME = "live_state.json"
WRITE_EVERY_S = 0.25
HISTORY = 12


class LiveState:
    def __init__(self, log_dir: str, profile: str, clock: Callable[[], float] = time.time):
        self.path = os.path.join(log_dir, FILE_NAME)
        self.profile = profile
        self._clock = clock
        self._last_write = 0.0
        self._write_failed = False
        self.persons: Optional[Dict[str, Any]] = None
        self.face: Optional[Dict[str, Any]] = None
        self.hazards: Dict[str, Dict[str, Any]] = {}
        self.latest: Dict[str, Dict[str, Any]] = {}
        self.procs: Dict[str, Dict[str, Any]] = {}
        self.heard: Deque[Dict[str, Any]] = deque(maxlen=HISTORY)
        self.said: Deque[Dict[str, Any]] = deque(maxlen=HISTORY)
        self.commands: Deque[Dict[str, Any]] = deque(maxlen=HISTORY)
        self.faults: Deque[Dict[str, Any]] = deque(maxlen=HISTORY)

    def on_event(self, msg: Dict[str, Any]) -> None:
        try:
            self._on_event(msg)
        except Exception as exc:  # a display problem must never reach the brain loop
            logger.warning("live state ignored an event: %s", exc)

    def _on_event(self, msg: Dict[str, Any]) -> None:
        etype, data, now = msg.get("type"), dict(msg.get("data") or {}), self._clock()
        item = {"at": now, **data}
        if etype == "heartbeat":
            self.procs[str(data["proc"])] = {"at": now, "loop_hz": data.get("loop_hz")}
        elif etype == "person_present":
            self.persons = item
        elif etype == "person_absent":
            self.persons, self.face = {"at": now, "count": 0, "boxes": [], "zone": None}, None
        elif etype == "face_result":
            self.face = item
        elif etype == "floor_hazard":
            if data.get("cleared"):
                self.hazards.pop(str(data["hazard_id"]), None)
            else:
                self.hazards[str(data["hazard_id"])] = item
        elif etype in ("voice_command", "confirm_input"):
            self.heard.append({"type": etype, "source": msg.get("source"), **item})
        elif etype == "fault":
            self.faults.append(item)
        elif etype == "io_ack":
            if not data.get("ok", True):
                self.faults.append({"at": now, "proc": "p_io", "what": "not executed", "detail": data.get("err")})
        elif etype in ("temp_reading", "lidar_presence", "lidar_obstacle", "override", "say_done"):
            self.latest[etype] = item

    def on_command(self, cmd: Dict[str, Any]) -> None:
        try:
            ctype, data, now = cmd.get("type"), dict(cmd.get("data") or {}), self._clock()
            if ctype == "say":
                self.said.append({"at": now, "text": data.get("text")})
            elif ctype in ("lamp", "ir_send", "gesture_enable", "asr_mode"):
                self.commands.append({"at": now, "type": ctype, **data})
        except Exception as exc:
            logger.warning("live state ignored a command: %s", exc)

    def snapshot(self, brain: Dict[str, Any], running: bool = True) -> Dict[str, Any]:
        return {
            "written_at": self._clock(),
            "running": running,
            "profile": self.profile,
            "brain": brain,
            "persons": self.persons,
            "face": self.face,
            "hazards": list(self.hazards.values()),
            "latest": self.latest,
            "processes": self.procs,
            "heard": list(self.heard),
            "said": list(self.said),
            "commands": list(self.commands),
            "faults": list(self.faults),
        }

    def write(self, brain_fn: Callable[[], Dict[str, Any]], running: bool = True, force: bool = False) -> None:
        now = self._clock()
        if not force and now - self._last_write < WRITE_EVERY_S:
            return
        self._last_write = now
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.snapshot(brain_fn(), running), f, default=str)
            os.replace(tmp, self.path)
            self._write_failed = False
        except Exception as exc:
            if not self._write_failed:
                logger.warning("could not write %s: %s", self.path, exc)
            self._write_failed = True


def write_json_atomic(path: str, obj: Any) -> bool:
    """Write obj as JSON via a temp file + rename, so a reader never sees half a file."""
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, default=str)
        os.replace(tmp, path)
        return True
    except Exception as exc:
        logger.warning("could not write %s: %s", path, exc)
        return False


def brain_view(adapter: Any, boot: Any) -> Dict[str, Any]:
    """Read-only picture of the decision side."""
    fsm = adapter.fsm
    plan = fsm.current_plan
    return {
        "safe_idle": bool(adapter.context.safe_idle),
        "safe_idle_cause": adapter.context.safe_idle_cause if adapter.context.safe_idle else None,
        "fsm": fsm.state.name,
        "prompt": plan.prompt_text if plan else None,
        "tier": plan.tier if plan else None,
        "reprompts": fsm.reprompt_count if plan else 0,
        "boot_checks": boot.results,
        "boot_pending": boot.pending,
    }
