# Phase 2 Report — Board Benchmark Baseline

**Date/time (real):** Thu Oct 15 04:16:19 UTC 2026
**Executed by:** Single Agent (Verification Fix Pass)
**Machine used:** NVIDIA Jetson Orin Nano Developer Kit Super (`10.11.58.31`, user `orin`)

---

## 1. Objective (from phase prompt)
Measure — do not guess — what the board can sustain. This number determines whether the architecture holds.

---

> [!WARNING]
> ### Licence decision pending
> The benchmark model used on the board is **YOLOv8n** via `/home/orin/ros2_ws/yolov8n.engine` (Ultralytics, AGPL-3.0). Per Kickoff A5 and Standing Rules §10, AGPL code is forbidden unless specifically permitted by the human. This benchmark model is strictly a **stand-in**, not the project's selected detector, until the human makes a formal licensing decision. No weight (`.pt`), model (`.onnx`), or engine (`.engine`/`.trt`) files have been committed to git.

---

## 2. Power Mode and Clocks
- **Power Mode (`nvpmodel -q`):** `25W_PERFORMANCE_SAFE` (Mode ID: 5)
- **Clock state captured immediately following benchmark run (`sudo jetson_clocks --show`):**
```
SOC family:tegra234  Machine:NVIDIA Jetson Orin Nano Engineering Reference Developer Kit Super
Online CPUs: 0-5
cpu0:  Online=1 Governor=schedutil MinFreq=729600 MaxFreq=1497600 CurrentFreq=1344000 IdleStates: WFI=1 c7=1 
cpu1:  Online=1 Governor=schedutil MinFreq=729600 MaxFreq=1497600 CurrentFreq=1344000 IdleStates: WFI=1 c7=1 
cpu2:  Online=1 Governor=schedutil MinFreq=729600 MaxFreq=1497600 CurrentFreq=1344000 IdleStates: WFI=1 c7=1 
cpu3:  Online=1 Governor=schedutil MinFreq=729600 MaxFreq=1497600 CurrentFreq=1267200 IdleStates: WFI=1 c7=1 
cpu4:  Online=1 Governor=schedutil MinFreq=729600 MaxFreq=1497600 CurrentFreq=729600 IdleStates: WFI=1 c7=1 
cpu5:  Online=1 Governor=schedutil MinFreq=729600 MaxFreq=1497600 CurrentFreq=883200 IdleStates: WFI=1 c7=1 
GPU MinFreq=306000000 MaxFreq=918000000 CurrentFreq=306000000
Active GPU TPCs: 4
EMC MinFreq=204000000 MaxFreq=2133000000 CurrentFreq=2133000000 FreqOverride=0
FAN Dynamic Speed Control=nvfancontrol hwmon0_pwm1=70
NV Power Mode: 25W_PERFORMANCE_SAFE
```

---

## 3. Scope of Benchmarks Run vs Not Run (Master Brief §8.3 Alignment)
Per Master Brief §8.3 definitions:
- **B1 (Isolated Latency):** **PARTIALLY RUN.** Measured standalone TensorRT engine latency for the hazard detector stand-in (`yolov8n.engine`).
  - Person detector B1: **NOT RUN** (model weights not yet selected/deployed).
  - Face embedding B1: **NOT RUN** (model weights not yet selected/deployed).
  - Gesture recognizer B1: **NOT RUN** (isolated pipeline benchmark not yet executed).
- **B2 (Concurrent Soak):** **NOT RUN** (requires all three vision/gesture pipelines deployed simultaneously).
- **B3 (End-to-End Latency: Detection to Spoken Prompt):** **NOT RUN** (requires full sensor-to-audio integration).
- **B4 (Thermal Stability over 60 Minutes):** **NOT RUN** (60-minute continuous soak test not performed).
- **B5 (Memory Footprint / Free RAM Headroom):** **NOT RUN** (only idle vs short-load sysfs thermals logged).
- **B6 (Power Consumption under Peak Load):** **NOT RUN**.
- **B7 (24-Hour Reliability Soak):** **NOT RUN**.

---

## 4. Measurement Methodology and Limitations
- **Engine-Only Latency:** Latencies reported below represent **pure TensorRT engine execution time** (`trtexec`). They do **not** include image acquisition/capture, camera frame decode, image resizing/normalization preprocessing, or NMS / bounding box parsing postprocessing.
- **Input Dimensions Used:** Fixed synthetic tensor input of `1x3x640x640` FP16.
- **Throughput Notice:** Throughput (`212.04 FPS`) was obtained via asynchronous multi-buffer pipeline execution in `trtexec`; it must **not** be quoted as end-to-end single-frame processing latency.
- **Quality Gates:** The "$\le 30.0\text{ ms}$" threshold evaluated in the harness is an **internal project target** configured in `config/bench_gates.yaml`; Master Brief §8.3 does not specify a numerical gate for B1.

---

## 5. Raw Measurement Results
- **Evidence JSON File:** `bench/results_20261015_041619.json`
- **Workload:** YOLOv8n TensorRT FP16 engine (500 iterations). Total execution duration: **2.87 seconds**.
- **Latency Distribution (Engine-Only):**
  - Min Latency: 5.16 ms
  - Mean Latency: 5.43 ms
  - Median (P50) Latency: 5.43 ms
  - 95th Percentile (P95) Latency: **5.51 ms**
  - 99th Percentile (P99) Latency: **5.60 ms**
  - Max Latency: 5.91 ms
  - GPU Compute Time (Mean): 4.71 ms
  - Host-to-Device (H2D) Transfer: 0.41 ms
  - Device-to-Host (D2H) Transfer: 0.31 ms

---

## 6. Short-Load Temperature Rise over 14.3 Seconds
*(Renamed from "sustained load" — total load consisted of five 200-iteration bursts totaling ~1,000 inferences over 14.3 seconds of execution time)*:
- Initial Idle Temperatures:
  - CPU: 49.09 °C
  - GPU: 49.75 °C
  - SOC: 49.03 °C
- Temperature Rise under Short Burst Load:
  - Peak GPU Temperature Recorded: **52.09 °C** (a rise of +2.34 °C over idle)
  - Headroom below nominal 85.0 °C threshold: **32.91 °C**
- Clock Throttling: None observed during this short burst.
- Note on Fan: Developer kit dynamic fan control (`nvfancontrol`) was active with PWM duty cycle reaching 70.

---

## 7. Honest Status
- [ ] Fully complete and verified
- [x] **Partially complete** — exactly what remains:
  1. Human decision on detector licence (replacing AGPL YOLOv8n stand-in with Apache-2.0 or permissively licensed model such as YOLOX).
  2. B1 benchmarks for person detector, face embedding, and gesture recognizer.
  3. B2 concurrent soak test (30 minutes).
  4. B4 60-minute thermal stability test.
  5. B5 memory footprint and B6 power logging under real full load.
- [ ] Blocked

---

## 8. STOP Gate
Pausing at STOP gate for human review and detector licence decision.
