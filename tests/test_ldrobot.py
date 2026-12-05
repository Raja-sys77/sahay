"""LDROBOT packet reader, fed with synthetic packets (no hardware)."""

import pytest

from board.io.ldrobot import LDRobotLidar, PacketDecoder, crc8
from board.io.lidar import LidarProcessor


def packet(start_deg, dist_mm=1000, quality=200):
    u = lambda v: int(v).to_bytes(2, "little")
    body = b"\x54\x2c" + u(3600) + u(round(start_deg * 100) % 36000)
    body += (u(dist_mm) + bytes([quality])) * 12
    body += u(round((start_deg + 22) * 100) % 36000) + u(0)
    return body + bytes([crc8(body)])


def rotations(n, dist_mm=1000):
    return b"".join(packet(a, dist_mm) for _ in range(n) for a in range(0, 360, 24))


class FakePort:
    def __init__(self, data):
        self.data = bytearray(data)
        self.closed = False

    @property
    def in_waiting(self):
        return min(len(self.data), 200)

    def read(self, n):
        out = bytes(self.data[:n])
        del self.data[:n]
        return out

    def reset_input_buffer(self):
        pass

    def close(self):
        self.closed = True


def test_decoder_yields_only_whole_rotations_across_split_reads():
    data, dec, scans = rotations(3), PacketDecoder(), []
    for i in range(0, len(data), 13):
        scans += dec.feed(data[i:i + 13])
    assert len(scans) == 1  # the first is partial by definition, the last is still open
    assert len(scans[0]) == 15 * 12
    assert scans[0][0] == (200, 0.0, 1000.0)


def test_decoder_drops_corrupt_packet_and_resyncs():
    data = bytearray(rotations(3))
    data[47 * 20 + 10] ^= 0xFF
    dec = PacketDecoder()
    scans = dec.feed(b"\x00\x11" + bytes(data))
    assert dec.bad >= 1 and dec.good == 44
    assert len(scans[0]) == 14 * 12


def test_zero_distance_points_are_not_returns():
    scans = PacketDecoder().feed(rotations(3, dist_mm=0) + rotations(1))
    assert all(s == [] or all(p[2] > 0 for p in s) for s in scans)


def test_silent_port_fails_to_open_and_is_closed():
    port = FakePort(b"")
    with pytest.raises(TimeoutError):
        LDRobotLidar("unused", serial_port=port, open_timeout_s=0.05)
    assert port.closed


def test_processor_reads_scans_and_reports_a_lost_stream(tmp_path):
    drv = LDRobotLidar("unused", serial_port=FakePort(rotations(4)), timeout_s=0.05)
    proc = LidarProcessor({"driver": "ldrobot", "ref_path": str(tmp_path / "r.npy")})
    proc._lidar_drv, proc._scan_iter = drv, drv.iter_scans()
    proc.step(now=1.0)
    assert proc.view()["bins_mm"][0] == 1000.0
    for t in (2.0, 3.0):
        proc.step(now=t)
    faults = [e for e in proc.events() if e["type"] == "fault"]
    assert faults and faults[-1]["data"]["what"] == "lidar_read_failed"
