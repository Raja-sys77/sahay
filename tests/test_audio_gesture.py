"""Tests for W4 Audio (Vosk ASR, Piper TTS) and MediaPipe Gesture Live."""

from __future__ import annotations

import subprocess
import sys
import wave
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pytest
import yaml

from board.audio.asr import (
    ASREngine,
    build_grammar_phrases,
    normalize_number_words,
    parse_command_intent,
)
from board.audio.tts import TTSEngine, load_prompts_mapping, prompt_cache_filename, render_prompt
from board.interaction.gesture_live import GestureLive, compute_hand_bbox_px


REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_yaml(rel: str) -> Dict[str, Any]:
    with open(REPO_ROOT / rel, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _write_silence_wav(path: Path, duration_s: float = 0.05, sr: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    n_samples = int(duration_s * sr)
    pcm = np.zeros(n_samples, dtype=np.int16).tobytes()
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm)


class _FakeRecognizer:
    def __init__(self, results_queue: List[Dict[str, Any]]):
        self._queue = list(results_queue)
        self.reset_calls = 0
        self.accepted_chunks = 0
        self._current: Dict[str, Any] = {"text": ""}

    def SetWords(self, flag: bool) -> None:
        self._words = flag

    def AcceptWaveform(self, data: bytes) -> bool:
        self.accepted_chunks += 1
        if self._queue:
            self._current = self._queue.pop(0)
            return True
        return False

    def Result(self) -> str:
        import json

        return json.dumps(self._current)

    def FinalResult(self) -> str:
        return '{"text": ""}'

    def Reset(self) -> None:
        self.reset_calls += 1


def test_commands_yaml_grammar_and_number_words():
    cmd_cfg = _load_yaml("config/commands.yaml")
    phrases = build_grammar_phrases(cmd_cfg)

    assert "sa hay" in phrases
    assert "saha" in phrases
    assert "sa hai" in phrases
    assert "lights on" in phrases
    assert "set ac to eighteen" in phrases
    assert "set ac to twenty four" in phrases
    assert "set a c to twenty eight" in phrases
    assert "haan" in phrases
    assert "nah" in phrases
    assert phrases[-1] == "[unk]"

    assert normalize_number_words("set ac to twenty four") == "set ac to 24"
    assert normalize_number_words("eighteen") == "18"

    assert parse_command_intent("lights on", cmd_cfg) == ("lamp", {"on": True})
    assert parse_command_intent("light off", cmd_cfg) == ("lamp", {"on": False})
    assert parse_command_intent("a c on", cmd_cfg) == ("ac_power", {"on": True})
    assert parse_command_intent("ac off", cmd_cfg) == ("ac_power", {"on": False})
    assert parse_command_intent("set ac to twenty four", cmd_cfg) == ("ac_set", {"temp": 24})
    assert parse_command_intent("set a c to 18", cmd_cfg) == ("ac_set", {"temp": 18})
    assert parse_command_intent("set ac to twenty eight", cmd_cfg) == ("ac_set", {"temp": 28})
    assert parse_command_intent("what is the temperature", cmd_cfg) == ("ask_temp", {})
    assert parse_command_intent("stop", cmd_cfg) == ("stop", {})

    # Out of range 18..28 must not match
    assert parse_command_intent("set ac to seventeen", cmd_cfg) is None
    assert parse_command_intent("set ac to 29", cmd_cfg) is None
    assert parse_command_intent("[unk]", cmd_cfg) is None


def test_asr_wake_command_confirm_state_machine():
    asr = ASREngine()
    assert asr.mode == "wake"

    # Low-confidence wake ignored
    evs = asr.process_recognition(
        {"text": "sa hay", "result": [{"word": "sa", "conf": 0.65}, {"word": "hay", "conf": 0.65}]},
        ts=10.0,
    )
    assert evs == []
    assert asr.mode == "wake"
    assert asr.ignored_count == 1

    # Valid wake word -> switches to command mode and requests listening ring
    evs = asr.process_recognition(
        {"text": "sa hay", "result": [{"word": "sa", "conf": 0.85}, {"word": "hay", "conf": 0.85}]},
        ts=11.0,
    )
    assert evs == []
    assert asr.mode == "command"
    assert asr.pop_ring_signals() == ["listening"]

    # Command inside CMD_WINDOW_S (5 s) -> emits voice_command & returns to wake
    evs = asr.process_recognition(
        {
            "text": "set ac to twenty four",
            "result": [
                {"word": "set", "conf": 0.9},
                {"word": "ac", "conf": 0.9},
                {"word": "to", "conf": 0.9},
                {"word": "twenty", "conf": 0.9},
                {"word": "four", "conf": 0.9},
            ],
        },
        ts=13.5,
    )
    assert len(evs) == 1
    assert evs[0]["type"] == "voice_command"
    assert evs[0]["data"]["intent"] == "ac_set"
    assert evs[0]["data"]["slots"] == {"temp": 24}
    assert asr.mode == "wake"

    # Command window timeout (> 5 s) reverts to wake
    asr.process_recognition({"text": "saha", "result": [{"word": "saha", "conf": 0.8}]}, ts=20.0)
    assert asr.mode == "command"
    evs = asr.process_recognition({"text": "lights on", "result": [{"word": "lights", "conf": 0.9}, {"word": "on", "conf": 0.9}]}, ts=26.0)
    assert evs == []
    assert asr.mode == "wake"

    # Inline wake + command in single utterance
    evs = asr.process_recognition(
        {
            "text": "sa hay lights off",
            "result": [
                {"word": "sa", "conf": 0.88},
                {"word": "hay", "conf": 0.88},
                {"word": "lights", "conf": 0.91},
                {"word": "off", "conf": 0.92},
            ],
        },
        ts=30.0,
    )
    assert len(evs) == 1
    assert evs[0]["data"] == {
        "intent": "lamp",
        "slots": {"on": False},
        "text": "sa hay lights off",
        "conf": 0.91,
    }
    assert asr.mode == "wake"

    # Confirm mode (set by brain via asr_mode)
    asr.set_mode("confirm")
    assert asr.process_recognition({"text": "[unk]", "result": []}, ts=31.0) == []
    assert asr.process_recognition({"text": "yes", "result": [{"word": "yes", "conf": 0.55}]}, ts=32.0) == []

    evs_yes = asr.process_recognition({"text": "haan", "result": [{"word": "haan", "conf": 0.78}]}, ts=33.0)
    assert len(evs_yes) == 1
    assert evs_yes[0]["type"] == "confirm_input"
    assert evs_yes[0]["data"] == {"channel": "voice", "value": "yes", "conf": 0.78}

    evs_no = asr.process_recognition({"text": "nah", "result": [{"word": "nah", "conf": 0.82}]}, ts=34.0)
    assert len(evs_no) == 1
    assert evs_no[0]["data"] == {"channel": "voice", "value": "no", "conf": 0.82}


def test_asr_self_hearing_mute_window_discards_audio():
    asr = ASREngine()
    fake_rec = _FakeRecognizer(
        [
            {"text": "yes", "result": [{"word": "yes", "conf": 0.95}]},
            {"text": "yes", "result": [{"word": "yes", "conf": 0.95}]},
        ]
    )
    asr._rec = fake_rec
    asr.set_mode("confirm")
    resets_before = fake_rec.reset_calls

    # Start TTS playback (hook runs on the TTS thread: no recognizer call there), then the
    # main loop's next chunk is discarded and the recognizer is reset on the main thread.
    asr.on_tts_playing(True)
    assert fake_rec.reset_calls == resets_before
    chunk = np.ones(512, dtype=np.int16) * 500
    assert asr.process(chunk, ts=100.0) == []
    assert fake_rec.reset_calls == resets_before + 1
    assert fake_rec.accepted_chunks == 0

    # Stop TTS at ts=101.0 -> muted for MUTE_TAIL_MS=300 ms (until 101.300)
    asr.on_tts_playing(False, end_ts=101.0)
    assert asr.process(chunk, ts=101.15) == []
    assert asr.process(chunk, ts=101.29) == []
    assert fake_rec.accepted_chunks == 0

    # After mute tail expires -> accepts audio again
    evs = asr.process(chunk, ts=101.35)
    assert fake_rec.accepted_chunks == 1
    assert len(evs) == 1
    assert evs[0]["data"]["value"] == "yes"


def test_prompts_yaml_completeness_and_tts_wav_lookup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    templates = load_prompts_mapping(_load_yaml("config/prompts.yaml"))
    expected_ids = {
        "ready",
        "greet_morning",
        "greet_afternoon",
        "greet_evening",
        "unknown_person",
        "spill_ask",
        "floor_ask",
        "spill_announce",
        "object_announce",
        "obstacle_announce",
        "climate_ask",
        "reprompt_prefix",
        "ok",
        "lamp_on_done",
        "lamp_off_done",
        "ac_set_done",
        "ac_on_done",
        "ac_off_done",
        "temp_now",
        "no_reading",
        "failed",
        "safe_idle",
    }
    assert expected_ids.issubset(templates.keys())
    assert (
        render_prompt("spill_ask", templates, zone="near the door")
        == "Water on the floor near the door. Please be careful. Shall I turn on the light?"
    )
    assert (
        render_prompt("floor_ask", templates, zone="near the door")
        == "Something is on the floor near the door. Please be careful. Shall I turn on the light?"
    )
    assert render_prompt("climate_ask", templates, t=31, target=25) == "It's 31 degrees. Shall I set the AC to 25?"
    assert render_prompt("ac_set_done", templates, n=24) == "Setting the AC to 24."

    prompts_dir = tmp_path / "prompts"
    cached_name = prompt_cache_filename("spill_ask", {"zone": "near the door"})
    _write_silence_wav(prompts_dir / cached_name)

    asr = ASREngine()
    asr.set_mode("confirm")
    tts = TTSEngine({"prompts_dir": str(prompts_dir)}, on_playback=asr.on_tts_playing)

    synth_calls = []
    played_files = []
    monkeypatch.setattr(tts, "_synthesize_to_wav", lambda text, out: synth_calls.append((text, out)))
    monkeypatch.setattr(tts, "_play_wav", lambda p: played_files.append(Path(p).name))

    ev = tts.say(
        "Water on the floor near the door. Please be careful. Shall I turn on the light?",
        prompt_id="spill_ask",
        params={"zone": "near the door"},
    )
    assert synth_calls == []  # pre-rendered WAV used, zero live synthesis
    assert played_files == [cached_name]
    assert ev["type"] == "say_done"
    assert ev["data"]["prompt_id"] == "spill_ask"
    assert ev["data"]["ok"] is True
    assert ev["data"]["duration_ms"] >= 0.0
    assert asr.is_muted(ts=ev["ts"] + 0.05)  # within 300 ms mute tail after TTS finishes


def test_tts_subprocess_error_handling_and_prerender(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    voice_file = tmp_path / "voice.onnx"
    voice_file.write_bytes(b"onnx")
    prompts_dir = tmp_path / "prompts"
    tts = TTSEngine(
        {
            "audio": {"tts": {"engine": "piper", "voice": str(voice_file), "volume": 0.9}},
            "prompts_dir": str(prompts_dir),
        }
    )

    # Subprocess non-zero exit produces fault + say_done(ok=False)
    def _fail_run(cmd, timeout_s, stdin_bytes=None, label="subprocess"):
        return subprocess.CompletedProcess(cmd, 1, b"", b"piper failure")

    monkeypatch.setattr(tts, "_run_cancellable_popen", _fail_run)
    ev = tts.say("Hello", prompt_id="missing_id")
    events = tts.events()
    assert ev["data"]["ok"] is False
    assert any(e["type"] == "fault" and e["data"]["what"] == "tts_failed" for e in events)

    # Prerender writes static + zone + temp combinations cleanly
    created: List[str] = []

    def _ok_synth(text: str, out: Path) -> None:
        _write_silence_wav(out)
        created.append(out.name)

    monkeypatch.setattr(tts, "_synthesize_to_wav", _ok_synth)
    zones_cfg = {"zones": [{"name": "near_door", "spoken_as": "near the door", "exclusion": False}]}
    policy_cfg = {"thresholds": {"AC_TARGET": 25}}
    rendered = tts.prerender_all(output_dir=prompts_dir, zones_cfg=zones_cfg, policy_cfg=policy_cfg)
    assert "ready.wav" in rendered
    assert "ok.wav" in rendered
    assert "ac_set_done__n_24.wav" in rendered
    assert any(name.startswith("spill_ask__") for name in rendered)
    assert any(name.startswith("floor_ask__") for name in rendered)
    assert (prompts_dir / "ready.wav").exists()


def test_gesture_live_stability_size_and_stale_frame_gates():
    gest = GestureLive()
    assert gest.enabled is False

    # Disabled -> ignored
    assert gest.process_recognition("Thumb_Up", 0.95, (10, 10, 60, 60), ts=10.0) is None

    gest.set_enabled(True, prompt_start_ts=20.0)

    # Stale frame (< prompt_start_ts=20.0) dropped
    assert gest.process_recognition("Thumb_Up", 0.95, (10, 10, 60, 60), ts=19.9) is None

    # Small hand (< HAND_MIN_PX=40) rejected
    assert gest.process_recognition("Thumb_Up", 0.95, (10, 10, 30, 35), ts=20.1) is None

    # Low score (< GESTURE_MIN_SCORE=0.6) rejected
    assert gest.process_recognition("Thumb_Up", 0.55, (10, 10, 60, 60), ts=20.2) is None

    # 4 frames of Thumb_Up not enough (GESTURE_STABLE_N=5)
    for i in range(4):
        assert gest.process_recognition("Thumb_Up", 0.85, (10, 10, 60, 60), ts=21.0 + i * 0.1) is None

    # Interruption resets streak
    assert gest.process_recognition("None", 0.9, (10, 10, 60, 60), ts=21.5) is None

    # 5 consecutive valid Thumb_Up -> emits yes
    for i in range(4):
        assert gest.process_recognition("Thumb_Up", 0.80, (10, 10, 60, 60), ts=22.0 + i * 0.1) is None
    ev = gest.process_recognition("Thumb_Up", 0.90, (10, 10, 60, 60), ts=22.4)
    assert ev is not None
    assert ev["type"] == "confirm_input"
    assert ev["data"]["channel"] == "gesture"
    assert ev["data"]["value"] == "yes"
    assert ev["data"]["conf"] == pytest.approx(0.82, abs=1e-4)

    # 5 consecutive valid Open_Palm -> emits no
    for i in range(4):
        assert gest.process_recognition("Open_Palm", 0.75, (10, 10, 50, 50), ts=23.0 + i * 0.1) is None
    ev_no = gest.process_recognition("Open_Palm", 0.75, (10, 10, 50, 50), ts=23.4)
    assert ev_no is not None
    assert ev_no["data"] == {"channel": "gesture", "value": "no", "conf": 0.75}
    assert len(gest.events()) == 2


def test_gesture_landmark_bbox_computation():
    class _LM:
        def __init__(self, x: float, y: float):
            self.x = x
            self.y = y

    lms = [_LM(0.25, 0.25), _LM(0.50, 0.75)]
    bbox = compute_hand_bbox_px(lms, frame_w=320, frame_h=240)
    assert bbox == pytest.approx((80.0, 60.0, 80.0, 120.0))
