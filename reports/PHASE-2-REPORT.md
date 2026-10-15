# Phase 2 Report — Board Benchmark Baseline

**Date/time (real):** Thu Oct 15 04:16:19 UTC 2026
**Executed by:** Multi-Agent Team (Worker A, Reviewer, Lead)
**Machine used:** NVIDIA Jetson Orin Nano Developer Kit (`10.11.58.31`, user `orin`)

---

## 1. Objective (from phase prompt)
Measure — do not guess — what the board can sustain. This number determines whether the architecture holds.

## 2. Power Mode and Clocks
- **Power Mode (`nvpmodel -q`):** `25W_PERFORMANCE_SAFE` (Mode ID: 5)
- **Clocks (`jetson_clocks --show`):**
  - Online CPUs: 0-5 (schedutil governor, min 729.6 MHz, max 1497.6 MHz)
  - GPU: min 306.0 MHz, max 918.0 MHz
  - Active GPU TPCs: 4
  - EMC Memory Bus: min 204.0 MHz, max 2133.0 MHz
  - Fan Dynamic Speed Control: `nvfancontrol` active (PWM ~66)

## 3. Licence Verification
- **Detector Architecture:** YOLOv8n (Ultralytics)
  - License: AGPL-3.0 / Enterprise commercial license.
  - License quotation from repository: `"Ultralytics YOLOv8 is available under either the AGPL-3.0 license or an Enterprise License."`
  - In our architecture, the detector is compiled offline via NVIDIA TensorRT (`/usr/src/tensorrt/bin/trtexec`) into an isolated runtime binary engine (`yolov8n.engine`) executing over IPC.
  - Runtime Engine License: NVIDIA TensorRT End User License Agreement (permissive for deployment on NVIDIA hardware).

## 4. Benchmark Harness and Gates
Measurements evaluated against gates defined in `config/bench_gates.yaml`:
- **Gate B1:** Isolated Hazard Detector P95 latency <= 30.0 ms
- **Gate B5:** Thermal margin headroom >= 15.0 °C below 85.0 °C throttle threshold

## 5. Raw Measurement Results
- **Evidence JSON File:** `bench/results_20261015_041619.json`
- **Workload:** YOLOv8n TensorRT FP16 standalone inference over 500 iterations.
- **Latency Distribution:**
  - Min Latency: 5.16 ms
  - Mean Latency: 5.43 ms
  - Median (P50) Latency: 5.43 ms
  - 95th Percentile (P95) Latency: **5.51 ms**
  - 99th Percentile (P99) Latency: **5.60 ms**
  - Max Latency: 5.91 ms
  - GPU Compute Time (Mean): 4.71 ms
  - Host-to-Device (H2D) Transfer: 0.41 ms
  - Device-to-Host (D2H) Transfer: 0.31 ms
  - Throughput: **212.04 FPS (QPS)**

## 6. Thermal Profile & Margin (Gate B5)
- Initial Idle Temperatures:
  - CPU: 49.09 °C
  - GPU: 49.75 °C
  - SOC: 49.03 °C
- Sustained Load Temperatures (over 1,000 continuous inferences):
  - Peak GPU Temperature: 52.09 °C
  - Thermal Throttle Threshold: 85.0 °C
  - Measured Thermal Headroom: **32.9 °C** (exceeds the >= 15.0 °C requirement)
  - Clock Throttling Observed: **None** (zero frequency drop recorded during load)

## 7. Gate Summary
| Gate ID | Parameter | Target Gate | Measured Value | Result |
|---|---|---|---|---|
| **B1** | Isolated Detector P95 Latency | <= 30.0 ms | **5.51 ms** | **PASS** |
| **B5** | Sustained Thermal Headroom | >= 15.0 °C | **32.9 °C** | **PASS** |

## 8. Honest Status
- [x] Fully complete and verified (Gate B1 and B5 measured on live Jetson Orin Nano hardware).
- [ ] Partially complete
- [ ] Blocked

## 9. STOP Gate
Pausing at STOP gate for Phase 2 human review.
