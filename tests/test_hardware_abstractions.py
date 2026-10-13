"""tests/test_hardware_abstractions.py - Unit tests for hardware interfaces and fakes
"""

import numpy as np
from board.hardware.fakes import (
    FakeCameraSensor,
    FakeMicrophoneSensor,
    FakeAudioSpeaker,
    FakeStatusLED,
    FakeScanningLiDAR,
    FakeGPIOPin,
)


def test_fake_camera():
    cam = FakeCameraSensor(1280, 720)
    assert cam.open() is True
    ok, frame = cam.read_frame()
    assert ok is True
    assert frame.shape == (720, 1280, 3)
    assert cam.get_resolution() == (1280, 720)
    cam.close()
    ok_closed, _ = cam.read_frame()
    assert ok_closed is False


def test_fake_mic():
    mic = FakeMicrophoneSensor()
    assert mic.start_stream() is True
    chunk = mic.read_chunk()
    assert len(chunk) == 1024
    mic.stop_stream()
    assert mic.read_chunk() is None


def test_fake_speaker_and_led():
    spk = FakeAudioSpeaker()
    assert spk.play_wav("test.wav") is True
    assert len(spk.played_items) == 1
    spk.stop()

    led = FakeStatusLED()
    assert led.get_color() == "off"
    led.set_color("amber")
    assert led.get_color() == "amber"
    led.set_color("green")
    assert led.get_color() == "green"


def test_fake_lidar_and_gpio():
    lidar = FakeScanningLiDAR()
    assert lidar.start_scanning() is True
    scan = lidar.get_full_scan()
    assert len(scan) == 360
    assert scan[0][1] == 2000.0
    lidar.stop_scanning()

    gpio = FakeGPIOPin(18)
    gpio.setup("out")
    gpio.write(1)
    assert gpio.read() == 1
    gpio.write(0)
    assert gpio.read() == 0
