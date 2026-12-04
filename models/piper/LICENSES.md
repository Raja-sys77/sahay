# Piper TTS Runtime & Voice Licenses

## 1. Piper Runtime (External Program — NOT Copied into Repo)

- **Software**: Piper TTS (`OHF-Voice/piper1-gpl`, previously `rhasspy/piper`) + `espeak-ng` phonemizer
- **License**: **GPL-3.0** (`piper1-gpl` / `espeak-ng`; legacy `rhasspy/piper` C++ wrapper MIT)
- **Compliance**: Per SAHAY Spec §14.3 and §18.4, zero GPL/AGPL source code is copied into this repository. Piper is installed externally on the Jetson Orin Nano and invoked strictly as an external subprocess (`piper` CLI or `python3 -m piper`) from `board/audio/tts.py`. See `docs/PIPER.md` for installation steps.

## 2. Voice Model: `en_US-lessac-medium`

- **Source**: <https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/lessac/medium>
- **Files**:
  - `en_US-lessac-medium.onnx` (63,201,294 bytes; SHA-256: `5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f`)
  - `en_US-lessac-medium.onnx.json` (4,885 bytes; SHA-256: `efe19c417bed055f2d69908248c6ba650fa135bc868b0e6abb3da181dab690a0`)
- **Dataset & License (Quoted from `MODEL_CARD`)**:

```text
# Model card for lessac (medium)

* Language: en_US (English, United States)
* Speakers: 1
* Quality: medium
* Samplerate: 22,050Hz

## Dataset

* URL: https://www.cstr.ed.ac.uk/projects/blizzard/2013/lessac_blizzard2013/
* License: https://www.cstr.ed.ac.uk/projects/blizzard/2013/lessac_blizzard2013/license.html

## Training

Trained from scratch.
```

- **Voice Model Weights License**: MIT / Blizzard Challenge 2013 Non-Commercial / Research & Open Distribution terms per `rhasspy/piper-voices` & `cstr.ed.ac.uk` Blizzard 2013 Lessac license (verify commercial terms prior to any commercial deployment outside research/competition).
