"""board/audio - Offline speech recognition (Vosk) and speech output (Piper)."""

from __future__ import annotations

from typing import Any

__all__ = [
    "ASREngine",
    "TTSEngine",
    "build_grammar_phrases",
    "normalize_number_words",
    "parse_command_intent",
    "render_prompt",
]


def __getattr__(name: str) -> Any:
    if name in {"ASREngine", "build_grammar_phrases", "normalize_number_words", "parse_command_intent"}:
        from board.audio import asr

        return getattr(asr, name)
    if name in {"TTSEngine", "render_prompt"}:
        from board.audio import tts

        return getattr(tts, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
