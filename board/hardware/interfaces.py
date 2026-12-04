"""board/hardware/interfaces.py - Abstract Hardware Interfaces for SAHAY

Hardware abstractions for:
- CameraSensor
- MicrophoneSensor
- AudioSpeaker
- StatusLED
- ScanningLiDAR
- GPIOPin

Host tests run against in-memory test drivers.
Board runtime on the Jetson fills in the concrete drivers.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from typing import List, Tuple, Optional, Dict, Any
import numpy as np


class CameraSensor(ABC):
    """Abstract interface for video capture."""

    @abstractmethod
    def open(self) -> bool:
        """Open camera device."""
        pass

    @abstractmethod
    def read_frame(self) -> Tuple[bool, Optional[np.ndarray]]:
        """Return (success, frame_bgr) where frame is a numpy ndarray."""
        pass

    @abstractmethod
    def close(self) -> None:
        """Release camera device."""
        pass

    @abstractmethod
    def get_resolution(self) -> Tuple[int, int]:
        """Return (width, height)."""
        pass


class MicrophoneSensor(ABC):
    """Abstract interface for audio capture."""

    @abstractmethod
    def start_stream(self, sample_rate: int = 16000, chunk_size: int = 1024) -> bool:
        """Start capturing audio stream."""
        pass

    @abstractmethod
    def read_chunk(self) -> Optional[np.ndarray]:
        """Read a chunk of float32/int16 PCM audio samples."""
        pass

    @abstractmethod
    def stop_stream(self) -> None:
        """Stop capturing audio stream."""
        pass


class AudioSpeaker(ABC):
    """Abstract interface for audio / TTS playback."""

    @abstractmethod
    def play_wav(self, wav_path_or_bytes: str | bytes) -> bool:
        """Play a WAV audio file or buffer."""
        pass

    @abstractmethod
    def stop(self) -> None:
        """Stop ongoing audio playback."""
        pass


class StatusLED(ABC):
    """Abstract interface for HCI visual indicator cues."""

    @abstractmethod
    def set_color(self, color: str) -> None:
        """Set LED color: 'off', 'amber', 'green', 'red'."""
        pass

    @abstractmethod
    def get_color(self) -> str:
        """Return current LED color."""
        pass


class ScanningLiDAR(ABC):
    """Abstract interface for 2D scanning LiDAR."""

    @abstractmethod
    def start_scanning(self) -> bool:
        """Start motor rotation and scan stream."""
        pass

    @abstractmethod
    def get_full_scan(self) -> List[Tuple[float, float, float]]:
        """Return list of (angle_deg, distance_mm, quality)."""
        pass

    @abstractmethod
    def stop_scanning(self) -> None:
        """Stop LiDAR motor and scan stream."""
        pass


class GPIOPin(ABC):
    """Abstract interface for general purpose low-voltage digital I/O."""

    @abstractmethod
    def setup(self, direction: str) -> None:
        """direction: 'in' or 'out'."""
        pass

    @abstractmethod
    def write(self, value: int) -> None:
        """value: 0 or 1."""
        pass

    @abstractmethod
    def read(self) -> int:
        """return: 0 or 1."""
        pass
