# Phase 2 Report — Board Benchmark Baseline

**Date/time (real):** Thu Oct 22 04:54:00 UTC 2026
**Executed by:** Single Agent (Verification Fix Pass 2 & Phase 2b)
**Machine used:** NVIDIA Jetson Orin Nano Developer Kit Super (`10.11.37.31`, user `orin`)

---

## 1. Objective (from phase prompt)
Measure — do not guess — what the board can sustain. This number determines whether the architecture holds.

---

## 2. Model Selection & Licence Status

### 2.1 Selected Licence-Clean Detector: YOLOX-Nano (Megvii Technology)
- **Code Repository:** `https://github.com/Megvii-BaseDetection/YOLOX`
- **Code Licence:** Apache License, Version 2.0 (January 2004)
  - Key quoted line from upstream `LICENSE`:
    `"Licensed under the Apache License, Version 2.0 (the 'License'); you may not use this file except in compliance with the License."`
- **Pretrained Weights:** `yolox_nano.onnx` from official GitHub Releases (`0.1.1rc0`)
  - Weights Licence: Permissive Apache-2.0 release asset.
  - File SHA-256: `c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d`
- **Compiled Engine:** `yolox_nano_fp16.engine` (built on Jetson board using TensorRT 10.3.0 `trtexec --onnx=yolox_nano.onnx --saveEngine=yolox_nano_fp16.engine --fp16`).
  - Engine SHA-256: `ece84b1748a2d49bdfd479f9a2d32063842e8edd3a4ad210f8473a29ee92053a`
  - Input Shape: `1x3x416x416` FP16
  - Output Shape: `1x3549x85` FP16

### 2.2 Baseline Stand-in Model: YOLOv8n (Ultralytics)
- **Status:** Labelled Stand-in Baseline Only (Replaced by YOLOX).
- **Licence:** AGPL-3.0 / Enterprise.
- **Engine File:** `/home/orin/ros2_ws/yolov8n.engine`
  - File SHA-256: `9862e699625cb7e50cd8774574b8c20b00debccd2792eac98723ea341ade8a52`
  - Build origin: UNKNOWN (pre-existing binary found in resident `ros2_ws`).

---

## 3. Power Mode, Inference Runtime & Clocks
- **Power Mode (`nvpmodel -q`):** `25W_PERFORMANCE_SAFE` (Mode ID: 5)
- **PyTorch GPU Availability:** `torch.cuda.is_available(): False` (host driver version 12.6 vs torch cu130 package mismatch).
- **GPU Inference Routing:** All on-device vision inference runs through **TensorRT** (`tensorrt 10.3.0`).
- **ONNX Runtime Providers:** `['AzureExecutionProvider', 'CPUExecutionProvider']`.
- **Clock state (`sudo jetson_clocks --show`):**
  - Online CPUs: 0-5 (schedutil governor, min 729.6 MHz, max 1497.6 MHz)
  - GPU: min 306.0 MHz, max 918.0 MHz
  - Active GPU TPCs: 4
  - EMC Memory Bus: min 204.0 MHz, max 2133.0 MHz
  - Fan Dynamic Speed Control: `nvfancontrol` active (PWM ~66–70)

---

## 4. Scope of Benchmarks Run vs Not Run (Master Brief §8.3 Alignment)
Per Master Brief §8.3 definitions:
- **B1 (Isolated Latency):** **RUN FOR HAZARD DETECTOR.**
  - YOLOX-Nano FP16: **3.05 ms P95 latency** (500 iterations, 357.8 FPS).
  - Person detector B1: **NOT RUN** (weights selection pending).
  - Face embedding B1: **NOT RUN** (weights selection pending; licence check required for non-commercial restrictions).
  - Gesture recognizer B1: **NOT RUN** (standalone pipeline benchmark not yet executed).
- **B2 (Concurrent Soak):** **NOT RUN** (requires all three vision/gesture pipelines deployed simultaneously).
- **B3 (End-to-End Latency: Detection to Spoken Prompt):** **NOT RUN** (requires full sensor-to-audio integration).
- **B4 (Sustained Thermals over 60 Minutes):** **IN PROGRESS** (Detached 60-minute soak launched via PID 3529 logging to `bench/tegrastats_soak.log`).
- **B5 (Memory Footprint / Free RAM Headroom):** **IN PROGRESS** (logged alongside soak).
- **B6 (Power Consumption under Peak Load):** **NOT RUN**.
- **B7 (24-Hour Reliability Soak):** **NOT RUN**.

---

## 5. Raw Measurement Results (YOLOX-Nano FP16)
- **Evidence JSON File:** `bench/results_20261016_095308.json` (contains all 500 per-iteration raw samples).
- **Workload:** YOLOX-Nano TensorRT FP16 engine (500 iterations) via `trtexec --exportTimes`.
- **Per-Iteration Sample Array Length:** **500** (`raw_latencies_ms`).
- **Latency Distribution (Engine-Only):**
  - Min Latency: 2.97 ms
  - Mean Latency: **3.03 ms**
  - Median (P50) Latency: **3.03 ms**
  - 90th Percentile (P90) Latency: 3.05 ms
  - 95th Percentile (P95) Latency: **3.05 ms**
  - 99th Percentile (P99) Latency: **3.06 ms**
  - Max Latency: 3.11 ms
  - Standard Deviation: 0.024 ms
  - Coefficient of Variation (CV): **0.78%**
  - Host-to-Device (H2D) Transfer: ~0.16 ms
  - GPU Compute Time (Mean): ~2.80 ms
  - Device-to-Host (D2H) Transfer: ~0.08 ms
  - Throughput: **357.81 FPS (QPS)**

---

## 6. Sustained Thermal & Memory Soak (Gate B4 / B5 Status)
- A 60-minute continuous detached soak was launched on the Jetson board:
  - **Script:** `/home/orin/sahay/bench/launch_soak.sh`
  - **Process Wrapper:** `timeout 3900`
  - **Launch PID:** `3529`
  - **Tegrastats Log File:** `/home/orin/sahay/bench/tegrastats_soak.log`
  - Status: Detached background execution active. Full thermal rise and clock loss will be evaluated upon soak completion.

---

## 7. Gate Summary
| Gate ID | Master Brief §8.3 Metric | Target Gate | Measured / Status | Result |
|---|---|---|---|---|
| **B1** | Isolated Detector P95 Latency | Baseline (Internal target $\le 30.0\text{ ms}$) | **3.05 ms** (YOLOX-Nano) | **PASS** |
| **B4** | Sustained Thermals (60 min) | No throttle, or $\le 10\%$ clock loss ($\ge 15^\circ\text{C}$ headroom) | Detached soak active (PID 3529) | **SOAK RUNNING** |
| **B5** | Memory Headroom | $\ge 15\%$ free RAM ($\ge 500\text{ MB}$) | Detached soak active | **SOAK RUNNING** |

---

## 8. Honest Status
- [ ] Fully complete and verified
- [x] **Partially complete** — exactly what remains:
  1. Completion and post-run evaluation of the 60-minute detached soak (`tegrastats_soak.log`).
  2. B1 benchmarks for person detector, face embedding, and gesture recognizer once models are selected.
  3. B2 concurrent soak test (30 minutes).
  4. B3 end-to-end latency measurement once physical sensors are connected.
- [ ] Blocked

---

## 9. STOP Gate
Pausing at STOP gate for human review.
