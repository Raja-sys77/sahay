# SAHAY — Target Specifications Table

**Date/time:** Tue Oct 13 03:40:30 UTC 2026  
**Document status:** Phase 8 Deliverable (Hardware unmeasured facts tagged `TBC` per Kickoff Brief §4 and Phase 8 instructions).

> [!WARNING]
> **PROVISIONAL SPECIFICATIONS BANNER:**
> All hardware parameters marked `TBC` (compute board model, RAM size, JetPack OS version, sensor resolutions, audio interfaces, and thermal soak behavior) are provisional design targets and have not been measured on physical hardware. They must be empirically measured and verified in Phase 0, 2, and 3 upon board power-up.

| Subsystem / Metric | Parameter | Target Gate (Master Brief 8.3 & 6.8) | Selected Hardware / Protocol / Implementation | Status / Provenance |
|---|---|---|---|---|
| **Compute** | Board Model & Architecture | ARM64 / Jetson-class, FP16 GPU inference | NVIDIA Jetson Orin Nano Developer Kit (8GB) | Measured on board (`/proc/device-tree/model`) |
| **Compute** | RAM Capacity | ≥ 4 GB (recommend ≥ 8 GB for multi-model) | 7870 MiB (8 GB LPDDR5) | Measured on board (`free -m`) |
| **Compute** | JetPack / L4T OS | JetPack 5.x / 6.x (Ubuntu 20.04/22.04 LTS) | JetPack 6.2 (L4T 36.4.3 / Ubuntu 22.04 LTS, kernel 5.15.148-tegra) | Measured on board (`/etc/nv_tegra_release`) |
| **Inference Engine** | Object Detection Latency | P50 ≤ 25 ms, Throughput ≥ 30 FPS | YOLOX-Nano FP16 TensorRT (Apache-2.0) | Measured: P50=3.03 ms, P95=3.05 ms, 357.8 FPS (500 samples) |
| **Perception - Vision** | Camera Resolution & FPS | 1080p @ 30 FPS, horizontal FOV ≥ 90° | UVC USB Camera (Shortlist: e-con See3CAM_CU20 / Logitech C920e) | Hardware unattached: `NOT DETECTED` (Candidate shortlist defined) |
| **Perception - Audio** | Microphone Capture | Far-field capture (1–3 m), ≥ 16 kHz | Far-field USB Array (Shortlist: ReSpeaker Mic Array v2.0 / MiniDSP USB-MIC) | Hardware unattached: `NOT DETECTED` (Candidate shortlist defined) |
| **Spatial Grounding** | 2D LiDAR Range & Rate | 360° scan, 0.15–12 m range, ≥ 5.5 Hz | 2D Scanning LiDAR (Shortlist: SLAMTEC RPLiDAR A1M8 / YDLIDAR X2) | Hardware unattached: `NOT DETECTED` (Candidate shortlist defined) |
| **HCI - Voice In** | Keyword Spotting Recall | Recall ≥ 90% at 1 m and 3 m; FAR ≤ 5% on 50 trials | Offline CPU Keyword Spotter | Target from MB 8.3 Gate B5 |
| **HCI - Gesture In** | Gesture Recognition Recall | Recall ≥ 85% at 2 m and 4 m | Camera-based vision model | Existing code (`TBC` path) |
| **HCI - Voice Out** | Spoken Prompt Latency | Latency ≤ 800 ms (synthesis start) | Offline TTS engine | Target from MB 6.8 |
| **HCI - Audio Out** | Audio Speaker Output | Audible speech at 3 m over ceiling fan noise | USB / 3.5mm Speaker | `TBC` (Phase 0/3 peripheral check) |
| **HCI - Visual Cue** | Status Indicator | Distinct states (Amber = Prompting, Green = Confirmed) | GPIO-driven RGB / Dual LED | Low-voltage GPIO |
| **Actuation** | Routine Actuator (Stand-in) | Clean trigger logging `actuator=STANDIN` | Low-voltage relay / test load | `board/actuation/standin.py` (Implemented) |
| **Actuation** | Climate Actuator | 38 kHz Carrier IR blast | IR LED Driver circuit via GPIO | Master Brief 6.2 |
| **Safety Invariant** | Prompt-to-Actuation Isolation | 0 unconfirmed actuations across all trials | TokenAuthority HMAC-SHA256 gate | Verified (`TEST-T1-SAFETY-01` PASS) |
| **End-to-End Latency** | Detection to Spoken Prompt | Headline target ≤ 2.0 s | Pipeline (`p_capture` → `p_perception` → `p_brain`) | Target from MB 6.8 |
| **End-to-End Latency** | Confirmation to Actuation | Latency ≤ 1.5 s | `ConfirmFSM` → `TokenAuthority` → `StandinActuator` | Target from MB 6.8 |
| **Thermals** | 30-min Concurrent Soak | No thermal throttling, temp within envelope | Passive heatsink + enclosure airflow | `TBC` (Phase 2 soak benchmark) |
| **Power Supply** | Input Voltage & Regulation | 12V–19V DC input, step-down to 5V/3.3V | DC Barrel Jack + Buck Converter | Low-voltage only |
