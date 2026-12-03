"""tests/fakes.py - In-memory fake hardware drivers and stand-in actuator for host tests"""

from __future__ import annotations
import logging
from typing import Any, List, Optional, Tuple
import numpy as np
from board.hardware.interfaces import (
    CameraSensor,
    MicrophoneSensor,
    AudioSpeaker,
    StatusLED,
    ScanningLiDAR,
    GPIOPin,
)
from board.actuation.authz import TokenAuthority, AuthToken
from common.schemas import ActionPlan

logger = logging.getLogger("sahay.tests.actuation")


class FakeCameraSensor(CameraSensor):
    def __init__(self, width: int = 1920, height: int = 1080):
        self.width = width
        self.height = height
        self.is_open = False
        self.frame_count = 0

    def open(self) -> bool:
        self.is_open = True
        return True

    def read_frame(self) -> Tuple[bool, Optional[np.ndarray]]:
        if not self.is_open:
            return False, None
        self.frame_count += 1
        frame = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        return True, frame

    def close(self) -> None:
        self.is_open = False

    def get_resolution(self) -> Tuple[int, int]:
        return self.width, self.height


class FakeMicrophoneSensor(MicrophoneSensor):
    def __init__(self, sample_rate: int = 16000):
        self.sample_rate = sample_rate
        self.is_streaming = False
        self.injected_chunks: List[np.ndarray] = []

    def start_stream(self, sample_rate: int = 16000, chunk_size: int = 1024) -> bool:
        self.sample_rate = sample_rate
        self.is_streaming = True
        return True

    def read_chunk(self) -> Optional[np.ndarray]:
        if not self.is_streaming:
            return None
        if self.injected_chunks:
            return self.injected_chunks.pop(0)
        return np.zeros(1024, dtype=np.float32)

    def stop_stream(self) -> None:
        self.is_streaming = False


class FakeAudioSpeaker(AudioSpeaker):
    def __init__(self):
        self.played_items: List[str | bytes] = []
        self.is_playing = False

    def play_wav(self, wav_path_or_bytes: str | bytes) -> bool:
        self.played_items.append(wav_path_or_bytes)
        self.is_playing = True
        return True

    def stop(self) -> None:
        self.is_playing = False


class FakeStatusLED(StatusLED):
    def __init__(self):
        self.color = "off"

    def set_color(self, color: str) -> None:
        self.color = color

    def get_color(self) -> str:
        return self.color


class FakeScanningLiDAR(ScanningLiDAR):
    def __init__(self):
        self.scanning = False
        self.simulated_points: List[Tuple[float, float, float]] = []

    def start_scanning(self) -> bool:
        self.scanning = True
        return True

    def get_full_scan(self) -> List[Tuple[float, float, float]]:
        if not self.scanning:
            return []
        if self.simulated_points:
            return list(self.simulated_points)
        return [(float(deg), 2000.0, 15.0) for deg in range(360)]

    def stop_scanning(self) -> None:
        self.scanning = False


class FakeGPIOPin(GPIOPin):
    def __init__(self, pin_number: int):
        self.pin_number = pin_number
        self.direction = "out"
        self.value = 0

    def setup(self, direction: str) -> None:
        self.direction = direction

    def write(self, value: int) -> None:
        self.value = value

    def read(self) -> int:
        return self.value


class StandinActuator:
    def __init__(self, token_authority: TokenAuthority):
        self._auth = token_authority
        self.execution_log: list[dict[str, Any]] = []

    def execute(self, plan: ActionPlan, token: Optional[AuthToken], current_time: Optional[float] = None) -> bool:
        """Attempt actuation. Refuses without valid token."""
        is_valid = self._auth.verify_and_consume(token, expected_action=plan.action, current_time=current_time)
        if not is_valid:
            logger.warning(f"ACTUATION REFUSED: Invalid or missing token for plan={plan.plan_id}")
            self.execution_log.append({
                "plan_id": plan.plan_id,
                "action": plan.action,
                "status": "REFUSED_UNAUTHORIZED",
                "actuator": "STANDIN",
            })
            return False

        log_entry = {
            "plan_id": plan.plan_id,
            "action": plan.action,
            "tier": plan.tier,
            "actuator": "STANDIN",
            "status": "EXECUTED_STANDIN",
            "note": "Stand-in test load toggled",
        }
        self.execution_log.append(log_entry)
        return True
