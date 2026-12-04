"""board/runtime/operator_inbox.py - the only way the web app can ask the runtime to do anything.

The web app (webapp/server.py) writes one small JSON request per file into
<log_dir>/operator_inbox/. p_brain drains that folder a few times a second and turns each
request into an ordinary event that goes through the same validation, policy and
confirm-before-act path as the camera and microphone:

    {"action": "stop"}                 -> override pressed  (Rule 1: SAFE-IDLE, tokens revoked)
    {"action": "resume"}               -> override released (SAFE-IDLE clears only by the §9.4 rules)
    {"action": "command", "text": ...} -> voice_command parsed with the same grammar as speech

There is deliberately no request that answers a pending Tier 1 prompt: "yes" must come from
the person in the room, by voice or gesture. Every request, accepted or rejected, is audited.
"""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common.schemas import make_event

logger = logging.getLogger("sahay.runtime.operator_inbox")

INBOX = "operator_inbox"
SOURCE = "dashboard"
ACTIONS = ("stop", "resume", "command")
MAX_TEXT = 80
MAX_PER_DRAIN = 20


class OperatorRequestError(ValueError):
    pass


def inbox_dir(log_dir: str | Path) -> Path:
    return Path(log_dir) / INBOX


def check_request(req: Any) -> Dict[str, Any]:
    """Return a clean request or raise OperatorRequestError. Used by both sides."""
    if not isinstance(req, dict):
        raise OperatorRequestError("request must be a JSON object")
    action = req.get("action")
    if action not in ACTIONS:
        raise OperatorRequestError(f"unknown action {action!r}; allowed: {', '.join(ACTIONS)}")
    out: Dict[str, Any] = {"action": action}
    if action == "command":
        text = req.get("text")
        if not isinstance(text, str) or not text.strip():
            raise OperatorRequestError("command needs a non-empty text")
        text = " ".join(text.lower().split())
        if len(text) > MAX_TEXT:
            raise OperatorRequestError(f"command text longer than {MAX_TEXT} characters")
        out["text"] = text
    return out


def submit(log_dir: str | Path, req: Any) -> str:
    """Web-app side: validate and drop one request file (atomic rename). Returns its id."""
    clean = check_request(req)
    folder = inbox_dir(log_dir)
    folder.mkdir(parents=True, exist_ok=True)
    rid = f"{time.time():.6f}_{uuid.uuid4().hex[:8]}"
    clean.update({"id": rid, "submitted_at": time.time()})
    tmp = folder / f".{rid}.tmp"
    tmp.write_text(json.dumps(clean), encoding="utf-8")
    os.replace(tmp, folder / f"{rid}.json")
    return rid


def drain(log_dir: str | Path, limit: int = MAX_PER_DRAIN) -> List[Tuple[str, Any]]:
    """Brain side: read and remove up to `limit` request files, oldest first.

    Returns (file name, parsed JSON or the error text). Unreadable files are removed too, so a
    bad file can never block the inbox."""
    folder = inbox_dir(log_dir)
    try:
        names = sorted(n for n in os.listdir(folder) if n.endswith(".json"))[:limit]
    except FileNotFoundError:
        return []
    out: List[Tuple[str, Any]] = []
    for name in names:
        path = folder / name
        try:
            out.append((name, json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, ValueError) as exc:
            out.append((name, f"unreadable: {exc}"))
        try:
            path.unlink()
        except OSError as exc:
            logger.warning("could not remove operator request %s: %s", name, exc)
    return out


def to_event(req: Any, commands_cfg: Any) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """Turn one drained request into (event or None, audit record)."""
    from board.audio.asr import parse_command_intent

    audit: Dict[str, Any] = {"ts": time.time(), "event": "operator_request", "source": SOURCE}
    try:
        clean = check_request(req)
    except OperatorRequestError as exc:
        audit.update({"accepted": False, "reason": str(exc), "request": str(req)[:200]})
        return None, audit
    audit.update({"action": clean["action"], "id": req.get("id") if isinstance(req, dict) else None})
    if clean["action"] in ("stop", "resume"):
        event = make_event("override", {"pressed": clean["action"] == "stop"}, source=SOURCE)
        audit["accepted"] = True
        return event, audit
    audit["text"] = clean["text"]
    parsed = parse_command_intent(clean["text"], commands_cfg)
    if parsed is None:
        audit.update({"accepted": False, "reason": "not a known command (same grammar as speech)"})
        return None, audit
    intent, slots = parsed
    event = make_event(
        "voice_command",
        {"intent": intent, "slots": slots, "text": clean["text"], "conf": 1.0},
        source=SOURCE,
    )
    audit.update({"accepted": True, "intent": intent, "slots": slots})
    return event, audit
