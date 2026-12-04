"""board/audio/asr.py - Constrained-grammar offline ASR using Vosk (Spec §14.2, §14.4).

Implements:
- Constrained phrase grammar PHRASES + [unk] built from config/commands.yaml
- Wake word detection ("sahay" + configured aliases) -> CMD_WINDOW_S command window
- Inline wake+command utterance support ("sahay set ac to twenty four")
- Number-word normalization ("twenty four" -> 24) and intent/slot extraction
- Confirm mode ("yes"/"yeah"/"okay"/"haan" -> "yes", "no"/"nahi"/"cancel" -> "no")
- Self-hearing mute window during TTS playback + MUTE_TAIL_MS with recognizer reset
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import time
import wave
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

import numpy as np
import yaml

logger = logging.getLogger("board.audio.asr")

_UNITS: Dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}

_TENS: Dict[str, int] = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}

_INT_TO_WORDS: Dict[int, str] = {
    18: "eighteen",
    19: "nineteen",
    20: "twenty",
    21: "twenty one",
    22: "twenty two",
    23: "twenty three",
    24: "twenty four",
    25: "twenty five",
    26: "twenty six",
    27: "twenty seven",
    28: "twenty eight",
}

_SLOT_RANGE_RE = re.compile(r"^number_(\d+)_(\d+)$")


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


def words_to_int(token_str: str) -> Optional[int]:
    """Convert a digit string or English number words (0-99) to int."""
    s = re.sub(r"[-_]+", " ", token_str.strip().lower())
    s = re.sub(r"\s+", " ", s)
    if not s:
        return None
    if s.isdigit():
        return int(s)
    parts = s.split(" ")
    if len(parts) == 1:
        w = parts[0]
        if w in _UNITS:
            return _UNITS[w]
        if w in _TENS:
            return _TENS[w]
        return None
    if len(parts) == 2 and parts[0] in _TENS and parts[1] in _UNITS and _UNITS[parts[1]] < 10:
        return _TENS[parts[0]] + _UNITS[parts[1]]
    return None


def normalize_number_words(text: str) -> str:
    """Replace English number words (0-99) in text with digit strings."""
    tokens = re.sub(r"[-]+", " ", text.strip().lower()).split()
    out: List[str] = []
    i = 0
    while i < len(tokens):
        if i + 1 < len(tokens) and tokens[i] in _TENS and tokens[i + 1] in _UNITS and _UNITS[tokens[i + 1]] < 10:
            out.append(str(_TENS[tokens[i]] + _UNITS[tokens[i + 1]]))
            i += 2
            continue
        if tokens[i] in _TENS:
            out.append(str(_TENS[tokens[i]]))
            i += 1
            continue
        if tokens[i] in _UNITS:
            out.append(str(_UNITS[tokens[i]]))
            i += 1
            continue
        out.append(tokens[i])
        i += 1
    return " ".join(out)


def _expand_alternations(pattern: str) -> List[str]:
    """Expand simple regex-style (a|b) groups in a command pattern."""
    m = re.search(r"\(([^()]+)\)", pattern)
    if not m:
        return [pattern]
    prefix = pattern[: m.start()]
    suffix = pattern[m.end() :]
    options = [opt.strip() for opt in m.group(1).split("|")]
    results: List[str] = []
    for opt in options:
        results.extend(_expand_alternations(f"{prefix}{opt}{suffix}"))
    return results


def _normalize_command_rule(rule: Any) -> Dict[str, Any]:
    if isinstance(rule, dict):
        return rule
    out: Dict[str, Any] = {
        "intent": str(getattr(rule, "intent", "")),
        "slots": dict(getattr(rule, "slots", None) or {}),
    }
    phrases = list(getattr(rule, "phrases", None) or [])
    pattern = getattr(rule, "pattern", None)
    if phrases:
        out["phrases"] = [str(p) for p in phrases]
    if pattern is not None:
        out["pattern"] = str(pattern)
    return out


def _normalize_commands_cfg(commands_cfg: Any) -> Dict[str, Any]:
    if commands_cfg is None:
        return {}
    if isinstance(commands_cfg, dict):
        out = dict(commands_cfg)
        out["commands"] = [_normalize_command_rule(r) for r in (commands_cfg.get("commands") or [])]
        return out
    return {
        "wake": [str(w) for w in (getattr(commands_cfg, "wake", None) or [])],
        "wake_aliases": [str(w) for w in (getattr(commands_cfg, "wake_aliases", None) or [])],
        "confirm_yes": [str(w) for w in (getattr(commands_cfg, "confirm_yes", None) or [])],
        "confirm_no": [str(w) for w in (getattr(commands_cfg, "confirm_no", None) or [])],
        "commands": [_normalize_command_rule(r) for r in (getattr(commands_cfg, "commands", None) or [])],
    }


def _obj_to_asr_dict(obj: Any) -> Optional[Dict[str, Any]]:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return dict(obj)
    if hasattr(obj, "WAKE_MIN_CONF") and hasattr(obj, "model"):
        return {
            "model": getattr(obj, "model"),
            "WAKE_MIN_CONF": getattr(obj, "WAKE_MIN_CONF"),
            "ASR_MIN_CONF": getattr(obj, "ASR_MIN_CONF"),
            "CMD_WINDOW_S": getattr(obj, "CMD_WINDOW_S"),
            "MUTE_TAIL_MS": getattr(obj, "MUTE_TAIL_MS"),
        }
    return None


def build_grammar_phrases(commands_cfg: Any) -> List[str]:
    """Build deduplicated Vosk grammar phrase list including [unk]."""
    commands_cfg = _normalize_commands_cfg(commands_cfg)
    phrases: List[str] = []

    def add_phrase(p: str) -> None:
        cleaned = re.sub(r"\s+", " ", p.strip().lower())
        if cleaned and cleaned not in phrases:
            phrases.append(cleaned)

    for w in commands_cfg.get("wake", []):
        add_phrase(str(w))
    for w in commands_cfg.get("wake_aliases", []):
        add_phrase(str(w))

    for entry in commands_cfg.get("commands", []):
        if entry.get("phrases"):
            for p in entry["phrases"]:
                add_phrase(str(p))
        elif entry.get("pattern"):
            pat = str(entry["pattern"])
            slots = entry.get("slots", {}) or {}
            # Expand {slot} using declared number_A_B range if present
            expanded_templates = _expand_alternations(pat)
            slot_names = re.findall(r"\{(\w+)\}", pat)
            for tmpl in expanded_templates:
                if not slot_names:
                    add_phrase(tmpl)
                    continue
                slot_name = slot_names[0]
                slot_spec = str(slots.get(slot_name, ""))
                m = _SLOT_RANGE_RE.match(slot_spec)
                if m:
                    lo, hi = int(m.group(1)), int(m.group(2))
                    for val in range(lo, hi + 1):
                        word_form = _INT_TO_WORDS.get(val)
                        if word_form:
                            add_phrase(tmpl.replace(f"{{{slot_name}}}", word_form))
                        else:
                            add_phrase(tmpl.replace(f"{{{slot_name}}}", str(val)))

    for p in commands_cfg.get("confirm_yes", []):
        add_phrase(str(p))
    for p in commands_cfg.get("confirm_no", []):
        add_phrase(str(p))

    if "[unk]" not in phrases:
        phrases.append("[unk]")
    return phrases


def parse_command_intent(text: str, commands_cfg: Any) -> Optional[Tuple[str, Dict[str, Any]]]:
    """Parse recognized text against commands.yaml rules -> (intent, slots) or None."""
    commands_cfg = _normalize_commands_cfg(commands_cfg)
    cleaned = re.sub(r"\s+", " ", text.strip().lower())
    if not cleaned or cleaned == "[unk]":
        return None
    normalized = normalize_number_words(cleaned)

    for entry in commands_cfg.get("commands", []):
        intent = str(entry.get("intent", ""))
        base_slots = dict(entry.get("slots", {}) or {})

        if entry.get("phrases"):
            for p in entry["phrases"]:
                cand = re.sub(r"\s+", " ", str(p).strip().lower())
                if cleaned == cand or normalized == cand:
                    return intent, base_slots

        if entry.get("pattern"):
            pat = str(entry["pattern"]).strip().lower()
            slot_specs = dict(entry.get("slots", {}) or {})
            # Build regex with named capture groups for {slot}
            regex_str = pat
            slot_names = re.findall(r"\{(\w+)\}", pat)
            for sname in slot_names:
                regex_str = regex_str.replace(f"{{{sname}}}", f"(?P<{sname}>.+?)")
            regex_str = f"^{regex_str}$"

            for candidate_text in (normalized, cleaned):
                m = re.match(regex_str, candidate_text)
                if m:
                    extracted_slots: Dict[str, Any] = {}
                    valid = True
                    for sname in slot_names:
                        raw_val = m.group(sname)
                        spec = str(slot_specs.get(sname, ""))
                        range_m = _SLOT_RANGE_RE.match(spec)
                        if range_m:
                            lo, hi = int(range_m.group(1)), int(range_m.group(2))
                            num_val = words_to_int(raw_val)
                            if num_val is None or not (lo <= num_val <= hi):
                                valid = False
                                break
                            extracted_slots[sname] = num_val
                        else:
                            extracted_slots[sname] = raw_val
                    if valid:
                        return intent, extracted_slots
    return None


class ASREngine:
    """Offline constrained-grammar Vosk ASR engine with wake/command/confirm FSM."""

    def __init__(
        self,
        cfg: Optional[Any] = None,
        on_wake: Optional[Callable[[str], None]] = None,
        source_mode: Optional[str] = None,
    ):
        root = _repo_root()

        audio_section = _extract_attr_or_key(cfg, "audio", cfg)
        asr_raw = _extract_attr_or_key(audio_section, "asr", audio_section)
        asr_cfg = _obj_to_asr_dict(asr_raw)
        if asr_cfg is None or "WAKE_MIN_CONF" not in asr_cfg:
            audio_cfg_default = _load_yaml_file(root / "config" / "audio.yaml")
            asr_cfg = {**audio_cfg_default.get("asr", {}), **(asr_cfg or {})}

        commands_raw = _extract_attr_or_key(cfg, "commands", None)
        if commands_raw is None:
            commands_cfg = _normalize_commands_cfg(_load_yaml_file(root / "config" / "commands.yaml"))
        else:
            commands_cfg = _normalize_commands_cfg(commands_raw)

        io_cfg = _extract_attr_or_key(cfg, "io", None)
        audio_in_cfg = _extract_attr_or_key(io_cfg, "audio_in", {}) if io_cfg is not None else {}

        self.asr_cfg: Dict[str, Any] = dict(asr_cfg)
        self.commands_cfg: Dict[str, Any] = dict(commands_cfg)
        self.model_path: str = str(self.asr_cfg["model"])
        self.wake_min_conf: float = float(self.asr_cfg["WAKE_MIN_CONF"])
        self.asr_min_conf: float = float(self.asr_cfg["ASR_MIN_CONF"])
        self.cmd_window_s: float = float(self.asr_cfg["CMD_WINDOW_S"])
        self.mute_tail_s: float = float(self.asr_cfg["MUTE_TAIL_MS"]) / 1000.0
        self.sample_rate: int = int(_extract_attr_or_key(audio_in_cfg, "rate", 16000) or 16000)

        # "none": the caller feeds audio to process() itself (the p_audio runtime loop does this)
        self.source_mode: str = str(source_mode or _extract_attr_or_key(cfg, "source_mode", "shared") or "shared")
        self.source_path: Optional[str] = _extract_attr_or_key(cfg, "source_path", None)

        self.phrases: List[str] = build_grammar_phrases(self.commands_cfg)
        self._wake_words: List[str] = [
            re.sub(r"\s+", " ", str(w).strip().lower())
            for w in (list(self.commands_cfg.get("wake", [])) + list(self.commands_cfg.get("wake_aliases", [])))
            if str(w).strip()
        ]
        # Match longest wake alias first if prefix-stripping
        self._wake_words.sort(key=len, reverse=True)
        self._confirm_yes = {str(w).strip().lower() for w in self.commands_cfg.get("confirm_yes", [])}
        self._confirm_no = {str(w).strip().lower() for w in self.commands_cfg.get("confirm_no", [])}

        self.mode: str = "wake"
        self._cmd_deadline_ts: float = 0.0
        self._tts_active: bool = False
        self._muted_until_ts: float = 0.0
        self.ignored_count: int = 0
        self._seq: int = 0
        self._events: List[Dict[str, Any]] = []
        self._ring_signals: List[str] = []
        self._on_wake = on_wake

        self._model: Any = None
        self._rec: Any = None
        self._audio_src: Any = None
        self._running: bool = False

    def _emit_event(self, event_type: str, ts: float, data: Dict[str, Any]) -> Dict[str, Any]:
        env = {
            "type": event_type,
            "ts": float(ts),
            "source": "audio.asr",
            "seq": self._seq,
            "data": data,
        }
        self._seq += 1
        self._events.append(env)
        return env

    def _emit_fault(self, what: str, detail: str, ts: Optional[float] = None) -> Dict[str, Any]:
        return self._emit_event(
            "fault",
            time.time() if ts is None else ts,
            {"proc": "p_audio", "what": what, "detail": detail},
        )

    def _reset_recognizer(self) -> None:
        if self._rec is not None and hasattr(self._rec, "Reset"):
            try:
                self._rec.Reset()
            except Exception as exc:
                logger.warning("Vosk recognizer reset failed: %s", exc)

    def set_mode(self, mode: str) -> None:
        """Set ASR mode ('wake', 'command', or 'confirm')."""
        if mode not in {"wake", "command", "confirm"}:
            raise ValueError(f"Unsupported ASR mode: {mode}")
        if self.mode != mode:
            self._reset_recognizer()
        self.mode = mode
        if mode == "command":
            self._cmd_deadline_ts = time.time() + self.cmd_window_s

    def set_muted_until(self, ts: float) -> None:
        """Mute ASR input until wall/stream timestamp ts and reset recognizer."""
        self._muted_until_ts = max(self._muted_until_ts, float(ts))
        self._reset_recognizer()

    def on_tts_playing(self, active: bool, end_ts: Optional[float] = None) -> None:
        """Self-hearing guard hook called when TTS playback starts/stops.

        Called from the TTS worker thread, so it only sets flags and never touches the Vosk
        recognizer (not thread-safe). process() runs on the p_audio main loop and resets the
        recognizer itself while muted. The mute tail is set before _tts_active is cleared so
        is_muted() never has a gap."""
        if not active:
            ref_ts = time.time() if end_ts is None else float(end_ts)
            self._muted_until_ts = max(self._muted_until_ts, ref_ts + self.mute_tail_s)
        self._tts_active = bool(active)

    def is_muted(self, ts: Optional[float] = None) -> bool:
        if self._tts_active:
            return True
        now = time.time() if ts is None else float(ts)
        return now < self._muted_until_ts

    def pop_ring_signals(self) -> List[str]:
        sigs = list(self._ring_signals)
        self._ring_signals.clear()
        return sigs

    def start(self) -> None:
        """Initialize Vosk model/recognizer and AudioSource."""
        if self._running:
            return
        try:
            from vosk import KaldiRecognizer, Model  # type: ignore
        except ImportError as exc:
            raise RuntimeError("vosk package is required for live ASR recognition") from exc

        model_dir = Path(self.model_path)
        if not model_dir.is_absolute():
            model_dir = _repo_root() / model_dir
        if not model_dir.exists():
            raise FileNotFoundError(f"Vosk model directory not found: {model_dir}")

        self._model = Model(str(model_dir))
        # Vosk silently drops grammar words its model does not know (e.g. "sahay" in the small
        # en-us model), so a wake word could never fire. Refuse to start instead: p_audio then
        # reports init_failed and the vosk_loaded boot check fails loudly.
        # vosk 0.3.45 names it Model.vosk_model_find_word (returns -1 for an unknown word).
        find_word = getattr(self._model, "vosk_model_find_word", None) or getattr(self._model, "find_word")
        missing = sorted({
            w for p in self.phrases if p != "[unk]" for w in p.split() if find_word(w) < 0
        })
        if missing:
            raise RuntimeError(f"grammar words not in the Vosk model vocabulary ({model_dir.name}): {missing}")
        self._rec = KaldiRecognizer(self._model, self.sample_rate, json.dumps(self.phrases))
        self._rec.SetWords(True)

        if self.source_mode in {"shared", "device", "file"}:
            from board.capture import AudioSource  # lazy import so pure logic tests stay decoupled

            kwargs: Dict[str, Any] = {"mode": self.source_mode}
            if self.source_path is not None:
                kwargs["path"] = self.source_path
            self._audio_src = AudioSource(**kwargs)
        self._running = True

    def stop(self) -> None:
        """Flush final recognition if unmuted and release audio resources."""
        if self._rec is not None and not self.is_muted():
            try:
                final_res = json.loads(self._rec.FinalResult())
                self.process_recognition(final_res, ts=time.time())
            except Exception as exc:
                logger.warning("ASR FinalResult failed: %s", exc)
        if self._audio_src is not None and hasattr(self._audio_src, "close"):
            try:
                self._audio_src.close()
            except Exception:
                pass
        self._audio_src = None
        self._running = False

    def step(self) -> None:
        """Read one audio chunk from AudioSource and process it."""
        if not self._running:
            self.start()
        if self._audio_src is None:
            return
        try:
            chunk, ts = self._audio_src.read()
        except Exception as exc:
            logger.error("AudioSource read failed: %s", exc)
            self._emit_fault("audio_read_error", str(exc))
            return
        if chunk is not None and len(chunk) > 0:
            self.process(chunk, ts=ts)

    def process(self, chunk: Union[bytes, bytearray, np.ndarray], ts: Optional[float] = None) -> List[Dict[str, Any]]:
        """Process a raw PCM16 audio chunk (512 int16 samples or bytes)."""
        now = time.time() if ts is None else float(ts)
        if self.is_muted(now):
            self._reset_recognizer()
            return []

        if self._rec is None:
            raise RuntimeError("ASREngine recognizer is not initialized; call start() first")

        if isinstance(chunk, np.ndarray):
            if chunk.dtype != np.int16:
                if np.issubdtype(chunk.dtype, np.floating):
                    arr = np.clip(chunk, -1.0, 1.0)
                    pcm_bytes = (arr * 32767.0).astype(np.int16).tobytes()
                else:
                    pcm_bytes = chunk.astype(np.int16).tobytes()
            else:
                pcm_bytes = chunk.tobytes()
        else:
            pcm_bytes = bytes(chunk)

        if self._rec.AcceptWaveform(pcm_bytes):
            res = json.loads(self._rec.Result())
            return self.process_recognition(res, ts=now)
        return []

    @staticmethod
    def _extract_confidence(result: Dict[str, Any], token_slice: Optional[slice] = None) -> float:
        words = result.get("result")
        if isinstance(words, list) and words:
            subset = words[token_slice] if token_slice is not None else words
            confs = [float(w.get("conf", 0.0)) for w in subset if isinstance(w, dict)]
            if confs:
                return min(confs)
        if "conf" in result:
            return float(result["conf"])
        return 0.0

    def _match_wake(self, text: str, result: Dict[str, Any]) -> Optional[Tuple[str, float, str]]:
        """Match wake phrase at start of utterance -> (wake_phrase, conf, remainder_text)."""
        for wake_phrase in self._wake_words:
            if text == wake_phrase or text.startswith(wake_phrase + " "):
                wake_word_count = len(wake_phrase.split())
                conf = self._extract_confidence(result, slice(0, wake_word_count))
                remainder = text[len(wake_phrase) :].strip()
                return wake_phrase, conf, remainder
        return None

    def process_recognition(self, result: Dict[str, Any], ts: Optional[float] = None) -> List[Dict[str, Any]]:
        """Run ASR state machine on a Vosk recognition result dict."""
        now = time.time() if ts is None else float(ts)
        if self.is_muted(now):
            return []

        raw_text = str(result.get("text", "")).strip().lower()
        text = re.sub(r"\s+", " ", raw_text)
        if not text:
            return []

        if self.mode == "command" and now > self._cmd_deadline_ts:
            self.mode = "wake"

        if text == "[unk]":
            self.ignored_count += 1
            return []

        emitted: List[Dict[str, Any]] = []

        if self.mode == "wake":
            wake_match = self._match_wake(text, result)
            if wake_match is None:
                self.ignored_count += 1
                return []
            wake_phrase, wake_conf, remainder = wake_match
            if wake_conf < self.wake_min_conf:
                self.ignored_count += 1
                return []

            self._ring_signals.append("listening")
            if self._on_wake is not None:
                self._on_wake("listening")

            if remainder:
                wake_wc = len(wake_phrase.split())
                cmd_conf = self._extract_confidence(result, slice(wake_wc, None))
                parsed = parse_command_intent(remainder, self.commands_cfg)
                if parsed is not None and cmd_conf >= self.asr_min_conf:
                    intent, slots = parsed
                    emitted.append(
                        self._emit_event(
                            "voice_command",
                            now,
                            {
                                "intent": intent,
                                "slots": slots,
                                "text": text,
                                "conf": round(float(cmd_conf), 4),
                            },
                        )
                    )
                    self.mode = "wake"
                    return emitted

            self.mode = "command"
            self._cmd_deadline_ts = now + self.cmd_window_s
            return emitted

        if self.mode == "command":
            conf = self._extract_confidence(result)
            if conf < self.asr_min_conf:
                self.ignored_count += 1
                return []
            parsed = parse_command_intent(text, self.commands_cfg)
            if parsed is None:
                self.ignored_count += 1
                return []
            intent, slots = parsed
            emitted.append(
                self._emit_event(
                    "voice_command",
                    now,
                    {
                        "intent": intent,
                        "slots": slots,
                        "text": text,
                        "conf": round(float(conf), 4),
                    },
                )
            )
            self.mode = "wake"
            return emitted

        if self.mode == "confirm":
            conf = self._extract_confidence(result)
            if conf < self.asr_min_conf:
                self.ignored_count += 1
                return []
            if text in self._confirm_yes:
                val = "yes"
            elif text in self._confirm_no:
                val = "no"
            else:
                self.ignored_count += 1
                return []
            emitted.append(
                self._emit_event(
                    "confirm_input",
                    now,
                    {"channel": "voice", "value": val, "conf": round(float(conf), 4)},
                )
            )
            return emitted

        return []

    def events(self) -> List[Dict[str, Any]]:
        out = list(self._events)
        self._events.clear()
        return out


def _run_wav_file(engine: ASREngine, wav_path: str) -> List[Dict[str, Any]]:
    with wave.open(wav_path, "rb") as wf:
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2 or wf.getframerate() != engine.sample_rate:
            raise ValueError(
                f"Expected mono 16-bit {engine.sample_rate} Hz WAV, got "
                f"{wf.getnchannels()}ch {wf.getsampwidth() * 8}-bit {wf.getframerate()} Hz"
            )
        engine.source_mode = "none"
        engine.start()
        t_cur = 0.0
        chunk_frames = 512
        while True:
            data = wf.readframes(chunk_frames)
            if not data:
                break
            engine.process(data, ts=t_cur)
            t_cur += len(data) / (2.0 * engine.sample_rate)
        engine.stop()
        return engine.events()


def main() -> int:
    parser = argparse.ArgumentParser(description="SAHAY standalone Vosk ASR runner")
    parser.add_argument("--source", choices=["device", "file", "shared"], default="file")
    parser.add_argument("--file", dest="file_path", help="Path to 16 kHz mono PCM16 WAV when --source file")
    parser.add_argument("--mode", choices=["wake", "command", "confirm"], default="wake")
    parser.add_argument("--audio-cfg", default="config/audio.yaml")
    parser.add_argument("--commands-cfg", default="config/commands.yaml")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    audio_cfg = _load_yaml_file(args.audio_cfg)
    commands_cfg = _load_yaml_file(args.commands_cfg)
    engine = ASREngine({"audio": audio_cfg, "commands": commands_cfg, "source_mode": args.source})
    engine.set_mode(args.mode)

    if args.source == "file":
        if not args.file_path:
            parser.error("--file is required when --source file")
        for ev in _run_wav_file(engine, args.file_path):
            print(json.dumps(ev))
        return 0

    engine.start()
    try:
        while True:
            engine.step()
            for ev in engine.events():
                print(json.dumps(ev), flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        engine.stop()
        for ev in engine.events():
            print(json.dumps(ev), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
