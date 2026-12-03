# Piper TTS Installation & Usage on Jetson Orin Nano

## Overview

SAHAY uses **Piper** for offline, CPU-only text-to-speech synthesis (`board/audio/tts.py`).
Because Piper (`piper1-gpl` / `espeak-ng`) is distributed under **GPL-3.0**, **zero Piper source code is copied into this repository**. Instead, Piper is installed separately on the target board and invoked strictly as an external subprocess (`piper` binary or `python3 -m piper`).

## Board Installation (Jetson Orin Nano, ARM64 / Ubuntu 22.04)

Option A — Python package (recommended):
```bash
pip install --no-deps piper-tts
# or in the board virtualenv:
pip install piper-tts
python3 -m piper --help
```

Option B — Standalone ARM64 release binary:
```bash
# Download piper_linux_aarch64.tar.gz from official Piper releases, extract to /opt/piper,
# and symlink /usr/local/bin/piper -> /opt/piper/piper
piper --help
```

## Voice Model Download

```bash
bash models/piper/download.sh
```
This downloads and SHA-256 verifies:
- `models/piper/en_US-lessac-medium.onnx` (22,050 Hz, 1 speaker, medium quality)
- `models/piper/en_US-lessac-medium.onnx.json`

## Pre-Rendering Prompts at Boot

To eliminate synthesis latency during operation, `TTSEngine.prerender_all()` renders static prompts and small parameterized combinations (zones × spill/obstacle prompts, temperatures 25–40 × `climate_ask`, 18–28 × `ac_set_done`) from `config/prompts.yaml` into `assets/prompts/*.wav` (gitignored):

```bash
python3 -m board.audio.tts --prerender
```

## Self-Hearing Protection

`TTSEngine` notifies `ASREngine.on_tts_playing(True)` before playback and `ASREngine.on_tts_playing(False, end_ts)` after playback finishes. `ASREngine` discards incoming microphone audio during playback plus `MUTE_TAIL_MS` (300 ms in `config/audio.yaml`) and resets the Vosk recognizer.
