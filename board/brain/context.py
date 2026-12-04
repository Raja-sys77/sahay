"""board/brain/context.py - Mutable context tracker feeding pure policy engine

Maintains occupancy (camera OR LiDAR presence), temperature dwell above TEMP_HIGH,
zone/rule suppression timestamps, 1-hour Tier 1 prompt cap, manual hold, quiet hours,
greeting cooldowns, and boot stability (§7.1, §11.4).
"""

from __future__ import annotations
from datetime import datetime
from typing import Any, Dict, List, Optional
from common.config import PolicyConfig, ZonesConfig
from board.policy.engine import ContextState, is_in_quiet_hours


class ContextTracker:
    """Tracks live room and safety state to produce immutable ContextState snapshots."""

    def __init__(self, policy_cfg: PolicyConfig, start_time_s: float = 0.0, boot_stable: bool = False):
        self.policy_cfg = policy_cfg
        self.boot_start_s = float(start_time_s)
        self.boot_stable = bool(boot_stable)
        self.safe_idle = False
        self.override_pressed = False
        self.safe_idle_cause: Optional[str] = None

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

    def update_from_event(self, msg: Dict[str, Any], now: float) -> Optional[str]:
        """Update internal context from a validated Stage 3 event envelope."""
        etype = msg["type"]
        data = msg["data"]
        transition: Optional[str] = None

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
        elif etype == "override":
            self.override_pressed = bool(data.get("pressed", False))
        elif etype == "face_result":
            label = data.get("label")
            name = data.get("name")
            if label in {"resident", "helper"} and name:
                if name not in self.known_people_present:
                    self.known_people_present.append(name)
        elif etype == "floor_hazard" and data.get("cleared", False):
            hz_id = str(data.get("hazard_id", ""))
            self.unoccupied_hazards.pop(hz_id, None)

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

    def enter_safe_idle(self, cause: str) -> None:
        self.safe_idle = True
        self.safe_idle_cause = cause
        self.boot_stable = False

    def try_clear_safe_idle(self, now: float, all_procs_alive: bool) -> bool:
        if not self.safe_idle:
            return True
        if self.override_pressed or not all_procs_alive:
            return False
        if (now - self.boot_start_s) < self.policy_cfg.timings.T_BOOT_STABLE:
            return False
        self.safe_idle = False
        self.safe_idle_cause = None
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
