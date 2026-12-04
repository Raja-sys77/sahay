"""board/brain/context.py - Mutable context tracker feeding pure policy engine

Maintains occupancy (camera OR LiDAR presence), temperature dwell above TEMP_HIGH,
zone/rule suppression timestamps, 1-hour Tier 1 prompt cap, manual hold, quiet hours,
greeting cooldowns, and boot stability (§7.1, §11.4).
"""

from __future__ import annotations
from datetime import datetime
from typing import Any, Dict, List, Optional, Set
from common.config import PolicyConfig, ZonesConfig
from board.policy.engine import ContextState, is_in_quiet_hours

_FRAME_RECOVERY_EVENTS = {"person_present", "person_absent", "floor_hazard", "face_result"}
_RECOVERABLE_FAULT_WHATS = {"no_frames", "esp32_disconnect"}


class ContextTracker:
    """Tracks live room and safety state to produce immutable ContextState snapshots."""

    def __init__(self, policy_cfg: PolicyConfig, start_time_s: float = 0.0, boot_stable: bool = False):
        self.policy_cfg = policy_cfg
        self.boot_start_s = float(start_time_s)
        self.boot_stable = bool(boot_stable)
        self.safe_idle = False
        self.override_pressed = False
        self.safe_idle_cause: Optional[str] = None
        self.active_faults: Set[str] = set()
        self.watchdog_dead: bool = False
        self.dead_procs: List[str] = []
        self._booting_pending: bool = False
        self._safe_idle_stable_since_s: Optional[float] = None

        self.camera_present = False
        self.lidar_present = False
        self.occupied = False
        self.occupied_since_s: Optional[float] = None
        self.last_seen_s: Optional[float] = None
        self._last_transition: Optional[str] = None

        self.known_people_present: List[str] = []
        self.current_temp_c: float = 0.0
        self.has_temp_reading: bool = False
        self.temp_high_since_s: Optional[float] = None

        self.lamp_state: bool = False
        self.manual_hold_until_s: float = 0.0
        self.zone_last_plan_time_s: Dict[str, float] = {}
        self.last_greet_time_s: Dict[str, float] = {}
        self.prompt_timestamps: List[float] = []
        self.pending_plan_active: bool = False

        # Rule 9: hazards observed while unoccupied, stored for re-evaluation on entry
        self.unoccupied_hazards: Dict[str, Dict[str, Any]] = {}

    def _recompute_occupancy(self, now: float) -> Optional[str]:
        now_occupied = self.camera_present or self.lidar_present
        transition: Optional[str] = None
        if now_occupied and not self.occupied:
            self.occupied = True
            self.occupied_since_s = now
            self.last_seen_s = now
            transition = "absent->present"
        elif now_occupied and self.occupied:
            self.last_seen_s = now
        elif not now_occupied and self.occupied:
            self.occupied = False
            self.last_seen_s = now
            transition = "present->absent"
        self._last_transition = transition
        return transition

    def _has_blocking_cause(self) -> bool:
        return self.watchdog_dead or self.override_pressed or bool(self.active_faults)

    def _clear_faults_by_what(self, what_targets: Set[str]) -> bool:
        removed = {
            f
            for f in self.active_faults
            if f.startswith("fault:") and f.rsplit(":", 1)[-1] in what_targets
        }
        if not removed:
            return False
        self.active_faults -= removed
        return True

    def _clear_recoverable_faults_for_proc(self, proc: str, detail: str = "") -> bool:
        targets = set()
        for w in _RECOVERABLE_FAULT_WHATS:
            if w in detail:
                targets.add(w)
        if targets:
            return self._clear_faults_by_what(targets)

        removed = {
            f
            for f in self.active_faults
            if f.startswith("fault:")
            and f.rsplit(":", 1)[-1] in _RECOVERABLE_FAULT_WHATS
            and (
                f.startswith(f"fault:{proc}:")
                or (proc in {"p_io", "io.esp32"} and f.endswith(":esp32_disconnect"))
                or (proc in {"p_capture", "capture.service", "p_vision"} and f.endswith(":no_frames"))
            )
        }
        if not removed:
            return False
        self.active_faults -= removed
        return True

    def _sync_safe_idle_after_event(self, was_blocked: bool, now: float) -> None:
        if not self.safe_idle:
            return
        if self._has_blocking_cause():
            self._safe_idle_stable_since_s = None
            if not self.watchdog_dead:
                if self.safe_idle_cause == "override_pressed" and not self.override_pressed and self.active_faults:
                    self.safe_idle_cause = sorted(self.active_faults)[0]
                elif (
                    self.safe_idle_cause is not None
                    and self.safe_idle_cause.startswith("fault:")
                    and self.safe_idle_cause not in self.active_faults
                ):
                    if self.active_faults:
                        self.safe_idle_cause = sorted(self.active_faults)[0]
                    elif self.override_pressed:
                        self.safe_idle_cause = "override_pressed"
        elif was_blocked or self._safe_idle_stable_since_s is None:
            self._safe_idle_stable_since_s = float(now)

    def update_from_event(self, msg: Dict[str, Any], now: float) -> Optional[str]:
        """Update internal context from a validated Stage 3 event envelope."""
        etype = msg["type"]
        data = msg["data"]
        transition: Optional[str] = None
        was_blocked = self._has_blocking_cause()

        if etype == "person_present":
            self.camera_present = int(data.get("count", 0)) > 0
            transition = self._recompute_occupancy(now)
        elif etype == "person_absent":
            self.camera_present = False
            if self.last_seen_s is None:
                self.last_seen_s = now - float(data.get("since_s", 0.0))
            transition = self._recompute_occupancy(now)
        elif etype == "lidar_presence":
            self.lidar_present = bool(data.get("present", False))
            transition = self._recompute_occupancy(now)
        elif etype == "temp_reading":
            temp_c = float(data["celsius"])
            self.current_temp_c = temp_c
            self.has_temp_reading = True
            if temp_c > self.policy_cfg.thresholds.TEMP_HIGH:
                if self.temp_high_since_s is None:
                    self.temp_high_since_s = now
            else:
                self.temp_high_since_s = None
            self._clear_faults_by_what({"esp32_disconnect"})
        elif etype == "override":
            self.override_pressed = bool(data.get("pressed", False))
            if not self.override_pressed:
                self._clear_faults_by_what({"esp32_disconnect"})
        elif etype == "face_result":
            label = data.get("label")
            name = data.get("name")
            if label in {"resident", "helper"} and name:
                if name not in self.known_people_present:
                    self.known_people_present.append(name)
        elif etype == "floor_hazard" and data.get("cleared", False):
            hz_id = str(data.get("hazard_id", ""))
            self.unoccupied_hazards.pop(hz_id, None)
        elif etype == "io_ack":
            if bool(data.get("ok", False)):
                self._clear_faults_by_what({"esp32_disconnect"})
        elif etype == "fault":
            what = str(data.get("what", ""))
            proc = str(data.get("proc", ""))
            detail = str(data.get("detail", ""))
            if what in {"frames_resumed", "no_frames_cleared"}:
                self._clear_faults_by_what({"no_frames"})
            elif what in {"esp32_reconnected", "esp32_recovered", "esp32_connected"}:
                self._clear_faults_by_what({"esp32_disconnect"})
            elif what == "recovered":
                self._clear_recoverable_faults_for_proc(proc, detail)

        if etype in _FRAME_RECOVERY_EVENTS:
            self._clear_faults_by_what({"no_frames"})

        self._sync_safe_idle_after_event(was_blocked, now)
        return transition

    def record_prompt_issued(self, now: float) -> None:
        cutoff = now - 3600.0
        self.prompt_timestamps = [t for t in self.prompt_timestamps if t >= cutoff]
        self.prompt_timestamps.append(now)

    def prompts_in_last_hour(self, now: float) -> int:
        cutoff = now - 3600.0
        self.prompt_timestamps = [t for t in self.prompt_timestamps if t >= cutoff]
        return len(self.prompt_timestamps)

    def record_suppression(self, key: str, now: float) -> None:
        self.zone_last_plan_time_s[key] = now

    def record_greeting(self, person_id: str, now: float) -> None:
        self.last_greet_time_s[person_id] = now

    def set_manual_hold(self, now: float) -> None:
        self.manual_hold_until_s = now + self.policy_cfg.timings.T_MANUAL_HOLD

    def enter_safe_idle(self, cause: str, now: Optional[float] = None) -> None:
        self.safe_idle = True
        self.boot_stable = False
        t_now = self.boot_start_s if (now is None and cause == "booting") else now

        if cause == "booting":
            self._booting_pending = True
            if not self.watchdog_dead:
                self.safe_idle_cause = cause
            if not self._has_blocking_cause() and self._safe_idle_stable_since_s is None and t_now is not None:
                self._safe_idle_stable_since_s = float(t_now)
            return

        if cause == "override_pressed":
            self.override_pressed = True
            self._safe_idle_stable_since_s = None
            if not self.watchdog_dead:
                self.safe_idle_cause = cause
            return

        if cause.startswith("watchdog_dead:"):
            self.watchdog_dead = True
            procs_part = cause.split(":", 1)[1]
            for proc in procs_part.split(","):
                p = proc.strip()
                if p and p not in self.dead_procs:
                    self.dead_procs.append(p)
            self.safe_idle_cause = cause
            self._safe_idle_stable_since_s = None
            return

        self.active_faults.add(cause)
        self._safe_idle_stable_since_s = None
        if not self.watchdog_dead:
            self.safe_idle_cause = cause

    def try_clear_safe_idle(self, now: float, all_procs_alive: bool) -> bool:
        if not self.safe_idle:
            return True
        if self.watchdog_dead:
            return False
        if self._has_blocking_cause():
            self._safe_idle_stable_since_s = None
            return False
        if not all_procs_alive:
            self._safe_idle_stable_since_s = None
            return False
        if self._safe_idle_stable_since_s is None:
            self._safe_idle_stable_since_s = float(now)
        if (float(now) - self._safe_idle_stable_since_s) < self.policy_cfg.timings.T_BOOT_STABLE:
            return False
        self.safe_idle = False
        self.safe_idle_cause = None
        self._booting_pending = False
        self._safe_idle_stable_since_s = None
        self.boot_stable = True
        return True

    def update_boot_stability(self, now: float, all_procs_alive: bool = True) -> bool:
        if self.safe_idle:
            self.boot_stable = False
            return False
        if all_procs_alive and (now - self.boot_start_s) >= self.policy_cfg.timings.T_BOOT_STABLE:
            self.boot_stable = True
        return self.boot_stable

    def snapshot(
        self,
        now: float,
        zone: Optional[str] = None,
        zones_cfg: Optional[ZonesConfig] = None,
        command_slots: Optional[Dict[str, Any]] = None,
        time_of_day: Optional[str] = None,
        occupancy_transition: Optional[str] = None,
        is_face_enrolled: bool = True,
        face_similarity: float = 1.0,
    ) -> ContextState:
        tod = time_of_day or datetime.now().strftime("%H:%M")
        quiet = False
        if self.policy_cfg.quiet_hours.enabled:
            quiet = is_in_quiet_hours(
                tod,
                self.policy_cfg.quiet_hours.start,
                self.policy_cfg.quiet_hours.end,
            )

        vacancy_s = 0.0
        if not self.occupied and self.last_seen_s is not None:
            vacancy_s = max(0.0, now - self.last_seen_s)

        dwell_s = 0.0
        if self.temp_high_since_s is not None:
            dwell_s = max(0.0, now - self.temp_high_since_s)

        zone_excl = False
        is_walkway = False
        if zones_cfg and zone and zone in zones_cfg.zones:
            zcfg = zones_cfg.zones[zone]
            zone_excl = zcfg.exclusion
            is_walkway = zcfg.walkway

        slots = dict(command_slots or {})
        if not self.has_temp_reading and "has_reading" not in slots:
            slots["has_reading"] = False
        elif self.has_temp_reading and "has_reading" not in slots:
            slots["has_reading"] = True

        return ContextState(
            occupancy="present" if self.occupied else "absent",
            occupancy_transition=occupancy_transition,
            vacancy_duration_s=vacancy_s,
            current_temp_c=self.current_temp_c,
            temp_dwell_s=dwell_s,
            time_of_day=tod,
            is_quiet_hours=quiet,
            is_face_enrolled=is_face_enrolled,
            face_similarity=face_similarity,
            zone_last_plan_time_s=dict(self.zone_last_plan_time_s),
            current_time_s=now,
            prompts_issued_last_hour=self.prompts_in_last_hour(now),
            zone_exclusion=zone_excl,
            safe_idle=self.safe_idle,
            override_pressed=self.override_pressed,
            boot_stable=self.boot_stable,
            lamp_state=self.lamp_state,
            manual_hold_until_s=self.manual_hold_until_s,
            last_greet_time_s=dict(self.last_greet_time_s),
            pending_plan_active=self.pending_plan_active,
            is_walkway=is_walkway,
            command_slots=slots,
            occupied_since_s=self.occupied_since_s,
            last_seen_s=self.last_seen_s,
            known_people_present=list(self.known_people_present),
            temp_high_since_s=self.temp_high_since_s,
        )
