"""Tests for A1 (#1): non-blocking TTS playback in p_audio so heartbeats continue."""

from __future__ import annotations

import os
import queue
import shutil
import stat
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Any, Callable, Dict, List

import numpy as np
import pytest

from board.actuation.authz import TokenAuthority, serialize_token
from board.audio.asr import ASREngine
from board.audio.tts import TTSEngine, prompt_cache_filename
from board.runtime import procs
from board.runtime.watchdog import Watchdog
from common.config import load_all_configs
from common.schemas import make_command


def _write_wav(path: Path, duration_s: float, sr: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    n_samples = int(round(duration_s * sr))
    pcm = np.zeros(n_samples, dtype=np.int16).tobytes()
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm)


def _write_standin_aplay(
    script_path: Path,
    started_flag: Path,
    finished_flag: Path,
    terminated_flag: Path,
    pid_file: Path,
) -> None:
    script = f"""#!{sys.executable}
import signal
import sys
import threading
import wave
from pathlib import Path

stop_ev = threading.Event()

def _on_sigterm(signum, frame):
    Path({str(terminated_flag)!r}).write_text("terminated", encoding="utf-8")
    stop_ev.set()

signal.signal(signal.SIGTERM, _on_sigterm)

wav_path = sys.argv[-1]
with wave.open(wav_path, "rb") as wf:
    dur_s = wf.getnframes() / float(max(1, wf.getframerate()))

Path({str(pid_file)!r}).write_text(str(__import__("os").getpid()), encoding="utf-8")
Path({str(started_flag)!r}).write_text(f"{{__import__('time').monotonic():.6f}}", encoding="utf-8")
interrupted = stop_ev.wait(timeout=dur_s)
if not interrupted:
    Path({str(finished_flag)!r}).write_text(f"{{__import__('time').monotonic():.6f}}", encoding="utf-8")
sys.exit(143 if interrupted else 0)
"""
    script_path.write_text(script, encoding="utf-8")
    script_path.chmod(script_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_standin_piper(
    script_path: Path,
    synth_delay_s: float,
    wav_duration_s: float,
    started_flag: Path,
    finished_flag: Path,
) -> None:
    script = f"""#!{sys.executable}
import signal
import sys
import threading
import wave
from pathlib import Path

stop_ev = threading.Event()
signal.signal(signal.SIGTERM, lambda *_: stop_ev.set())

args = sys.argv[1:]
out_wav = Path(args[args.index("--output_file") + 1])
_ = sys.stdin.read()

Path({str(started_flag)!r}).write_text(f"{{__import__('time').monotonic():.6f}}", encoding="utf-8")
if stop_ev.wait(timeout={synth_delay_s}):
    sys.exit(143)

sr = 16000
n_samples = int(round({wav_duration_s} * sr))
out_wav.parent.mkdir(parents=True, exist_ok=True)
with wave.open(str(out_wav), "wb") as wf:
    wf.setnchannels(1)
    wf.setsampwidth(2)
    wf.setframerate(sr)
    wf.writeframes(b"\\x00\\x00" * n_samples)

Path({str(finished_flag)!r}).write_text(f"{{__import__('time').monotonic():.6f}}", encoding="utf-8")
sys.exit(0)
"""
    script_path.write_text(script, encoding="utf-8")
    script_path.chmod(script_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _wait_until(predicate: Callable[[], bool], timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    ev = threading.Event()
    while time.monotonic() < deadline:
        if predicate():
            return
        ev.wait(0.02)
    assert predicate(), "Timed out waiting for condition"


def _make_signed_say_cmd(
    auth: TokenAuthority,
    text: str,
    prompt_id: str,
    cmd_id: int,
    params: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    tok = auth.issue_token(
        plan_id=f"pln_{cmd_id}",
        action="say",
        tier=1,
        current_time=time.time(),
        ttl_s=15.0,
    )
    data: Dict[str, Any] = {"text": text, "prompt_id": prompt_id}
    if params is not None:
        data["params"] = params
    return make_command("say", data, cmd_id=cmd_id, token=serialize_token(tok))


class _MinimalRecognizer:
    def AcceptWaveform(self, pcm: bytes) -> bool:
        return False

    def Result(self) -> str:
        return '{"text": ""}'

    def FinalResult(self) -> str:
        return '{"text": ""}'

    def Reset(self) -> None:
        pass


def _patch_audio_runtime(
    monkeypatch: pytest.MonkeyPatch,
    prompts_dir: Path,
    voice_path: Path | None = None,
    aplay_bin: Path | None = None,
    piper_bin: Path | None = None,
):
    created_asr: List[ASREngine] = []
    created_tts: List[TTSEngine] = []

    orig_asr_init = ASREngine.__init__
    orig_tts_init = TTSEngine.__init__
    orig_which = shutil.which

    def _patched_asr_init(self, c=None, on_wake=None, source_mode=None):
        orig_asr_init(self, c, on_wake=on_wake, source_mode=source_mode)
        created_asr.append(self)

    def _patched_asr_start(self):
        self._rec = _MinimalRecognizer()
        self._running = True

    def _patched_tts_init(self, c=None, on_playback=None, authz=None):
        orig_tts_init(self, c, on_playback=on_playback, authz=authz)
        self.prompts_dir = prompts_dir
        if voice_path is not None:
            self.voice_path = str(voice_path)
        created_tts.append(self)

    def _patched_which(name: str, *args, **kwargs):
        if name == "aplay" and aplay_bin is not None:
            return str(aplay_bin)
        if name == "piper" and piper_bin is not None:
            return str(piper_bin)
        return orig_which(name, *args, **kwargs)

    monkeypatch.setattr(ASREngine, "__init__", _patched_asr_init)
    monkeypatch.setattr(ASREngine, "start", _patched_asr_start)
    monkeypatch.setattr(TTSEngine, "__init__", _patched_tts_init)
    monkeypatch.setattr(shutil, "which", _patched_which)
    return created_asr, created_tts


def test_run_audio_heartbeats_continue_during_6s_playback_and_say_done_waits_for_finish(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    cfg = load_all_configs("demo", "config")
    assert cfg.policy.timings.HEARTBEAT_S == 1.0
    assert cfg.policy.timings.DEAD_AFTER_S == 3.0

    prompts_dir = tmp_path / "prompts"
    wav_name = prompt_cache_filename("spill_ask", {"zone": "near the door"})
    _write_wav(prompts_dir / wav_name, duration_s=6.0)

    started_flag = tmp_path / "aplay_started"
    finished_flag = tmp_path / "aplay_finished"
    terminated_flag = tmp_path / "aplay_terminated"
    pid_file = tmp_path / "aplay_pid"
    aplay_script = tmp_path / "standin_aplay.py"
    _write_standin_aplay(aplay_script, started_flag, finished_flag, terminated_flag, pid_file)

    created_asr, created_tts = _patch_audio_runtime(
        monkeypatch, prompts_dir=prompts_dir, aplay_bin=aplay_script
    )

    secret = b"a1-test-secret-key-32-bytes-0000"
    auth = TokenAuthority(secret_key=secret, default_ttl_s=15.0)
    events_q: queue.Queue = queue.Queue()
    audio_q: queue.Queue = queue.Queue()
    audio_cmd_q: queue.Queue = queue.Queue()
    stop_event = threading.Event()

    t = threading.Thread(
        target=procs.run_audio,
        args=(cfg, events_q, audio_q, audio_cmd_q, secret, stop_event),
        daemon=True,
    )
    t.start()

    try:
        _wait_until(lambda: len(created_tts) == 1 and len(created_asr) == 1)
        asr = created_asr[0]
        tts = created_tts[0]

        audio_cmd_q.put(make_command("ring", {"state": "idle"}, cmd_id=1))
        _wait_until(lambda: tts._safe_idle is False)

        wd = Watchdog(["p_audio"], dead_after_s=cfg.policy.timings.DEAD_AFTER_S, start_time=time.monotonic())

        audio_cmd_q.put(
            _make_signed_say_cmd(
                auth,
                "Water on the floor near the door. Please be careful. Shall I turn on the light?",
                prompt_id="spill_ask",
                cmd_id=2,
                params={"zone": "near the door"},
            )
        )

        _wait_until(lambda: started_flag.exists(), timeout=2.0)
        assert asr.is_muted() is True

        hb_times: List[float] = []
        say_done_events: List[tuple[float, Dict[str, Any]]] = []
        premature_say_done = False

        deadline = time.monotonic() + 8.5
        while time.monotonic() < deadline:
            try:
                ev = events_q.get(timeout=0.05)
                now = time.monotonic()
                if ev.get("type") == "heartbeat" and ev["data"].get("proc") == "p_audio":
                    wd.record_heartbeat("p_audio", timestamp=now, loop_hz=ev["data"]["loop_hz"])
                    hb_times.append(now)
                elif ev.get("type") == "say_done":
                    if not finished_flag.exists():
                        premature_say_done = True
                    say_done_events.append((now, ev))
            except queue.Empty:
                now = time.monotonic()

            # Watchdog must NEVER declare p_audio dead during the 6s playback
            assert wd.dead_procs(current_time=now) == []

            if say_done_events and finished_flag.exists():
                break

        assert not premature_say_done, "say_done was emitted before playback finished"
        assert finished_flag.exists(), "6s playback did not finish within timeout"
        assert len(say_done_events) == 1

        play_finished_mono = float(finished_flag.read_text(encoding="utf-8"))
        say_done_mono, say_done_ev = say_done_events[0]
        assert say_done_mono >= play_finished_mono
        assert say_done_ev["data"]["ok"] is True
        assert say_done_ev["data"]["prompt_id"] == "spill_ask"
        assert say_done_ev["data"]["duration_ms"] >= 5500.0

        # Heartbeats must have fired ~1/s throughout the 6s playback
        assert len(hb_times) >= 5
        assert not terminated_flag.exists()

        # on_playback(False, end_ts) must have been called when playback finished,
        # so ASR unmutes after MUTE_TAIL_MS (0.3s)
        _wait_until(lambda: not asr.is_muted(), timeout=1.5)
    finally:
        stop_event.set()
        t.join(timeout=2.0)


def test_run_audio_heartbeats_continue_during_uncached_piper_synthesis(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    cfg = load_all_configs("demo", "config")
    prompts_dir = tmp_path / "prompts"
    voice_file = tmp_path / "voice.onnx"
    voice_file.write_bytes(b"onnx")

    piper_started = tmp_path / "piper_started"
    piper_finished = tmp_path / "piper_finished"
    piper_script = tmp_path / "standin_piper.py"
    _write_standin_piper(
        piper_script,
        synth_delay_s=3.6,
        wav_duration_s=0.6,
        started_flag=piper_started,
        finished_flag=piper_finished,
    )

    aplay_started = tmp_path / "aplay_started"
    aplay_finished = tmp_path / "aplay_finished"
    aplay_terminated = tmp_path / "aplay_terminated"
    aplay_pid = tmp_path / "aplay_pid"
    aplay_script = tmp_path / "standin_aplay.py"
    _write_standin_aplay(aplay_script, aplay_started, aplay_finished, aplay_terminated, aplay_pid)

    created_asr, created_tts = _patch_audio_runtime(
        monkeypatch,
        prompts_dir=prompts_dir,
        voice_path=voice_file,
        aplay_bin=aplay_script,
        piper_bin=piper_script,
    )

    secret = b"a1-test-secret-key-32-bytes-0000"
    auth = TokenAuthority(secret_key=secret, default_ttl_s=15.0)
    events_q: queue.Queue = queue.Queue()
    audio_q: queue.Queue = queue.Queue()
    audio_cmd_q: queue.Queue = queue.Queue()
    stop_event = threading.Event()

    t = threading.Thread(
        target=procs.run_audio,
        args=(cfg, events_q, audio_q, audio_cmd_q, secret, stop_event),
        daemon=True,
    )
    t.start()

    try:
        _wait_until(lambda: len(created_tts) == 1 and len(created_asr) == 1)
        tts = created_tts[0]
        audio_cmd_q.put(make_command("ring", {"state": "idle"}, cmd_id=1))
        _wait_until(lambda: tts._safe_idle is False)

        wd = Watchdog(["p_audio"], dead_after_s=cfg.policy.timings.DEAD_AFTER_S, start_time=time.monotonic())
        audio_cmd_q.put(
            _make_signed_say_cmd(auth, "Uncached prompt synthesis test.", prompt_id="uncached_test", cmd_id=2)
        )

        _wait_until(lambda: piper_started.exists(), timeout=2.0)

        hb_count = 0
        say_done_events: List[Dict[str, Any]] = []
        premature = False
        deadline = time.monotonic() + 7.0
        while time.monotonic() < deadline:
            try:
                ev = events_q.get(timeout=0.05)
                now = time.monotonic()
                if ev.get("type") == "heartbeat" and ev["data"].get("proc") == "p_audio":
                    wd.record_heartbeat("p_audio", timestamp=now, loop_hz=ev["data"]["loop_hz"])
                    hb_count += 1
                elif ev.get("type") == "say_done":
                    if not (piper_finished.exists() and aplay_finished.exists()):
                        premature = True
                    say_done_events.append(ev)
            except queue.Empty:
                now = time.monotonic()

            assert wd.dead_procs(current_time=now) == []
            if say_done_events and aplay_finished.exists():
                break

        assert not premature
        assert piper_finished.exists() and aplay_finished.exists()
        assert len(say_done_events) == 1
        assert say_done_events[0]["data"]["ok"] is True
        assert hb_count >= 3
    finally:
        stop_event.set()
        t.join(timeout=2.0)


def test_run_audio_cancels_active_playback_on_safe_idle_and_stop(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    cfg = load_all_configs("demo", "config")
    prompts_dir = tmp_path / "prompts"
    _write_wav(prompts_dir / "ready.wav", duration_s=6.0)

    started_flag = tmp_path / "aplay_started"
    finished_flag = tmp_path / "aplay_finished"
    terminated_flag = tmp_path / "aplay_terminated"
    pid_file = tmp_path / "aplay_pid"
    aplay_script = tmp_path / "standin_aplay.py"
    _write_standin_aplay(aplay_script, started_flag, finished_flag, terminated_flag, pid_file)

    created_asr, created_tts = _patch_audio_runtime(
        monkeypatch, prompts_dir=prompts_dir, aplay_bin=aplay_script
    )

    secret = b"a1-test-secret-key-32-bytes-0000"
    auth = TokenAuthority(secret_key=secret, default_ttl_s=15.0)
    events_q: queue.Queue = queue.Queue()
    audio_q: queue.Queue = queue.Queue()
    audio_cmd_q: queue.Queue = queue.Queue()
    stop_event = threading.Event()

    t = threading.Thread(
        target=procs.run_audio,
        args=(cfg, events_q, audio_q, audio_cmd_q, secret, stop_event),
        daemon=True,
    )
    t.start()

    try:
        _wait_until(lambda: len(created_tts) == 1 and len(created_asr) == 1)
        asr = created_asr[0]
        tts = created_tts[0]

        # 1) Cancel via ring(safe_idle) mid-playback
        audio_cmd_q.put(make_command("ring", {"state": "idle"}, cmd_id=1))
        _wait_until(lambda: tts._safe_idle is False)
        audio_cmd_q.put(_make_signed_say_cmd(auth, "SAHAY is ready.", prompt_id="ready", cmd_id=2))
        _wait_until(lambda: started_flag.exists(), timeout=2.0)
        assert asr.is_muted() is True

        t_cancel = time.monotonic()
        audio_cmd_q.put(make_command("ring", {"state": "safe_idle"}, cmd_id=3))
        _wait_until(lambda: terminated_flag.exists() and not tts.is_playing(), timeout=1.5)
        assert (time.monotonic() - t_cancel) < 1.5
        assert not finished_flag.exists()

        # ASR must have received on_playback(False, end_ts) and unmute after MUTE_TAIL_MS
        assert asr._tts_active is False
        _wait_until(lambda: not asr.is_muted(), timeout=1.0)

        # Ensure no say_done(ok=True) was emitted for the cancelled prompt
        drained: List[Dict[str, Any]] = []
        while True:
            try:
                drained.append(events_q.get_nowait())
            except queue.Empty:
                break
        assert not any(
            e.get("type") == "say_done" and e.get("data", {}).get("ok") is True for e in drained
        )

        # 2) Cancel via stop_event.set() -> tts.stop() mid-playback
        started_flag.unlink()
        terminated_flag.unlink()
        pid_file.unlink()

        audio_cmd_q.put(make_command("ring", {"state": "idle"}, cmd_id=4))
        _wait_until(lambda: tts._safe_idle is False)
        audio_cmd_q.put(_make_signed_say_cmd(auth, "SAHAY is ready.", prompt_id="ready", cmd_id=5))
        _wait_until(lambda: started_flag.exists(), timeout=2.0)

        t_stop = time.monotonic()
        stop_event.set()
        t.join(timeout=2.0)
        assert not t.is_alive()
        assert (time.monotonic() - t_stop) < 2.0
        assert terminated_flag.exists()
        assert not finished_flag.exists()
        assert asr._tts_active is False
        # Confirm child PID is no longer alive
        child_pid = int(pid_file.read_text(encoding="utf-8"))
        with pytest.raises(ProcessLookupError):
            os.kill(child_pid, 0)
    finally:
        stop_event.set()
        t.join(timeout=2.0)


def test_tts_playback_hook_never_touches_vosk_from_the_worker_thread():
    """on_tts_playing runs on the TTS worker thread: it must not call into the recognizer
    (Vosk is not thread-safe), and is_muted() must hold through the end of playback."""
    from board.audio.asr import ASREngine

    class _Rec:
        def __init__(self):
            self.calls = []

        def Reset(self):
            self.calls.append("Reset")

        def AcceptWaveform(self, data):
            self.calls.append("AcceptWaveform")
            return False

    asr = ASREngine()
    rec = _Rec()
    asr._rec = rec
    asr.on_tts_playing(True, None)
    asr.on_tts_playing(False, 100.0)
    assert rec.calls == []
    assert asr.is_muted(100.0 + asr.mute_tail_s / 2)
    # The main loop resets the recognizer itself while muted, and feeds it once unmuted.
    asr.process(b"\x00\x00" * 512, ts=100.0 + asr.mute_tail_s / 2)
    assert rec.calls == ["Reset"]
    asr.process(b"\x00\x00" * 512, ts=100.0 + asr.mute_tail_s + 1.0)
    assert rec.calls == ["Reset", "AcceptWaveform"]
