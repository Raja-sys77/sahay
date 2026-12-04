"""board/runtime/watchdog.py - Heartbeat tracking and dead-process detection (§9.3)"""

from __future__ import annotations
import time
from typing import Dict, Iterable, List, Optional


class Watchdog:
    """Monitors per-process heartbeats against DEAD_AFTER_S."""

    def __init__(
        self,
        roles: Iterable[str],
        dead_after_s: float = 3.0,
        start_time: Optional[float] = None,
    ):
        self.dead_after_s = float(dead_after_s)
        t0 = time.monotonic() if start_time is None else float(start_time)
        self._roles: List[str] = list(roles)
        self.last_seen: Dict[str, float] = {r: t0 for r in self._roles}
        self.loop_hz: Dict[str, float] = {r: 0.0 for r in self._roles}

    @property
    def roles(self) -> List[str]:
        return list(self._roles)

    def record_heartbeat(
        self,
        proc: str,
        timestamp: Optional[float] = None,
        loop_hz: float = 0.0,
    ) -> None:
        if proc in self.last_seen:
            self.last_seen[proc] = time.monotonic() if timestamp is None else float(timestamp)
            self.loop_hz[proc] = float(loop_hz)

    def dead_procs(self, current_time: Optional[float] = None) -> List[str]:
        now = time.monotonic() if current_time is None else float(current_time)
        return [
            proc
            for proc, last in self.last_seen.items()
            if (now - last) > self.dead_after_s
        ]

    def all_alive(self, current_time: Optional[float] = None) -> bool:
        return len(self.dead_procs(current_time=current_time)) == 0
