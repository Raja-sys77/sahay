"""board/io/ldrobot.py - reader for 2D LiDARs that stream LDROBOT-format packets.

Packet (47 bytes, little endian): 0x54 0x2C, speed u16 (deg/s), start angle u16 (0.01 deg),
12 x (distance u16 mm, intensity u8), end angle u16 (0.01 deg), timestamp u16, CRC-8 (poly 0x4D).
The sensor streams on its own; nothing is written to it. Angles increase clockwise, as on RPLIDAR.
Iteration yields one rotation as [(quality, angle_deg, distance_mm), ...], the shape LidarProcessor
already reads from the rplidar library.
"""

from __future__ import annotations

import time
from typing import Any, List, Optional, Tuple

PACKET_LEN = 47
POINTS = 12
HEADER = b"\x54\x2c"
BACKLOG_BYTES = 6000  # about half a second at 115200 baud; older data is stale

Point = Tuple[int, float, float]


def crc8(data: bytes) -> int:
    c = 0
    for x in data:
        c ^= x
        for _ in range(8):
            c = ((c << 1) ^ 0x4D) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


class PacketDecoder:
    """Turns a byte stream into complete rotations. Packets with a bad CRC are dropped."""

    def __init__(self) -> None:
        self.good = 0
        self.bad = 0
        self.reset()

    def reset(self) -> None:
        self._buf = bytearray()
        self._scan: List[Point] = []
        self._last_angle: Optional[float] = None
        self._whole = False  # the rotation in progress was seen from its start

    def feed(self, data: bytes) -> List[List[Point]]:
        self._buf += data
        done: List[List[Point]] = []
        while True:
            i = self._buf.find(HEADER)
            if i < 0:
                del self._buf[:-1]
                return done
            del self._buf[:i]
            if len(self._buf) < PACKET_LEN:
                return done
            f = bytes(self._buf[:PACKET_LEN])
            if crc8(f[:-1]) != f[-1]:
                self.bad += 1
                del self._buf[:1]
                continue
            self.good += 1
            del self._buf[:PACKET_LEN]
            start = (f[4] | f[5] << 8) / 100.0
            end = (f[42] | f[43] << 8) / 100.0
            step = ((end - start) % 360.0) / (POINTS - 1)
            for n in range(POINTS):
                o = 6 + 3 * n
                angle = (start + step * n) % 360.0
                if self._last_angle is not None and angle < self._last_angle - 180.0:
                    if self._whole and self._scan:
                        done.append(self._scan)
                    self._scan, self._whole = [], True
                self._last_angle = angle
                dist = f[o] | f[o + 1] << 8
                if dist > 0:
                    self._scan.append((f[o + 2], angle, float(dist)))


class LDRobotLidar:
    """Serial LiDAR with the calls LidarProcessor makes on the rplidar driver."""

    def __init__(self, port: str, baud: int = 115200, timeout_s: float = 1.0,
                 open_timeout_s: float = 3.0, serial_port: Optional[Any] = None) -> None:
        if serial_port is None:
            import serial  # pyserial, provided by the system on the Jetson

            serial_port = serial.Serial(port, baud, timeout=0.05)
        self._ser = serial_port
        self._timeout_s = timeout_s
        self.decoder = PacketDecoder()
        self._ready: List[List[Point]] = []
        try:
            self._ser.reset_input_buffer()
            self._ready.append(self._read_scan(open_timeout_s))  # open only if data decodes
        except Exception:
            self._ser.close()
            raise

    def _read_scan(self, timeout_s: float) -> List[Point]:
        deadline = time.monotonic() + timeout_s
        while not self._ready:
            if self._ser.in_waiting > BACKLOG_BYTES:
                self._ser.reset_input_buffer()
                self.decoder.reset()
            self._ready.extend(self.decoder.feed(self._ser.read(max(PACKET_LEN, self._ser.in_waiting))))
            if not self._ready and time.monotonic() >= deadline:
                raise TimeoutError(f"no complete LiDAR rotation in {timeout_s:g} s "
                                   f"(packets ok {self.decoder.good}, bad {self.decoder.bad})")
        return self._ready.pop(0)

    def iter_scans(self) -> "LDRobotLidar":
        return self

    def __iter__(self) -> "LDRobotLidar":
        return self

    def __next__(self) -> List[Point]:
        return self._read_scan(self._timeout_s)

    def stop(self) -> None:
        pass

    def stop_motor(self) -> None:
        pass  # the motor runs whenever the sensor is powered

    def disconnect(self) -> None:
        self._ser.close()
