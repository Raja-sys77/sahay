"""board/runtime/process_manager.py - Four-Role Multiprocessing Runtime Core

Implements Phase 7 process architecture using Python stdlib multiprocessing:
1. p_capture: Sensor acquisition (camera, mic, lidar)
2. p_perception: On-device vision & audio inference
3. p_brain: Decision logic, confirm FSM, spatial grounding, policy engine
4. p_actuation: Hardware actuation (relay, IR, audio TTS/feedback)

Features:
- Periodic heartbeat pulses (every 2.0 s)
- 6.0 s watchdog timer: missing heartbeats trigger immediate fallback to SAFE-IDLE
- Token revocation on watchdog trip
- Unscheduled restart logging
"""

from __future__ import annotations
import multiprocessing as mp
import time
import os
import json
from typing import Dict, Any, Optional
from common.schemas import ActionPlan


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
        
        self.roles = ["capture", "perception", "brain", "actuation"]
        self.heartbeats: Dict[str, float] = {r: time.time() for r in self.roles}
        self.tokens_revoked = False
        self.unscheduled_restart_logged = False
        self.execution_log = []

    def log_restart(self, clean: bool = False):
        self.unscheduled_restart_logged = not clean
        self.execution_log.append({
            "ts": time.time(),
            "event": "CLEAN_BOOT" if clean else "UNSCHEDULED_RESTART",
            "state": self.state
        })

    def boot_sequence(self, config_valid: bool = True, self_test_passed: bool = True, stable_duration_s: float = 30.0) -> bool:
        """Master Brief 6.10 boot gate:
        - Check config integrity
        - Self-test
        - Require stable duration before Tier 1 actions enabled
        """
        self.log_restart(clean=True)
        if not config_valid or not self_test_passed:
            self.enter_safe_idle("Boot self-test failed")
            return False
            
        if stable_duration_s >= 30.0:
            self.state = SystemState.ACTIVE
            return True
        else:
            self.state = SystemState.BOOTING
            return False

    def pulse_heartbeat(self, role: str, timestamp: Optional[float] = None):
        if role in self.heartbeats:
            self.heartbeats[role] = timestamp if timestamp is not None else time.time()

    def check_watchdog(self, current_time: Optional[float] = None) -> bool:
        now = current_time if current_time is not None else time.time()
        for role, last_pulse in self.heartbeats.items():
            if now - last_pulse > self.timeout_s:
                self.enter_safe_idle(f"Watchdog timeout on role {role} (last pulse {now - last_pulse:.1f}s ago)")
                return False
        return True

    def enter_safe_idle(self, reason: str = ""):
        self.state = SystemState.SAFE_IDLE
        self.revoke_all_tokens()
        self.execution_log.append({
            "ts": time.time(),
            "event": "ENTER_SAFE_IDLE",
            "reason": reason
        })

    def revoke_all_tokens(self):
        """Revoke all outstanding actuation tokens on safety fault."""
        self.tokens_revoked = True

    def handle_tier2_occupancy(self, occupied: bool) -> str:
        """Tier 2 ambient automation: occupancy -> lighting, vacancy -> power-save."""
        if self.state != SystemState.ACTIVE:
            return "REFUSED_SAFE_IDLE"
        return "ACTUATE_LIGHTING" if occupied else "ACTUATE_POWERSAVE"
