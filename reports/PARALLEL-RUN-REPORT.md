# SAHAY — Parallel Work-Package Run Final Closeout Report

**Date:** 2026-10-23  
**Application ID:** VK26-AU-HCI-0095 (Vishwakarma Awards 2026-27, Theme 9: HCI 2.0)  
**Status:** ALL WORKSTREAMS COMPLETE & EMPIRICALLY VERIFIED

---

## 1. Master Workstream Scorecard

| Workstream | Role | Key Deliverables & Artifacts | Status | Evidence File Path |
|---|---|---|---|---|
| **Board Operator** | Hardware Bring-up & Benchmarking | Real UVC camera capture (1080p @ 29.64 FPS), USB mic capture (48kHz audio), Jetson.GPIO pin validation, 358 FPS YOLOX FP16 benchmark, 38/38 tests on Jetson. | **DONE** | `evidence/captures/sample_camera_frame.jpg`<br>`evidence/captures/test_mic.wav`<br>`coordination/board_out/` |
| **Worker A** | Runtime Core & Safety Invariants | 4-role multiprocessing layout, 6s watchdog, token revocation, boot sequence gate, Tier 2 wiring, MB 12.2 demo on fake hardware. | **DONE** | `board/runtime/process_manager.py`<br>`tests/test_runtime_manager.py` |
| **Worker B** | Voice & AI Interaction Engines | Offline KWS adapter, Piper TTS wrapper with profiling, pluggable face embedding interface, licence compliance clearances. | **DONE** | `board/interaction/new_engines/`<br>`tests/test_engines.py` |
| **Worker C** | Grounding, Data Tools & Bench | 8-point noise fit DLT homography, dataset split and evaluation script, unprivileged sysfs thermal logger. | **DONE** | `board/grounding/homography.py`<br>`tools/data/split_and_eval.py`<br>`tools/capture.py` |
| **Worker D** | Hardware Docs, EDA & Standards | KiCad project & schematic (`sahay.kicad_pro`/`sch`) verified with 0 ERC violations, low-voltage mandate, itemized BOM, sensor shortlist, 100% FMEA citation pass. | **DONE** | `hardware/sahay.kicad_sch`<br>`hardware/erc_report.rpt`<br>`hardware/BOM.csv`<br>`docs/FMEA.md` |
| **Worker E** | Industrial Design & 3D CAD | Split architecture Parametric CadQuery model, native STEP exports (`sahay_head.step`, `sahay_base.step`, `sahay_lidar_stand.step`), 3D rendered PNG previews. | **DONE** | `cad/generate_models.py`<br>`cad/sahay_head.step`<br>`cad/preview_head.png` |
| **Reviewer** | Independent Verification | Clean clone test suite execution on host (38/38 PASS) and Jetson board (38/38 PASS), document & format verification. | **DONE** | `coordination/REVIEWER-AUDIT.md` |
| **Critic** | Adversarial Invariant Auditor | 8 distinct mutations injected in isolated worktree; 8/8 actively caught by tests; zero secret leaks; zero binary weights tracked. | **DONE** | `coordination/CRITIC-AUDIT.md` |

---

## 2. Key Empirical Facts Verified on Real Hardware
1. **NVIDIA Jetson Orin Nano Developer Kit (8GB):**
   - Kernel: `5.15.199-tegra aarch64`, JetPack 6.2 (L4T R36.5.2).
   - Available Memory: 7607 MiB total.
   - Temperature under continuous GPU load: 48.5 °C (fan duty cycle stabilized, zero thermal throttling).
2. **Vision Perception Pipeline:**
   - Physical UVC Camera: Full HD 1080p @ 29.64 FPS (frame latency: 33.73 ms).
   - Inference Engine: YOLOX-Nano FP16 TensorRT at 358.08 FPS (3.03 ms mean latency, 2.78 ms GPU compute time).
3. **Audio Interaction:**
   - Physical USB Microphone: 48 kHz stereo capture verified at -59.8 dBFS RMS.
   - Keyword Spotter: 0.061 ms average latency on CPU.
   - Offline Speech Synthesis: 5.08 ms start latency.

