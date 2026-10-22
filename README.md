# SAHAY (सहाय) — Spatial Ambient Room Assistant for Elder Care

> **Vishwakarma Awards 2026-27 — Theme 9: HCI 2.0 (Application ID: `VK26-AU-HCI-0095`)**  
> *Fixed, Retrofit On-Device Spatial Room Assistant for Older and Low-Vision Adults.*

---

## 1. Project Overview

**SAHAY** is an edge-native, privacy-first ambient room assistant designed specifically for older adults and individuals with low vision living independently. Unlike wearable devices that require charging, active donning, or manual interaction, SAHAY retrofits onto existing living spaces using a fixed-elevation multimodal sensor head and an isolated spatial perception pipeline.

### Core Capabilities
- **On-Device Vision & Hazard Detection:** Real-time localization of floor hazards (water/liquid spills, obstacles) via TensorRT-accelerated lightweight object detection (YOLOX-Nano FP16, **3.03 ms / 357.8 FPS** on Jetson Orin Nano).
- **Spatial Grounding & Zone Awareness:** Planar homography mapping camera pixel coordinates directly to real-world floor space, enforcing safety exclusions (e.g., private bedroom/bathroom zones).
- **Multimodal Confirmation Loop (Tier 1 HCI):** Spoken prompt synthesis paired with dual-modality confirmation (low-latency offline keyword spotting or intuitive hand gestures) before any physical actuation.
- **Architectural Safety Isolation:** Structural cryptographic token gate (**HMAC-SHA256 Token Authority**). *Perception never talks directly to actuation.* All physical actions must be authorized by the policy engine and validated by single-use token.
- **Fail-Safe Runtime:** 4-role process architecture (`capture`, `perception`, `brain`, `actuation`) with 2.0 s heartbeats, 6.0 s hardware watchdog fallback to `SAFE-IDLE`, and instant token revocation on safety fault.

---

## 2. System Architecture

```
                          +------------------------+
                          |   Multimodal Sensors   |
                          |  (Camera, Mic, LiDAR)  |
                          +-----------+------------+
                                      |
                                      v
                          +------------------------+
                          |      p_perception      |
                          | (YOLOX FP16 / Homog.)  |
                          +-----------+------------+
                                      |
                           LocatedEvent (Schemas)
                                      |
                                      v
     +------------------------------------------------------------------+
     |                             p_brain                              |
     |                                                                  |
     |   +-------------------+              +-----------------------+   |
     |   |   Policy Engine   | -----------> | Tier 1 Confirm FSM    |   |
     |   | (Pure Evaluation) |  ActionPlan  | (Voice / Gesture In)  |   |
     |   +-------------------+              +-----------+-----------+   |
     |                                                  |               |
     |                                                  v               |
     |                                      +-----------------------+   |
     |                                      |    Token Authority    |   |
     |                                      |   (HMAC-SHA256 Mint)  |   |
     |                                      +-----------+-----------+   |
     +--------------------------------------------------|---------------+
                                                        | AuthToken
                                                        v
                                            +-----------------------+
                                            |      p_actuation      |
                                            | (Verify Token & Fire) |
                                            +-----------+-----------+
                                                        |
                                                        v
                                            +-----------------------+
                                            | Stand-in Test Load /  |
                                            |  Isolated IR Emitter  |
                                            +-----------------------+
```

---

## 3. Hardware Specifications & Benchmark Evidence

All compute and inference benchmarks were evaluated on a live NVIDIA Jetson Orin Nano Developer Kit:

| Subsystem | Specification / Measured Metric | Status |
|---|---|---|
| **Compute Carrier & Module** | NVIDIA Jetson Orin Nano Developer Kit (8GB LPDDR5) | Measured on board (`/proc/device-tree/model`) |
| **System Memory** | 7870 MiB available to kernel | Measured on board (`free -m`) |
| **Operating System** | JetPack 6.2 (L4T 36.4.3 / Ubuntu 22.04 LTS, kernel 5.15.148-tegra) | Measured on board (`/etc/nv_tegra_release`) |
| **Object Detector** | YOLOX-Nano (Apache-2.0, ONNX export to TensorRT FP16) | Measured (`bench/results_20261016_095308.json`) |
| **Inference Latency (Mean)** | **3.03 ms** (CV: 0.78% across 500 iterations) | Measured on board via TensorRT |
| **Inference Latency (P95 / P99)** | **3.05 ms / 3.06 ms** | Measured on board via TensorRT |
| **Detector Throughput** | **357.81 FPS** | Measured on board via TensorRT |
| **Thermal Behavior** | Peak Temp: 48.5 °C (15W power profile, active fan cooling) | Measured on board |
| **Electrical Interface** | Strictly Low-Voltage DC (< 12V DC). Mains isolated. | Verified in `hardware/wiring_notes.md` |

---

## 4. Repository Structure

```
├── bench/                  # TensorRT benchmark harness, results JSON, and soak logs
├── board/
│   ├── actuation/          # HMAC-SHA256 token authority and stand-in actuator
│   ├── audit/              # Append-only JSONL audit logger with fsync
│   ├── grounding/          # Pure NumPy DLT planar homography and spatial zone math
│   ├── hardware/           # Hardware sensor/actuator interfaces and fake test drivers
│   ├── interaction/        # Tier 1 confirmation FSM and offline audio/gesture adapters
│   │   └── new_engines/    # Offline KWS, Piper TTS wrapper, pluggable face embedding
│   ├── policy/             # Pure severity policy engine (decide() function)
│   └── runtime/            # 4-role process manager with watchdog and boot gate
├── cad/                    # Parametric OpenSCAD enclosure models and design brief
├── config/                 # YAML configuration (policy, zones, enrolled residents)
├── coordination/           # Architecture decision records (DECISIONS.md) & progress logs
├── docs/                   # FMEA safety table, standards compliance, and references
├── evidence/               # Target specifications, deck data JSON, and human verification checklist
├── hardware/               # KiCad schematic (sahay.kicad_sch), wiring notes, BOM.csv, and ERC report
├── reports/                # Verification reports across all milestones
├── tests/                  # Complete Pytest test suite (38 unit & invariant tests)
└── tools/                  # Data capture sidecars, split & evaluation tools, FMEA verifiers
```

---

## 5. Verification & Testing

The SAHAY codebase includes a rigorous test suite validating all safety invariants, state transitions, and mathematical models:

```bash
# Clone the repository
git clone https://github.com/Raja-sys77/sahay.git
cd sahay

# Run the complete test suite (38 passing tests)
pytest -v
```

### Key Invariant Tests
- `TEST-T1-SAFETY-01`: Exhaustive FSM path traversal proving no path reaches `ACTUATING` without passing through `CONFIRMED`.
- `TEST-T1-RACE-03`: Simultaneous voice and gesture inputs resolve to exactly one single-use actuation token.
- `TEST-AUTHZ-05`: Strict cryptographic rejection of forged, expired, mismatched, or replayed tokens.
- `TEST-CONFIG-07`: Configuration parser rejects malformed schemas, missing sections, and negative timeouts.
- `TEST-EXCLUSION-09`: Complete suppression of automated actions inside marked exclusion zones.

---

## 6. Safety & Licensing Compliance

- **Permissive Open-Source Base:** Core perception utilizes YOLOX (Apache-2.0); voice synthesis runtime utilizes Piper (MIT License); spatial homography uses pure NumPy.
- **FMEA Safety Audit:** All 16 failure modes in [`docs/FMEA.md`](docs/FMEA.md) are cross-referenced with automated test citations and verified via [`tools/check_fmea_citations.py`](tools/check_fmea_citations.py).
- **Zero Mains Voltage:** The physical hardware carrier operates strictly on low-voltage DC ($\le 12\text{V}$ DC). No mains AC voltage is connected to or switched by the carrier PCB.

---

## 7. Vishwakarma Awards Presentation Checklist

Refer to [`evidence/HUMAN-TODO.md`](evidence/HUMAN-TODO.md) for laboratory and presentation deliverables:
- Application ID: **`VK26-AU-HCI-0095`** (must be displayed on Slide 1).
- Institutional lab photos with visible student ID badges.
- Native KiCad EDA schematic session screenshots (`hardware/sahay.kicad_sch`).
- 3D CAD parametric sensor head session screenshots (`cad/sahay_sensor_head.scad`).
