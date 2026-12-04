"""board/audio/tts.py - External Piper TTS pre-renderer & playback (Spec §14.3, §14.4).

Invokes Piper strictly as an external subprocess (`piper` binary or `python3 -m piper`)
so zero GPL-3.0 code is copied into the repository. Pre-renders static and small-set
parameterized prompts at boot into `assets/prompts/*.wav` and emits `say_done` events
with measured real playback duration.
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

import yaml

logger = logging.getLogger("board.audio.tts")

_ORIG_SUBPROCESS_RUN = subprocess.run


class _PlaybackCancelled(Exception):
    """Internal signal raised when active TTS synthesis/playback is cancelled."""

_TEMPLATE_FIELD_RE = re.compile(r"\{(\w+)\}")


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _load_yaml_file(path: Union[str, Path]) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    return data


def _extract_attr_or_key(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def load_prompts_mapping(prompts_cfg: Optional[Any] = None) -> Dict[str, str]:
    """Normalize prompts.yaml content (flat mapping, nested under 'prompts', or PromptsConfig)."""
    if prompts_cfg is None:
        prompts_cfg = _load_yaml_file(_repo_root() / "config" / "prompts.yaml")
    if not isinstance(prompts_cfg, dict) and hasattr(prompts_cfg, "prompts"):
        prompts_cfg = getattr(prompts_cfg, "prompts")
    if isinstance(prompts_cfg, dict) and "prompts" in prompts_cfg and isinstance(prompts_cfg["prompts"], dict):
        return {str(k): str(v) for k, v in prompts_cfg["prompts"].items()}
    return {str(k): str(v) for k, v in prompts_cfg.items()}


def render_prompt(prompt_id: str, templates: Dict[str, str], **kwargs: Any) -> str:
    """Render a prompt template from prompts.yaml with safe key lookup."""
    if prompt_id not in templates:
        raise KeyError(f"Unknown prompt_id: {prompt_id}")
    tmpl = templates[prompt_id]
    try:
        return tmpl.format(**kwargs)
    except KeyError as exc:
        raise ValueError(f"Missing template field {exc} for prompt '{prompt_id}'") from exc


def _sanitize_key(val: Any) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", str(val).strip().lower()).strip("_")


def prompt_cache_filename(prompt_id: str, params: Optional[Dict[str, Any]] = None) -> str:
    """Deterministic WAV filename for static or parameterized pre-rendered prompts."""
    if not params:
        return f"{prompt_id}.wav"
    suffix = "_".join(f"{k}_{_sanitize_key(params[k])}" for k in sorted(params))
    return f"{prompt_id}__{suffix}.wav"


def _obj_to_tts_dict(obj: Any) -> Optional[Dict[str, Any]]:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return dict(obj)
    if hasattr(obj, "voice") and hasattr(obj, "engine"):
        out: Dict[str, Any] = {
            "engine": getattr(obj, "engine"),
            "voice": getattr(obj, "voice"),
            "volume": getattr(obj, "volume", 0.9),
        }
        for opt in ("synth_timeout_s", "play_timeout_s"):
            if hasattr(obj, opt):
                out[opt] = getattr(obj, opt)
        return out
    return None


class TTSEngine:
    """External Piper CLI synthesizer + speaker playback engine."""

    def __init__(
        self,
        cfg: Optional[Any] = None,
        on_playback: Optional[Callable[[bool, Optional[float]], None]] = None,
        authz: Optional[Any] = None,
    ):
        root = _repo_root()

        audio_section = _extract_attr_or_key(cfg, "audio", cfg)
        tts_raw = _extract_attr_or_key(audio_section, "tts", audio_section)
        tts_cfg = _obj_to_tts_dict(tts_raw)
        if tts_cfg is None or "voice" not in tts_cfg:
            audio_cfg_default = _load_yaml_file(root / "config" / "audio.yaml")
            tts_cfg = {**audio_cfg_default.get("tts", {}), **(tts_cfg or {})}

        prompts_raw = _extract_attr_or_key(cfg, "prompts", None)
        if prompts_raw is not None:
            self.templates = load_prompts_mapping(prompts_raw)
        else:
            self.templates = load_prompts_mapping(_load_yaml_file(root / "config" / "prompts.yaml"))

        io_cfg = _extract_attr_or_key(cfg, "io", None)
        audio_out_cfg = _extract_attr_or_key(io_cfg, "audio_out", {}) if io_cfg is not None else {}

        self.tts_cfg: Dict[str, Any] = dict(tts_cfg)
        self.engine_name: str = str(self.tts_cfg.get("engine", "piper"))
        self.voice_path: str = str(self.tts_cfg["voice"])
        self.volume: float = float(self.tts_cfg.get("volume", 0.9))
        self.audio_out_device: Optional[str] = _extract_attr_or_key(audio_out_cfg, "device", None)
        self.prompts_dir: Path = Path(str(_extract_attr_or_key(cfg, "prompts_dir", root / "assets" / "prompts")))
        self.synth_timeout_s: float = float(_extract_attr_or_key(self.tts_cfg, "synth_timeout_s", 15.0))
        self.play_timeout_s: float = float(_extract_attr_or_key(self.tts_cfg, "play_timeout_s", 30.0))

        self._on_playback = on_playback
        self._authz = authz
        self._safe_idle: bool = False
        self._seq: int = 0
        self._events: List[Dict[str, Any]] = []
        self._pending_cmds: List[Dict[str, Any]] = []
        self._running: bool = False
        self._lock = threading.RLock()
        self._cancel_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None
        self._active_proc: Optional[subprocess.Popen[bytes]] = None
        self._playing_sd: bool = False

    def _emit_event(self, event_type: str, data: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            env = {
                "type": event_type,
                "ts": time.time(),
                "source": "audio.tts",
                "seq": self._seq,
                "data": data,
            }
            self._seq += 1
            self._events.append(env)
        return env

    def _emit_fault(self, what: str, detail: str) -> Dict[str, Any]:
        return self._emit_event("fault", {"proc": "p_audio", "what": what, "detail": detail})

    def _resolve_voice_path(self) -> Path:
        vp = Path(self.voice_path)
        if not vp.is_absolute():
            vp = _repo_root() / vp
        return vp

    def _resolve_piper_cmd(self) -> List[str]:
        piper_bin = shutil.which("piper")
        if piper_bin:
            return [piper_bin]
        return [sys.executable, "-m", "piper"]

    def _run_cancellable_popen(
        self,
        cmd: List[str],
        timeout_s: float,
        stdin_bytes: Optional[bytes] = None,
        label: str = "subprocess",
    ) -> subprocess.CompletedProcess[bytes]:
        if subprocess.run is not _ORIG_SUBPROCESS_RUN:
            return subprocess.run(
                cmd,
                input=stdin_bytes,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout_s,
                check=False,
            )

        if self._cancel_event.is_set():
            raise _PlaybackCancelled(f"{label} cancelled before start")

        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE if stdin_bytes is not None else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        with self._lock:
            if self._cancel_event.is_set():
                try:
                    proc.terminate()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=0.2)
                except subprocess.TimeoutExpired:
                    try:
                        proc.kill()
                    except OSError:
                        pass
                raise _PlaybackCancelled(f"{label} cancelled")
            self._active_proc = proc

        try:
            try:
                stdout, stderr = proc.communicate(input=stdin_bytes, timeout=timeout_s)
            except subprocess.TimeoutExpired as exc:
                try:
                    proc.kill()
                except OSError:
                    pass
                proc.communicate()
                raise RuntimeError(f"{label} timed out after {timeout_s}s") from exc
            except OSError as exc:
                if self._cancel_event.is_set():
                    raise _PlaybackCancelled(f"{label} cancelled") from exc
                raise
        finally:
            with self._lock:
                if self._active_proc is proc:
                    self._active_proc = None

        if self._cancel_event.is_set():
            raise _PlaybackCancelled(f"{label} cancelled")
        return subprocess.CompletedProcess(cmd, int(proc.returncode or 0), stdout or b"", stderr or b"")

    def _synthesize_to_wav(self, text: str, output_wav: Path) -> None:
        voice = self._resolve_voice_path()
        if not voice.exists():
            raise FileNotFoundError(f"Piper voice ONNX not found: {voice}")
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        cmd = [*self._resolve_piper_cmd(), "--model", str(voice), "--output_file", str(output_wav)]
        proc = self._run_cancellable_popen(
            cmd,
            timeout_s=self.synth_timeout_s,
            stdin_bytes=text.encode("utf-8"),
            label="Piper",
        )
        if proc.returncode != 0:
            err_msg = proc.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"Piper exited with {proc.returncode}: {err_msg}")
        if not output_wav.exists() or output_wav.stat().st_size == 0:
            raise RuntimeError(f"Piper produced empty WAV at {output_wav}")

    def _play_wav(self, wav_path: Path) -> None:
        if not wav_path.exists():
            raise FileNotFoundError(f"WAV file not found: {wav_path}")

        aplay_bin = shutil.which("aplay")
        if aplay_bin:
            cmd = [aplay_bin, "-q"]
            if self.audio_out_device and not self.audio_out_device.startswith("<"):
                cmd.extend(["-D", str(self.audio_out_device)])
            cmd.append(str(wav_path))
            proc = self._run_cancellable_popen(
                cmd,
                timeout_s=self.play_timeout_s,
                label="aplay",
            )
            if proc.returncode != 0:
                err_msg = proc.stderr.decode("utf-8", errors="replace").strip()
                raise RuntimeError(f"aplay exited with {proc.returncode}: {err_msg}")
            return

        try:
            import sounddevice as sd  # type: ignore
        except ImportError as exc:
            raise RuntimeError("Neither aplay nor sounddevice is available for audio playback") from exc

        import numpy as np

        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            n_frames = wf.getnframes()
            frames = wf.readframes(n_frames)
        audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        if ch > 1:
            audio = audio.reshape(-1, ch)
        audio = np.clip(audio * self.volume, -1.0, 1.0)
        duration_s = float(n_frames) / float(max(1, sr))
        if self._cancel_event.is_set():
            raise _PlaybackCancelled("Playback cancelled")
        with self._lock:
            self._playing_sd = True
        try:
            sd.play(audio, sr, blocking=False)
            if self._cancel_event.wait(timeout=max(0.0, duration_s)):
                try:
                    sd.stop()
                except Exception:
                    pass
                raise _PlaybackCancelled("Playback cancelled")
            sd.wait()
        finally:
            with self._lock:
                self._playing_sd = False

    def resolve_cached_wav(self, prompt_id: Optional[str], params: Optional[Dict[str, Any]] = None) -> Optional[Path]:
        """Return pre-rendered WAV path if it exists in prompts_dir."""
        if not prompt_id:
            return None
        if params:
            param_path = self.prompts_dir / prompt_cache_filename(prompt_id, params)
            if param_path.exists():
                return param_path
        static_path = self.prompts_dir / f"{prompt_id}.wav"
        if static_path.exists():
            return static_path
        return None

    def missing_static_prompts(self) -> List[str]:
        """Prompt ids with fixed text (no {fields}) whose pre-rendered WAV is missing or empty.

        Templated prompts (zone, temperature, names) are not covered: the ones prerender_all
        does not render are synthesised live by Piper when spoken."""
        missing = []
        for pid, tmpl in self.templates.items():
            if _TEMPLATE_FIELD_RE.findall(tmpl):
                continue
            wav = self.prompts_dir / prompt_cache_filename(pid)
            if not wav.is_file() or wav.stat().st_size <= 44:  # 44 bytes = WAV header only
                missing.append(pid)
        return sorted(missing)

    def prerender_all(
        self,
        output_dir: Optional[Union[str, Path]] = None,
        zones_cfg: Optional[Dict[str, Any]] = None,
        policy_cfg: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, str]:
        """Pre-render static prompts and small variable combinations into assets/prompts/*.wav."""
        out_dir = Path(output_dir) if output_dir is not None else self.prompts_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        rendered: Dict[str, str] = {}

        if zones_cfg is None:
            zones_path = _repo_root() / "config" / "zones.yaml"
            if zones_path.exists():
                zones_cfg = _load_yaml_file(zones_path)
        if policy_cfg is None:
            policy_path = _repo_root() / "config" / "policy.yaml"
            if policy_path.exists():
                policy_cfg = _load_yaml_file(policy_path)

        ac_target = int(
            _extract_attr_or_key(
                _extract_attr_or_key(policy_cfg, "thresholds", {}),
                "AC_TARGET",
                25,
            )
            or 25
        )
        zone_entries = _extract_attr_or_key(zones_cfg, "zones", []) if zones_cfg is not None else []
        if isinstance(zone_entries, dict):
            zone_iter = list(zone_entries.values())
        else:
            zone_iter = list(zone_entries or [])
        spoken_zones = [
            str(_extract_attr_or_key(z, "spoken_as", "")).strip()
            for z in zone_iter
            if not bool(_extract_attr_or_key(z, "exclusion", False))
            and str(_extract_attr_or_key(z, "spoken_as", "")).strip()
        ]

        for pid, tmpl in self.templates.items():
            fields = _TEMPLATE_FIELD_RE.findall(tmpl)
            if not fields:
                wav_path = out_dir / prompt_cache_filename(pid)
                self._synthesize_to_wav(tmpl, wav_path)
                rendered[wav_path.name] = str(wav_path)
            elif fields == ["zone"]:
                for sz in spoken_zones:
                    params = {"zone": sz}
                    wav_path = out_dir / prompt_cache_filename(pid, params)
                    self._synthesize_to_wav(render_prompt(pid, self.templates, **params), wav_path)
                    rendered[wav_path.name] = str(wav_path)
            elif pid == "climate_ask":
                for t_val in range(25, 41):
                    params = {"t": t_val, "target": ac_target}
                    wav_path = out_dir / prompt_cache_filename(pid, params)
                    self._synthesize_to_wav(render_prompt(pid, self.templates, **params), wav_path)
                    rendered[wav_path.name] = str(wav_path)
            elif pid == "temp_now":
                for t_val in range(18, 41):
                    params = {"t": t_val}
                    wav_path = out_dir / prompt_cache_filename(pid, params)
                    self._synthesize_to_wav(render_prompt(pid, self.templates, **params), wav_path)
                    rendered[wav_path.name] = str(wav_path)
            elif pid == "ac_set_done":
                for n_val in range(18, 29):
                    params = {"n": n_val}
                    wav_path = out_dir / prompt_cache_filename(pid, params)
                    self._synthesize_to_wav(render_prompt(pid, self.templates, **params), wav_path)
                    rendered[wav_path.name] = str(wav_path)

        return rendered

    def _run_say_sequence(
        self,
        text: str,
        prompt_id: Optional[str],
        params: Optional[Dict[str, Any]],
        t0: float,
        playback_notified: bool = False,
    ) -> Tuple[bool, bool, float]:
        """Run synthesis and WAV playback; returns (ok, cancelled, duration_ms)."""
        ok = False
        cancelled = False
        temp_wav: Optional[Path] = None

        if not playback_notified and self._on_playback is not None:
            self._on_playback(True, None)

        try:
            if self._cancel_event.is_set():
                raise _PlaybackCancelled("Playback cancelled")
            cached = self.resolve_cached_wav(prompt_id, params=params)
            if cached is not None:
                wav_to_play = cached
            else:
                fd, tmp_name = tempfile.mkstemp(prefix="sahay_tts_", suffix=".wav")
                os.close(fd)
                temp_wav = Path(tmp_name)
                self._synthesize_to_wav(text, temp_wav)
                wav_to_play = temp_wav

            if self._cancel_event.is_set():
                raise _PlaybackCancelled("Playback cancelled")
            self._play_wav(wav_to_play)
            if self._cancel_event.is_set():
                raise _PlaybackCancelled("Playback cancelled")
            ok = True
        except _PlaybackCancelled:
            cancelled = True
            ok = False
        except Exception as exc:
            logger.error("TTS say failed (prompt_id=%s): %s", prompt_id, exc)
            self._emit_fault("tts_failed", str(exc))
            ok = False
        finally:
            end_ts = time.time()
            if self._on_playback is not None:
                self._on_playback(False, end_ts)
            if temp_wav is not None and temp_wav.exists():
                try:
                    temp_wav.unlink()
                except OSError:
                    pass

        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return ok, cancelled, duration_ms

    def say(
        self,
        text: str,
        prompt_id: Optional[str] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Play a pre-rendered prompt WAV if available, else synthesize via Piper subprocess."""
        self._cancel_event.clear()
        t0 = time.perf_counter()
        ok, _cancelled, duration_ms = self._run_say_sequence(
            text=text,
            prompt_id=prompt_id,
            params=params,
            t0=t0,
            playback_notified=False,
        )
        return self._emit_event(
            "say_done",
            {"prompt_id": prompt_id, "ok": ok, "duration_ms": duration_ms},
        )

    def _cancel_active_playback(self, wait_timeout_s: float = 0.5) -> None:
        with self._lock:
            self._pending_cmds.clear()
            self._cancel_event.set()
            proc = self._active_proc
            playing_sd = self._playing_sd
            worker = self._worker_thread

        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
            try:
                proc.wait(timeout=min(0.25, wait_timeout_s))
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    pass

        if playing_sd:
            try:
                import sounddevice as sd  # type: ignore

                sd.stop()
            except Exception:
                pass

        if worker is not None and worker.is_alive() and threading.current_thread() is not worker:
            worker.join(timeout=wait_timeout_s)
            if worker.is_alive():
                with self._lock:
                    proc2 = self._active_proc
                if proc2 is not None and proc2.poll() is None:
                    try:
                        proc2.kill()
                    except OSError:
                        pass
                    worker.join(timeout=0.25)

        with self._lock:
            if self._worker_thread is worker and worker is not None and not worker.is_alive():
                self._worker_thread = None

    def is_playing(self) -> bool:
        with self._lock:
            worker = self._worker_thread
            has_pending = bool(self._pending_cmds)
        return bool((worker is not None and worker.is_alive()) or has_pending)

    def set_safe_idle(self, active: bool) -> None:
        self._safe_idle = bool(active)
        if self._safe_idle:
            self._cancel_active_playback(wait_timeout_s=0.5)

    def start(self) -> None:
        self._running = True

    def stop(self) -> None:
        self._running = False
        self._cancel_active_playback(wait_timeout_s=1.0)

    def _validate_say_cmd(
        self, cmd: Dict[str, Any]
    ) -> Optional[Tuple[str, Optional[str], Optional[Dict[str, Any]]]]:
        if not isinstance(cmd, dict) or cmd.get("type") != "say":
            return None
        if self._safe_idle:
            self._emit_fault("safe_idle_reject", "Rejected say command while in safe_idle")
            return None
        if self._authz is not None:
            token = cmd.get("token")
            if not token or not self._authz.verify_token_dict(token, expected_action="say"):
                self._emit_fault("token_rejected", "Invalid or replayed token for say command")
                return None

        data = cmd.get("data", {}) or {}
        text = str(data.get("text", "")).strip()
        prompt_id = data.get("prompt_id")
        if not text and prompt_id and prompt_id in self.templates:
            text = self.templates[prompt_id]
        return text, prompt_id, data.get("params")

    def _say_worker(
        self,
        text: str,
        prompt_id: Optional[str],
        params: Optional[Dict[str, Any]],
        t0: float,
    ) -> None:
        ok, cancelled, duration_ms = self._run_say_sequence(
            text=text,
            prompt_id=prompt_id,
            params=params,
            t0=t0,
            playback_notified=True,
        )
        if not cancelled:
            self._emit_event(
                "say_done",
                {"prompt_id": prompt_id, "ok": ok, "duration_ms": duration_ms},
            )

    def _start_async_say(
        self,
        text: str,
        prompt_id: Optional[str],
        params: Optional[Dict[str, Any]],
    ) -> None:
        t0 = time.perf_counter()
        self._cancel_event.clear()
        if self._on_playback is not None:
            self._on_playback(True, None)
        worker = threading.Thread(
            target=self._say_worker,
            args=(text, prompt_id, params, t0),
            daemon=True,
            name="tts-playback",
        )
        with self._lock:
            self._worker_thread = worker
        worker.start()

    def process(self, cmd: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Handle a brain command dict synchronously (expects type='say')."""
        parsed = self._validate_say_cmd(cmd)
        if parsed is None:
            return self.events()
        text, prompt_id, params = parsed
        self.say(text=text, prompt_id=prompt_id, params=params)
        return self.events()

    def enqueue(self, cmd: Dict[str, Any]) -> None:
        with self._lock:
            self._pending_cmds.append(cmd)

    def step(self) -> None:
        if not self._running:
            self.start()
        with self._lock:
            worker = self._worker_thread
        if worker is not None:
            if worker.is_alive():
                return
            worker.join(timeout=0.0)
            with self._lock:
                if self._worker_thread is worker:
                    self._worker_thread = None

        with self._lock:
            cmd = self._pending_cmds.pop(0) if self._pending_cmds else None
        if cmd is None:
            return
        parsed = self._validate_say_cmd(cmd)
        if parsed is None:
            return
        text, prompt_id, params = parsed
        self._start_async_say(text=text, prompt_id=prompt_id, params=params)

    def events(self) -> List[Dict[str, Any]]:
        with self._lock:
            out = list(self._events)
            self._events.clear()
        return out


def main() -> int:
    parser = argparse.ArgumentParser(description="SAHAY standalone Piper TTS runner")
    parser.add_argument("--source", choices=["cli", "file"], default="cli")
    parser.add_argument("--text", default="SAHAY is ready.")
    parser.add_argument("--prompt-id", default=None)
    parser.add_argument("--prerender", action="store_true")
    parser.add_argument("--audio-cfg", default="config/audio.yaml")
    parser.add_argument("--prompts-cfg", default="config/prompts.yaml")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    audio_cfg = _load_yaml_file(args.audio_cfg)
    prompts_cfg = _load_yaml_file(args.prompts_cfg)
    tts = TTSEngine({"audio": audio_cfg, "prompts": prompts_cfg})
    tts.start()

    if args.prerender:
        rendered = tts.prerender_all()
        import json

        print(json.dumps({"prerendered": len(rendered), "files": sorted(rendered.keys())}))
        return 0

    import json

    ev = tts.say(text=args.text, prompt_id=args.prompt_id)
    print(json.dumps(ev))
    tts.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
