"""Tests for real W4 runtime engines (ASREngine, TTSEngine, GestureLive).

Replaces the removed Stage 2 stub tests (offline_kws, offline_tts, face_embedding).
"""

from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from board.audio.asr import ASREngine
from board.audio.tts import TTSEngine
from board.interaction.gesture_live import GestureLive


class _PCMRecognizer:
    def __init__(self, utterances):
        self._utterances = list(utterances)
        self._pending = None
        self.reset_count = 0

    def AcceptWaveform(self, pcm_bytes: bytes) -> bool:
        if len(pcm_bytes) > 0 and self._utterances:
            self._pending = self._utterances.pop(0)
            return True
        return False

    def Result(self) -> str:
        return json.dumps(self._pending or {"text": ""})

    def FinalResult(self) -> str:
        return json.dumps({"text": ""})

    def Reset(self) -> None:
        self.reset_count += 1


def test_asr_engine_pcm_chunk_pipeline():
    asr = ASREngine()
    asr._rec = _PCMRecognizer(
        [
            {"text": "sa hay", "result": [{"word": "sa", "conf": 0.90}, {"word": "hay", "conf": 0.90}]},
            {
                "text": "set ac to twenty four",
                "result": [
                    {"word": "set", "conf": 0.88},
                    {"word": "ac", "conf": 0.86},
                    {"word": "to", "conf": 0.90},
                    {"word": "twenty", "conf": 0.89},
                    {"word": "four", "conf": 0.91},
                ],
            },
        ]
    )

    chunk = np.ones(512, dtype=np.int16) * 200
    assert asr.process(chunk, ts=1.0) == []
    assert asr.mode == "command"

    evs = asr.process(chunk, ts=2.0)
    assert len(evs) == 1
    assert evs[0]["type"] == "voice_command"
    assert evs[0]["data"]["intent"] == "ac_set"
    assert evs[0]["data"]["slots"] == {"temp": 24}
    assert asr.mode == "wake"


def test_tts_engine_subprocess_invocation_and_duration(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    voice = tmp_path / "en_US-lessac-medium.onnx"
    voice.write_bytes(b"voice-model")
    tts = TTSEngine(
        {
            "audio": {"tts": {"engine": "piper", "voice": str(voice), "volume": 0.9}},
            "prompts_dir": str(tmp_path / "prompts"),
        }
    )

    def _fake_piper(cmd, timeout_s, stdin_bytes=None, label="subprocess"):
        out_idx = cmd.index("--output_file") + 1
        out_wav = Path(cmd[out_idx])
        with wave.open(str(out_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(22050)
            wf.writeframes(np.zeros(2205, dtype=np.int16).tobytes())
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    played = []
    monkeypatch.setattr(tts, "_run_cancellable_popen", _fake_piper)
    monkeypatch.setattr(tts, "_play_wav", lambda p: played.append(Path(p).exists()))

    ev = tts.say("Turning on the light.", prompt_id="lamp_on_done")
    assert played == [True]
    assert ev["type"] == "say_done"
    assert ev["data"]["ok"] is True
    assert ev["data"]["duration_ms"] >= 0.0


def test_gesture_live_frame_processing_with_mediapipe_interface():
    class _FakeMPImage:
        def __init__(self, image_format=None, data=None):
            self.shape = data.shape

    class _FakeMP:
        class ImageFormat:
            SRGB = 1

        Image = _FakeMPImage

    class _FakeRecognizer:
        def recognize_for_video(self, mp_img, ts_ms: int):
            assert mp_img.shape == (480, 640, 3)  # resized to gesture input_width
            gesture = SimpleNamespace(category_name="Thumb_Up", score=0.87)
            lms = [SimpleNamespace(x=0.2, y=0.2), SimpleNamespace(x=0.5, y=0.6)]
            return SimpleNamespace(gestures=[[gesture]], hand_landmarks=[lms])

    gest = GestureLive()
    gest._mp = _FakeMP
    gest._recognizer = _FakeRecognizer()
    gest.set_enabled(True, prompt_start_ts=10.0)

    frame_bgr = np.zeros((960, 1280, 3), dtype=np.uint8)
    for i in range(4):
        assert gest.process(frame_bgr, ts=10.0 + i * 0.1) == []
    evs = gest.process(frame_bgr, ts=10.5)
    assert len(evs) == 1
    assert evs[0]["type"] == "confirm_input"
    assert evs[0]["data"] == {"channel": "gesture", "value": "yes", "conf": 0.87}
