# SAHAY — Stage 2 Honest Status & Boundary Disclosures

**Date:** 2026-10-23  
**Application ID:** VK26-AU-HCI-0095  
**Governing Standard:** Standing Rules §1 (Zero Fabrication, Explicit Disclosure of Gaps)

---

## 1. Verified & Measurable Facts (Finished & Proven)
1. **NVIDIA Jetson Orin Nano Developer Kit (8GB):**
   - Host key verified, NTP synchronized, IP `10.11.58.25`.
   - OS: Linux 5.15.199-tegra aarch64 / JetPack 6.2 (L4T R36.5.2). Total kernel memory: 7607 MiB.
   - Thermal soak under continuous GPU compute: **48.5 °C** peak (stabilized by active fan, 0 throttling).
2. **GPU Object Detection Throughput Baseline (B1 Benchmark):**
   - Official permissively licensed (Apache-2.0) YOLOX-Nano ONNX exported to TensorRT 10.3.0 FP16 engine (`yolox_nano_fp16.engine`).
   - Mean Latency: **3.03 ms**, P95: **3.05 ms**, P99: **3.08 ms**, Throughput: **358.08 FPS**.
   - Model Class Set: **COCO 80-classes** (validates GPU inference throughput budget; custom liquid spill fine-tuning is scheduled for Month 2 per Master Brief Chapter 9).
3. **Physical Peripheral Ingest:**
   - Physical UVC Camera: Full HD $1920\times 1080$ capture verified on `/dev/video0` at **29.64 FPS** (33.73 ms frame latency).
   - Physical USB Microphone: 48 kHz stereo audio captured from HiCamera USB mic to `evidence/captures/test_mic.wav` (-59.8 dBFS RMS).
4. **HCI Interaction Engine Latencies (Board Probed):**
   - Google MediaPipe Gesture Recognizer CPU inference on live camera frames: **45.4 ms**.
   - PocketSphinx 5.1.1 acoustic keyword decoding initialized on ARM64 Linux.
   - pyttsx3 offline speech synthesis start latency: **10.23 ms** (`demo_prompt.wav`).
5. **Software Safety Invariant Architecture (38/38 Unit Tests Passing on Host & Jetson):**
   - 4-role multiprocessing process manager (`board/runtime/process_manager.py`) with 2.0s heartbeats and 6.0s watchdog to `SAFE-IDLE`.
   - HMAC-SHA256 TokenAuthority enforcing 0 unconfirmed actuations (`TEST-T1-SAFETY-01`, `TEST-AUTHZ-05`).
   - Pure NumPy DLT planar homography and point-in-polygon zone exclusions (`TEST-EXCLUSION-09`).
   - 8 adversarial code mutations caught and rejected by pytest in an isolated worktree.
6. **Hardware EDA & Mechanical CAD:**
   - KiCad schematic (`sahay.kicad_sch` / `sahay.kicad_pro`) passes `kicad-cli sch erc` with **0 Errors, 0 Warnings** (strictly low-voltage DC < 12V, mains isolated).
   - Parametric CadQuery split-architecture models exported as native STEP files: `cad/sahay_head.step` (60x48x70mm wall pod, 28° tilt), `cad/sahay_base.step` (135x115x52mm floor console), `cad/sahay_lidar_stand.step`.

---

## 2. Explicit Gaps & Unconnected Peripherals (Honest Disclosures)

| Item | Actual State | Stage 2 Documentation Status | Milestone to Resolve |
|---|---|---|---|
| **Spill Detector Weights** | No spill detector exists yet. Model is stock COCO YOLOX-Nano. Real spill data not collected. | Clearly disclosed in `reports/PARALLEL-RUN-REPORT.md` and Slide 16. No fake spill bounding boxes shown. | **Month 2 (Nov 2026):** Execute Master Brief Ch 9 collection protocol across 4 floor surfaces. |
| **Physical LiDAR** | Not connected. LiDAR serial driver written (`tools/bringup/check_lidar.py`), but hardware unattached. | Labelled **NOT CONNECTED / PROVISIONAL** in BOM and targets. Stand is a 1-time commissioning tool only. | **Month 2 (Dec 2026):** 1-time room polygon boundary scan during physical installation. |
| **External Speaker & LED** | Not connected to Jetson 40-pin header. | Drivers verified via in-memory hardware abstractions (`board/hardware/fakes.py`). Labelled **PROVISIONAL**. | **Month 1 (Nov 2026):** Solder daughterboard with 2N2222 IR driver and indicator LEDs. |
| **Stand-in Actuator Relay** | Not connected. | Relay driver logic verified with TokenAuthority gate. Hardware labelled **STAND-IN TEST LOAD**. | **Month 1 (Nov 2026):** Wire SRD-05VDC low-voltage test relay to GPIO pin 22. |
| **B2, B3, B6, B7 Benchmarks** | Not run. Only B1 (isolated latency: 3.03 ms) and 10s sysfs load sample run. | Labelled **NOT MEASURED / SCHEDULED FOR SPRINT 2** in `config/bench_gates.yaml`. | **Month 3 (Jan 2027):** 30-min concurrent multi-model soak when all models are integrated. |
| **Zone Grounding Calibration** | Tested only on synthetic 8-point coordinates. | Homography DLT algorithm mathematically verified on 4 held-out synthetic points; real floor camera homography uncalibrated. | **Month 2 (Dec 2026):** Place 8 physical ground markers on room floor for pixel-to-meter calibration. |

---

## 3. Human Laboratory Deliverables (Your Action Items)
Per Vishwakarma Stage 2 instructions, these authentic human items must be supplied by the team members:
1. **Lab Photos with Institutional ID Badges:** Team members wearing visible ID cards at the lab workbench.
2. **Mentor Review Photo:** Screenshot or photo of review session with faculty advisor.
3. **Native Desktop Screenshots:**
   - Desktop KiCad window showing `hardware/sahay.kicad_sch` with ERC dialog box (0 errors).
   - Desktop 3D CAD viewer showing `cad/sahay_head.step`.
4. **BOM Retail Pricing:** Populate unit costs in `hardware/BOM.csv` from local Indian electronics suppliers (Robu.in / Silverline).

