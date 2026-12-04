"""board/runtime/selftest.py - Boot self-test bookkeeping for the brain (spec §9.5 step 4).

Each process reports its own checks as ``self_test`` events:

    p_capture  frame             one camera frame written to shared memory
    p_vision   engines_loaded    person detector on its configured backend (TensorRT on the
                                 board), face models, and the spill classifier if enabled
    p_io       esp32_pong        the ESP32 answered a ping
    p_audio    vosk_loaded       Vosk model and grammar recognizer created
    p_audio    prompts_rendered  every fixed-text prompt has a non-empty pre-rendered WAV

The brain records each result in the audit log as a boot record and leaves the boot
SAFE-IDLE only when every required check has passed and T_BOOT_STABLE has then elapsed
with all heartbeats healthy (§9.5 step 5). A failed check is final: it keeps SAHAY in
SAFE-IDLE until a person fixes the cause and restarts main.py.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

# check name -> the only process allowed to report it
BOOT_CHECKS: Dict[str, str] = {
    "frame": "p_capture",
    "engines_loaded": "p_vision",
    "esp32_pong": "p_io",
    "vosk_loaded": "p_audio",
    "prompts_rendered": "p_audio",
}


class BootSelfTest:
    """Tracks the §9.5 boot checks reported by the processes."""

    def __init__(self, required: Optional[List[str]] = None):
        self.required: List[str] = list(BOOT_CHECKS) if required is None else list(required)
        self.results: Dict[str, Dict[str, Any]] = {}
        self.passed_at: Optional[float] = None  # monotonic time the last required check passed

    @staticmethod
    def accepts(data: Dict[str, Any]) -> bool:
        """Known check, reported by the process that owns it."""
        return BOOT_CHECKS.get(str(data.get("check"))) == str(data.get("proc"))

    def record(self, data: Dict[str, Any], now: float) -> bool:
        """Store one accepted self_test result. Returns True if it changed the stored result.

        A failure is sticky: a later pass for the same check is ignored (restart required).
        """
        check = str(data["check"])
        prev = self.results.get(check)
        if prev is not None and not prev["ok"]:
            return False
        cur = {"ok": bool(data["ok"]), "proc": str(data["proc"]), "detail": str(data.get("detail", ""))}
        self.results[check] = cur
        if self.passed and self.passed_at is None:
            self.passed_at = float(now)
        return prev is None or prev["ok"] != cur["ok"]

    @property
    def failed(self) -> List[str]:
        return [c for c in self.required if c in self.results and not self.results[c]["ok"]]

    @property
    def pending(self) -> List[str]:
        return [c for c in self.required if c not in self.results]

    @property
    def passed(self) -> bool:
        return not self.pending and not self.failed
