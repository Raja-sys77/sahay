"""board/runtime/process_manager.py - Runtime state and Watchdog-backed manager

Preserves SystemState and RuntimeManager API for tests/test_runtime_manager.py
while delegating heartbeat/dead-process detection to Watchdog.
"""

from __future__ import annotations
import time
from typing import Dict, List, Optional
from board.runtime.watchdog import Watchdog


class SystemState:
    BOOTING = "BOOTING"
    ACTIVE = "ACTIVE"
    SAFE_IDLE = "SAFE_IDLE"
    SHUTDOWN = "SHUTDOWN"


class RuntimeManager:
    def __init__(self, heartbeat_timeout_s: float = 6.0, heartbeat_interval_s: float = 2.0):
        self.timeout_s = heartbeat_timeout_s
        self.interval_s = heartbeat_interval_s
        self.state = SystemState.BOOTING

        self.roles: List[str] = ["capture", "perception", "brain", "actuation"]
        self._watchdog = Watchdog(self.roles, dead_after_s=heartbeat_timeout_s, start_time=time.time())
        self.heartbeats: Dict[str, float] = self._watchdog.last_seen
        self.tokens_revoked = False
        self.unscheduled_restart_logged = False
        self.execution_log: List[Dict[str, object]] = []

    def log_restart(self, clean: bool = False) -> None:
        self.unscheduled_restart_logged = not clean
        self.execution_log.append({
            "ts": time.time(),
            "event": "CLEAN_BOOT" if clean else "UNSCHEDULED_RESTART",
            "state": self.state,
        })

    def boot_sequence(
        self,
        config_valid: bool = True,
        self_test_passed: bool = True,
        stable_duration_s: float = 30.0,
    ) -> bool:
        """Boot gate: check config integrity, self-test, and stable duration."""
        self.log_restart(clean=True)
        if not config_valid or not self_test_passed:
            self.enter_safe_idle("Boot self-test failed")
            return False

        if stable_duration_s >= 30.0:
            self.state = SystemState.ACTIVE
            return True
        self.state = SystemState.BOOTING
        return False

    def pulse_heartbeat(self, role: str, timestamp: Optional[float] = None) -> None:
        ts = timestamp if timestamp is not None else time.time()
        self._watchdog.record_heartbeat(role, timestamp=ts)

    def check_watchdog(self, current_time: Optional[float] = None) -> bool:
        now = current_time if current_time is not None else time.time()
        dead = self._watchdog.dead_procs(current_time=now)
        if dead:
            role = dead[0]
            age = now - self.heartbeats[role]
            self.enter_safe_idle(
                f"Watchdog timeout on role {role} (last pulse {age:.1f}s ago)"
            )
            return False
        return True

    def enter_safe_idle(self, reason: str = "") -> None:
        self.state = SystemState.SAFE_IDLE
        self.revoke_all_tokens()
        self.execution_log.append({
            "ts": time.time(),
            "event": "ENTER_SAFE_IDLE",
            "reason": reason,
        })

    def revoke_all_tokens(self) -> None:
        """Revoke all outstanding actuation tokens on safety fault."""
        self.tokens_revoked = True

    def handle_tier2_occupancy(self, occupied: bool) -> str:
        """Tier 2 ambient automation: occupancy -> lighting, vacancy -> power-save."""
        if self.state != SystemState.ACTIVE:
            return "REFUSED_SAFE_IDLE"
        return "ACTUATE_LIGHTING" if occupied else "ACTUATE_POWERSAVE"
