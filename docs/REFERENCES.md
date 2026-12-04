# SAHAY — Sources and Licence Status

**Document:** `docs/REFERENCES.md`  
**Phase:** Phase 8 Deliverable  
**Status:** Sources, Licences, and Pending Decisions

---

## 1. Demographic & Clinical Literature

1. **UNFPA India Ageing Report 2023:**
   - *Citation:* United Nations Population Fund (UNFPA) India, *Caring for Our Elders: Institutional Responses: India Ageing Report 2023*, New Delhi.
   - *Claim supported:* India aged 60+ population ~138 million in 2021; projected to double to > 20% by 2050.
2. **Agewell Foundation Study on Solo Aging (2024):**
   - *Citation:* Agewell Foundation, *Study on Solo Aging: Survey of 10,000 Older Persons Across India*, September 2024 (Reported via PTI).
   - *Claim supported:* 14.3% of older adults live alone; 41.9% of those living alone have done so for 5+ years.
3. **Longitudinal Ageing Study in India (LASI) Wave 1 (Falls):**
   - *Citation:* LASI Wave 1 (2017-2019), International Institute for Population Sciences (IIPS), published in *BMC Geriatrics* 2022.
   - *Claim supported:* Overall fall prevalence among older adults (60+) in India is 12.5% (13.6% women, 11.4% men).
4. **LASI Wave 1 (Visual Impairment):**
   - *Citation:* LASI Wave 1 Visual Health Module, published in *BMC Public Health* 2022.
   - *Claim supported:* ~34% of older adults report visual impairment/low vision; 1.63% complete blindness; risk of falls correlates with worsening visual impairment.

---

## 2. Software Frameworks & Licensing Verification

Licenses inspected on host and board filesystems:

| Component / Library | Purpose in SAHAY | Declared License | Verified Location & Quoted First Line | Verification Status |
|---|---|---|---|---|
| **pytest** | Deterministic unit & safety testing | MIT License | Host: `/home/magiclab/.local/lib/python3.10/site-packages/pytest-9.1.1.dist-info/licenses/LICENSE`<br>First Line: `"The MIT License (MIT)"` | **VERIFIED** |
| **NumPy (`numpy`)** | Array manipulation in abstract interfaces & fake drivers | BSD 3-Clause | Board: `/home/orin/.local/lib/python3.10/site-packages/numpy-2.2.6.dist-info/LICENSE.txt`<br>First Line: `"Copyright (c) 2005-2024, NumPy Developers."` | **VERIFIED** |
| **PyYAML (`yaml`)** | Configuration loading (`policy.yaml`, `zones.yaml`) | MIT License | Host: `/usr/share/doc/python3-yaml/copyright`<br>License section: `"MIT License"` | **VERIFIED** |
| **OpenCV packaging on the board** | JetPack system package `python3-opencv` 4.5.4+dfsg-9ubuntu4 (no pip OpenCV; `requirements-board.txt`) | Apache-2.0 AND BSD-3-Clause | Board: `/usr/share/doc/python3-opencv/copyright` line 37, `Files: *` → `License: Apache-2.0 AND BSD-3-Clause` (read 2026-12-04). The earlier pip `opencv_contrib_python-5.0.0.93` is no longer installed on the board (`pip3 list`, 2026-12-04) | **VERIFIED** |
| **OpenCV Core Library (`cv2`)** | Core computer vision & image processing engine | Apache 2.0 (OpenCV 4.5+) | Board: `/usr/lib/python3/dist-packages/cv2.cpython-310-aarch64-linux-gnu.so` from `python3-opencv` (`dpkg -S`) | **VERIFIED** |
| **MediaPipe (`mediapipe`)** | Hand landmark and gesture recognition engine | Apache 2.0 | Board: `/home/orin/.local/lib/python3.10/site-packages/mediapipe-1.1.0.dist-info/licenses/LICENSE`<br>First Line: `"Apache License"`, `"Version 2.0, January 2004"`; METADATA `License: Apache 2.0` (read 2026-12-04). Installed with `--no-deps` (`requirements-board-nodeps.txt`) so pip OpenCV is not pulled in | **VERIFIED** |
| **CUDA Python (`cuda-python` 13.3.1, `cuda-bindings`)** | GPU buffers for TensorRT engines (driver API) | NVIDIA Software License (`LicenseRef-NVIDIA-SOFTWARE-LICENSE`), proprietary, not open source | Board: `/home/orin/.local/lib/python3.10/site-packages/cuda_python-13.3.1.dist-info/licenses/LICENSE`<br>First Line: `"NVIDIA SOFTWARE LICENSE"`; clause 1: NVIDIA grants "a non-exclusive limited license to: (a) install and use the SOFTWARE, and (b) distribute the SOFTWARE subject to the distribution requirements" (read 2026-12-04). Installed from PyPI on the board, not copied into this repo | **VERIFIED** |
| **Vosk (`vosk` 0.3.45)** + deps `srt` 3.5.3, `websockets` 16.1.1 | Offline speech recognition (wake word, commands, yes/no) | Apache-2.0 (vosk); MIT (srt); BSD-3-Clause (websockets) | PyPI metadata read 2026-12-04: vosk classifier `License :: OSI Approved :: Apache Software License`; srt `MIT`; websockets `License-Expression: BSD-3-Clause`. Installed in `/home/orin/sahay-stage3/.venv` | **VERIFIED (PyPI metadata)** |
| **Piper TTS (`piper-tts` 1.2.0)** + `piper-phonemize` 1.1.0 | Offline speech synthesis of the prompts | MIT (piper-tts 1.2.0, rhasspy/piper; piper-phonemize). **The piper-phonemize wheel bundles espeak-ng, GPL-3.0.** piper-tts 1.3.0 (piper1-gpl) is GPL-3.0-or-later and is not used | PyPI metadata read 2026-12-04: piper-tts 1.2.0 `License: MIT`; 1.3.0 `GPL-3.0-or-later`. `rhasspy/piper-phonemize` LICENSE.md: `"MIT License"`. espeak-ng runs as part of the installed wheel on the board; no GPL code is copied into this repo (rule 3) | **VERIFIED (PyPI / GitHub)** |
| **Web app frontend: React 19.3.1, react-dom, Vite 8.4.1** | Browser UI in webapp/ui (built to webapp/dist) | MIT | `webapp/ui/node_modules/react/LICENSE` first line `"MIT License"`; `vite/LICENSE.md`: `"Vite is released under the MIT license"` (read 2026-12-05). Build-time only for Vite; the built bundle contains React | **VERIFIED** |
| **lucide-react 1.87.0** | Icons in the web app | ISC | `webapp/ui/node_modules/lucide-react/LICENSE` first line `"ISC License"` (read 2026-12-05) | **VERIFIED** |
| **Inter (via @fontsource-variable/inter 5.3.0)** | Web app typeface, bundled so it works offline | SIL Open Font License 1.1 | `webapp/ui/node_modules/@fontsource-variable/inter/LICENSE`: `"Copyright 2016 The Inter Project Authors"`, SIL OFL 1.1 (read 2026-12-05) | **VERIFIED** |
| **Ultralytics YOLOv8 (`yolov8n`)** | Stand-in hazard detector baseline (benchmarking only) | AGPL-3.0 / Enterprise | Board: `/home/orin/.local/lib/python3.10/site-packages/ultralytics-8.4.138.dist-info/licenses/LICENSE`<br>First Line: `"GNU AFFERO GENERAL PUBLIC LICENSE"` | **LICENCE DECISION PENDING.** Prohibited for final production under Standing Rules §10; used only as uncommitted stand-in until human selects permissive replacement (e.g., YOLOX / Apache-2.0). |
| **ZeroMQ (`pyzmq`)** | Multi-process IPC broker | BSD 3-Clause / LGPL | Target runtime dependency for Phase 7 broker; package metadata not yet installed. | **NOT INSTALLED ON BOARD** |

---

## 3. Hardware Reference Materials

1. **NVIDIA Jetson Linux Developer Guide:**
   - URL: `https://docs.nvidia.com/jetson/`
   - Scope: JetPack L4T kernel documentation, GPIO memory mapping, NVidia nvpmodel power modes.
2. **Vishay Semiconductors TSAL6200 High Speed Infrared Emitting Diode Datasheet (Document Number: 81010):**
   - Datasheet Document Number: 81010, Vishay Intertechnology.
   - Angle of half intensity: $\phi = \pm 17^\circ$ (per datasheet table: "Angle of half intensity: $\pm 17^\circ$").
   - Forward voltage: $V_F = 1.35\text{ V}$ typical ($1.6\text{ V}$ max at $I_F = 100\text{ mA}$).
   - Peak wavelength: $\lambda_p = 940\text{ nm}$.
   - Photobiological eye safety: Subject to IEC 62471 (Exempt Group).
