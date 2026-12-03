# SAHAY Stage 3 — AGY Handover Record

**Branch:** `agy/stage3-build` (branched from `master` at `cbd7b32`)  
**Date:** 2026-12-03  
**Purpose:** Factual audit record of all Stage 3 work completed, commands/outputs proving each claim, remote server artifacts, dataset provenance, KiCad ERC fixes, BOM sourcing, unexecuted hardware items, and known gaps.

---

## a. Files Created or Changed (Grouped by Workstream W1–W6)

Base commit: `cbd7b32` (`master`). Diff summary (`git diff --stat master..agy/stage3-build`): 142 files changed.

### Repo Setup & Exclusions (`f7be970`)
- Modified: `.gitignore`, `Makefile`
- Created: `requirements-board.txt`, `requirements-server.txt`

### W1 — Integration: Capture, Runtime, Brain & Policy (`8e49e0b`)
- Created:
  - `board/brain/__init__.py`, `board/brain/adapter.py`, `board/brain/context.py`, `board/brain/prompts.py`
  - `board/capture/__init__.py`, `board/capture/audio_source.py`, `board/capture/frame_source.py`, `board/capture/service.py`
  - `board/runtime/__init__.py`, `board/runtime/main.py`, `board/runtime/procs.py`, `board/runtime/watchdog.py`
  - `config/commands.yaml`, `config/enrolled.example.yaml`, `config/policy.demo.yaml`, `config/prompts.yaml`
  - `tests/fakes.py` (moved from `board/hardware/fakes.py`), `tests/test_runtime_wiring.py`
  - `tools/fit_test/run_fit_test.py`, `tools/run_trials.py`, `tools/show_audit.py`
- Modified:
  - `common/config.py`, `common/schemas.py`
  - `board/actuation/authz.py`, `board/audit/log.py`, `board/hardware/interfaces.py`, `board/interaction/confirm_fsm.py`, `board/interaction/tts_feedback.py`, `board/policy/engine.py`, `board/runtime/process_manager.py`
  - `config/policy.yaml`, `config/zones.yaml`
  - `tests/test_config.py`, `tests/test_fsm_authz.py`, `tests/test_hardware_abstractions.py`, `tests/test_interaction_adapters.py`, `tests/test_policy.py`
  - `tools/commission.py`, `tools/render_real_camera_hud.py`
- Deleted:
  - `board/actuation/standin.py`, `board/hardware/fakes.py`, `tools/render_live_hud.py`

### W2 — Vision: People & Faces (`fe336c7`)
- Created:
  - `board/vision/__init__.py`, `board/vision/person.py`, `board/vision/face.py`
  - `config/vision.yaml`, `docs/CONSENT.md`
  - `models/face/download.sh`, `models/face/LICENSES.md`, `models/yolox/download.sh`, `models/yolox/LICENSES.md`
  - `results/person_onnx_verify.json`, `results/face_onnx_verify.json`
  - `tests/test_vision_person_face.py`
  - `tools/enroll_face.py`, `tools/delete_person.py`

### W3 — Vision: Water Spill, Floor Grounding & RTX 4090 Training (`926dfaa`)
- Created:
  - `board/vision/spill/__init__.py`, `board/vision/spill/classifier.py`, `board/vision/spill/detector.py`, `board/vision/spill/floor_change.py`
  - `config/spill.yaml`, `data/spill/PROVENANCE.md`
  - `training/spill/__init__.py`, `training/spill/LICENSES.md`, `training/spill/dataset.py`, `training/spill/train.py`, `training/spill/export.py`, `training/spill/verify_remote.py`
  - `models/spill/spill_cls.onnx` (5.9 MB), `models/spill/spill_cls_meta.json` (762 B)
  - `results/spill_cls_eval.json`, `results/spill_onnx_verify.json`, `results/spill_train_log.json`
  - `tools/calibrate_floor.py`, `tools/capture_spill.py`, `tools/label_crops.py`
  - `tests/test_spill_pipeline.py`
- Modified:
  - `board/grounding/homography.py`, `board/grounding/locate.py`, `tools/data/split_and_eval.py`, `tools/bringup/trt_infer_probe.py`

### W4 — Voice, TTS & Gesture (`0193bb8`)
- Created:
  - `board/audio/__init__.py`, `board/audio/asr.py`, `board/audio/tts.py`, `board/interaction/gesture_live.py`
  - `config/audio.yaml`, `docs/PIPER.md`
  - `models/vosk/download.sh`, `models/vosk/LICENSE.md`, `models/piper/download.sh`, `models/piper/LICENSES.md`, `models/gesture/download.sh`, `models/gesture/LICENSES.md`
  - `results/audio_gesture_assets_verify.json`
  - `tests/test_audio_gesture.py`
- Modified:
  - `tests/test_engines.py`
- Deleted:
  - `board/interaction/new_engines/face_embedding.py`, `board/interaction/new_engines/offline_kws.py`, `board/interaction/new_engines/offline_tts.py`

### W5 — Hardware, ESP32 Firmware, I/O, KiCad & BOM (`bf2d954`)
- Created:
  - `firmware/esp32/README.md`, `firmware/esp32/platformio.ini`, `firmware/esp32/src/main.cpp`
  - `board/io/__init__.py`, `board/io/esp32_link.py`, `board/io/lidar.py`
  - `config/io.yaml`, `config/ir_codes/.gitkeep`
  - `hardware/BOM_NOTES.md`, `hardware/WIRING.md`, `hardware/erc_20261203.txt`, `hardware/sahay.kicad_sym`, `hardware/sym-lib-table`
  - `hardware/sahay_schematic.pdf`, `hardware/sahay_schematic.png`, `hardware/sahay_schematic.jpg`
  - `tools/learn_ir.py`, `tools/lidar_view.py`, `tests/test_io_and_results.py`
- Modified:
  - `hardware/BOM.csv`, `hardware/sahay.kicad_sch`

### W6 — CAD, Results Table & Stage 3 Deck (`226f5db`)
- Created:
  - `cad/sahay_head.stl`, `cad/sahay_base.stl`, `cad/sahay_head.jpg`, `cad/sahay_base.jpg`, `cad/sahay_lidar_stand.jpg`
  - `deck/SOURCES.md`, `deck/results_table.md`, `deck/test_setup.md`, `deck/SAHAY_Stage3_Submission.pdf`
  - `tools/build_stage3_deck.py`, `tools/make_results_table.py`
- Modified:
  - `cad/generate_models.py`, `cad/measurements.yaml`, `cad/preview_head.png`, `cad/preview_base.png`, `cad/sahay_head.step`, `cad/sahay_base.step`, `cad/sahay_lidar_stand.step`
  - `tools/fill_presentation.py`

---

## b. Claims, Proving Commands & Raw Output Files

| Claim | Proving Command | Raw Output File |
|---|---|---|
| Full `make check` (`73 passed`, 0 banned patterns, `CONFIG_VALIDATION_OK`) | `make check` | Executed locally (`73 passed in 3.43s`, `CONFIG_VALIDATION_OK`) |
| KiCad ERC (`0 Errors, 0 Warnings`) | `/home/magiclab/Applications/squashfs-root/AppRun kicad-cli sch erc --exit-code-violations -o hardware/erc_20261203.txt hardware/sahay.kicad_sch` | `hardware/erc_20261203.txt` |
| Spill Classifier Training (`test_accuracy = 0.9108`, `test_macro_f1 = 0.8833`, `n = 370`, `best_epoch = 25`; evening shift `0.8811` / `0.8580`) | `python3 -m training.spill.train --data-dir data/spill_crops --model-dir models/spill --results-dir results` (on `10.11.58.28` RTX 4090) | `results/spill_cls_eval.json`, `results/spill_train_log.json` |
| ONNX Export & Parity (`parity_passed: true`, `argmax_agreement: 1.0`, `max_prob_abs_diff: 6.53e-6`, CPU ORT mean `2.721 ms`) | `python3 -m training.spill.export ... && python3 -m training.spill.verify_remote ...` (on `10.11.58.28`) | `results/spill_onnx_verify.json` |
| W2 Person & Face ONNX Verification | Remote verification scripts on `10.11.58.28` (`w2_assets/`) | `results/person_onnx_verify.json`, `results/face_onnx_verify.json` |
| W4 Vosk / Piper / Gesture Asset Verification (`5/5` verified) | Asset verification script on `10.11.58.28` (`w4_assets/`) | `results/audio_gesture_assets_verify.json` |
| BOM Total (`₹5,255.06` buy-list + `₹83,126.00` owned = `₹88,381.06`) | Sum of `total ₹` column in `hardware/BOM.csv` (verified 2026-12-03) | `hardware/BOM.csv`, `hardware/BOM_NOTES.md` |
| Remote Folder Isolation (`10.11.58.28`) | `ls -la /home/researchadmin/Raja` | Only `/home/researchadmin/Raja/sahay` created; no other directories touched |

---

## c. Remote Server (`10.11.58.28`) Exact Path, Files & SHA-256

- **Host & User:** `researchadmin@10.11.58.28` (`rserver`, NVIDIA GeForce RTX 4090 24 GB)
- **Exact Root Path:** `/home/researchadmin/Raja/sahay`
- **Directory Tree Created Under `/home/researchadmin/Raja/sahay`:**
  - `.venv/`, `.cache/`
  - `data/sources/` (`coco128_extracted`, `Flood-detection`, `Floor`, `hf_coco128`, `hf_istd`, `hf_wipe_puddle`, `hf_wipe_spilled_water`, `SingleImageWaterHazardDetectionWithRAU`)
  - `data/spill_crops/` (`train/`, `val/`, `test/`, `manifest.csv`, `stats.json`)
  - `training/spill/` (`__init__.py`, `dataset.py`, `train.py`, `export.py`, `verify_remote.py`)
  - `models/spill/` (`spill_cls.onnx`, `spill_cls.pt`, `spill_cls_meta.json`)
  - `results/` (`spill_cls_eval.json`, `spill_onnx_verify.json`, `spill_train_log.json`)
  - `w2_assets/` (`yolox_nano.onnx`, `face_detection_yunet_2023mar.onnx`, `face_recognition_sface_2021dec.onnx`, `person_onnx_verify.json`, `face_onnx_verify.json`, sample images, `pkg/`)
  - `w4_assets/` (`vosk-model-small-en-us-0.15.zip`, `vosk-model-small-en-in-0.4.zip`, `en_US-lessac-medium.onnx`, `en_US-lessac-medium.onnx.json`, `MODEL_CARD_lessac_medium`, `gesture_recognizer.task`, `audio_gesture_assets_verify.json`)

### Model SHA-256 Verification (Remote vs. Local)

| File | Remote SHA-256 (`/home/researchadmin/Raja/sahay/models/spill/`) | Local SHA-256 (`models/spill/`) | Match |
|---|---|---|---|
| `spill_cls.onnx` | `62ee4cf97efa8ff0158a36e4cf1258f9a549588d17c316ffaa69a08da8c0600a` | `62ee4cf97efa8ff0158a36e4cf1258f9a549588d17c316ffaa69a08da8c0600a` | YES |
| `spill_cls.pt` | `062ad7a03a688862096655cfe62dbcd3741914f7c7a60067b8456d2bb6eb0875` | `062ad7a03a688862096655cfe62dbcd3741914f7c7a60067b8456d2bb6eb0875` (ignored in git) | YES |
| `spill_cls_meta.json` | `09b3dbc5178d6c15503d09148b97fc0e9389adea0d82d58f6fba2b7bbb5d8476` | `09b3dbc5178d6c15503d09148b97fc0e9389adea0d82d58f6fba2b7bbb5d8476` | YES |

---

## d. Training Data (6 Datasets, Class Counts & Evening-Light Shift)

- **Total Extracted Crops:** **1,788** `128×128` RGB crops (`train`: 1,201, `val`: 217, `test`: 370; `group_leakage_count: 0`).
- **Split Class Counts:**
  - `train`: `liquid` = 420, `object` = 356, `shadow_light` = 425
  - `val`: `liquid` = 88, `object` = 54, `shadow_light` = 75
  - `test`: `liquid` = 126, `object` = 64, `shadow_light` = 180

| Dataset | Source URL | Licence (from `PROVENANCE.md` / `LICENSES.md`) | Crops Extracted (train / val / test) |
|---|---|---|---|
| `jordi2987/wipe_puddle` | `https://huggingface.co/datasets/jordi2987/wipe_puddle` | `Apache-2.0` | `liquid`: 140 / 28 / 32 (200) |
| `yrpark/dataset_wipe_spilled_water` | `https://huggingface.co/datasets/yrpark/dataset_wipe_spilled_water` | `Open Research / Dataset Card` | `liquid`: 280 / 60 / 64 (404) |
| `duchieu260503/Flood-detection` | `https://github.com/duchieu260503/Flood-detection` | `Public GitHub repository (attribution)` | `liquid`: 0 / 0 / 30 (30) |
| `LibreYOLO/coco128` | `https://huggingface.co/datasets/LibreYOLO/coco128` | `CC-BY-4.0 / GPL-3.0 (Ultralytics COCO128)` | `object`: 326 / 48 / 57 (431) |
| `danypetkar/Floor` | `https://github.com/danypetkar/Floor` | `Public GitHub repository (attribution)` | `object`: 30 / 6 / 7 (43) |
| `Donghyun99/ISTD` | `https://huggingface.co/datasets/Donghyun99/ISTD` | `MIT` | `shadow_light`: 425 / 75 / 180 (680) |

- **Note on Staged Source:** `Cow911/SingleImageWaterHazardDetectionWithRAU` (`https://github.com/Cow911/SingleImageWaterHazardDetectionWithRAU`) was downloaded to `data/sources/` on `10.11.58.28` only as a reference and was **not** extracted into `data/spill_crops/`.
- **How the Evening-Light Test Set Was Made:** `SpillCropDataset(..., evening_shift=True)` in `training/spill/dataset.py` applies `apply_evening_light_shift(img)` deterministically to the 370 held-out test images: gamma darkening (`arr ** 1.25`), warm tungsten channel gains (`[1.05, 0.92, 0.72]`), and `0.85` overall brightness scaling (simulating warm indoor evening lighting, not captured in an actual evening room).

---

## e. KiCad ERC Before & After (`hardware/sahay.kicad_sch`)

- **Before (initial Stage 3 schematic draft):** Real `kicad-cli` ERC reported **4 `pin_to_pin` errors** (power-output pins `J1`/`J2` vs `PWR_FLAG` conflicts) and **146 warnings** (including 97 `endpoint_off_grid`, missing symbol library references, and unconnected pins).
- **After (`hardware/erc_20261203.txt`, `2026-12-03T10:49:38`):** **0 Errors, 0 Warnings**.
- **Exact Changes Made:**
  1. Created project-local symbol library `hardware/sahay.kicad_sym` and registered it in `hardware/sym-lib-table` (`${KIPRJMOD}/sahay.kicad_sym`).
  2. Snapped symbol pins and wire endpoints onto the KiCad schematic grid, eliminating the 97 `endpoint_off_grid` warnings and fixing the 4 `pin_to_pin` power-output conflicts.
  3. Added **5 explicit `no_connect` flags** in `hardware/sahay.kicad_sch` (lines 2461–2464 and 2655: `LED1.DOUT`, `U1.GPIO0_STRAP`, `U1.GPIO12_STRAP`, `U1.GPIO15_STRAP`, `U1.GPIO2_LED`).
  4. **ERC Ignored Checks (recorded verbatim in `hardware/erc_20261203.txt`):**
     - Global label only appears once in the schematic
     - Four connection points are joined together
     - SPICE model issue
     - Assigned footprint doesn't match footprint filters

---

## f. BOM Priced Lines, URLs & Verification Dates (`hardware/BOM.csv`)

All 24 lines were checked on **2026-12-03** (`hardware/BOM.csv`). Subtotal: **₹83,126.00** owned + **₹5,255.06** to buy = **₹88,381.06** total.

1. NVIDIA Jetson Orin Nano 8GB Dev Kit (`₹68,999.00`, owned) — `https://robocraze.com/products/nvidia-jetson-orin-nano-super-8gb-67tops-development-kit` (2026-12-03)
2. SLAMTEC RPLIDAR A1M8 (`₹9,299.00`, owned) — `https://robocraze.com/products/dfrobot-slamtec-rplidar-a1m8-360-degree-laser-range-finder-12m-radius-range` (2026-12-03)
3. Arducam 1080p 2MP UVC USB Camera (`₹4,828.00`, owned) — `https://robu.in/product/arducam-1080p-day-night-vision-usb-camera-2mp-infrared-webcam-with-automatic-ir-cut-switching-and-ir-leds/` (2026-12-03)
4. ESP32-WROOM-32 DevKit × 2 (`₹800.04`) — `https://www.electronicscomp.com/esp32-development-board-with-wifi-bluetooth-india` (2026-12-03)
5. TSOP1838 38 kHz IR Receiver (`₹27.00`) — `https://robocraze.com/products/tsop1838` (2026-12-03)
6. 940 nm 5 mm IR Emitter LED × 2 (`₹9.00`) — `https://quartzcomponents.com/products/l51rlpt1c-s61-940nm-5mm-infrared-ir-transmitter-led` (2026-12-03)
7. 2N2222 NPN BJT × 2 (`₹42.48`) — `https://www.electronicscomp.com/2n2222-bipolar-transistor-to-18-metal-package` (2026-12-03)
8. Mix Resistor Pack (`₹116.82`) — `https://www.electronicscomp.com/resistance-box-mix-resistor-pack-1-watt` (2026-12-03)
9. GY-BME280-5V I2C Breakout (`₹295.00`) — `https://www.electronicscomp.com/gy-bme280-5v-temperature-and-humidity-sensor` (2026-12-03)
10. WS2812B 12-LED RGB Ring (`₹74.00`) — `https://robocraze.com/products/ws2812-12-bit-rgb-led-round` (2026-12-03)
11. IRLZ44N Logic-Level MOSFET (`₹42.00`) — `https://robocraze.com/products/irlz44n-mosfet-ic-dip-3-package` (2026-12-03)
12. 12V Warm White 5050 LED Strip 1 m (`₹133.00`) — `https://robu.in/product/12v-warm-white-5050-smd-led-strip-1meter/` (2026-12-03)
13. 12V 2A DC Power Adapter (`₹134.52`) — `https://www.electronicscomp.com/12v-2amp-dc-adaptor` (2026-12-03)
14. DC Barrel Jack Female Connector (`₹20.06`) — `https://www.electronicscomp.com/dc-power-jack-female-with-screw-terminal` (2026-12-03)
15. ONPOW LAS0-K30 30 mm Momentary Red Push Button (`₹389.00`) — `https://robu.in/product/onpow-las0-k30-10-r-220v-p-30mm-1no-momentary-ac-dc-220v-red-led-flat-head-push-button-ip65-4/` (2026-12-03)
16. 1000 uF 25V Electrolytic Capacitor (`₹24.78`) — `https://www.electronicscomp.com/1000uf-25v-electrolytic-capacitor` (2026-12-03)
17. 100 nF Ceramic Capacitor 5-pk (`₹3.54`) — `https://www.electronicscomp.com/0.1uf-104-ceramic-capacitor` (2026-12-03)
18. Logitech S150 Digital USB Speaker (`₹1,729.00`) — `https://computechstore.in/product/logitech-s150-digital-usb-speaker/` (2026-12-03)
19. USB Plug-and-Play Desktop Microphone (`₹206.50`) — `https://www.electronicscomp.com/raspberry-pi-usb-plug-and-play-desktop-microphone` (2026-12-03)
20. MB102 830-Point Solderless Breadboard (`₹69.00`) — `https://robocraze.com/products/mb102-830-points-solderless-breadboard` (2026-12-03)
21. DuPont Jumper Wires 40 pcs (`₹81.42`) — `https://www.electronicscomp.com/male-to-male-jumper-wires-10cm-40-pieces-pack` (2026-12-03)
22. Micro-USB Data Cable (`₹64.90`) — `https://www.electronicscomp.com/micro-usb-cable` (2026-12-03)
23. Anycubic PETG 1 kg Filament (`₹902.00`) — `https://robocraze.com/products/anycubic-petg-translucent-blue-1kg-1-75mm-3d-printer-filament` (2026-12-03)
24. M3×4 mm Brass Heat-Set Inserts 25 pcs (`₹91.00`) — `https://robu.in/product/m3x-4-mm-brass-heat-set-threaded-round-insert-nut-25pcs/` (2026-12-03)

---

## g. What Has NOT Been Run on Real Hardware

Because the **Jetson Orin Nano (`10.11.58.25`) was offline** during this Stage 3 build and physical lab hardware was not connected, the following have **NOT** been executed on real hardware:

1. **Jetson Orin Nano (`10.11.58.25`):** Stage 3 6-process runtime (`python3 -m board.runtime.main --profile demo`), TensorRT `trtexec` conversion/profiling of `spill_cls.onnx`, live fit test (`tools/fit_test/run_fit_test.py`), and all 14 live board trials in `deck/results_table.md` (marked `NOT MEASURED`).
2. **Camera (live Stage 3 pipeline):** Live floor calibration (`tools/calibrate_floor.py`), live spill/confounder capture (`tools/capture_spill.py`), real-floor homography reprojection check, live YuNet/SFace enrollment (`tools/enroll_face.py`), and live MediaPipe gesture trials at 1.5 m / 2.5 m.
3. **Microphone & Speaker:** Live Vosk ASR recognition accuracy at 1 m with ceiling fan on, self-hearing suppression with physical speaker playback, and Piper TTS audibility over room noise.
4. **ESP32 Hub (`firmware/esp32/src/main.cpp`):** Not compiled/flashed onto a physical ESP32-WROOM-32 via PlatformIO; serial protocol (`115200` baud), BME280 readings, WS2812B ring timing, 12 V MOSFET lamp switching, and `< 100 ms` physical STOP button interrupt not tested on silicon.
5. **IR Emitter & Receiver:** Raw AC IR code learning (`tools/learn_ir.py`) and 20-try IR replay acceptance on the target AC unit.
6. **2D LiDAR (RPLIDAR A1M8):** Physical empty-room reference scan (`tools/lidar_view.py`), dark-room presence detection, and static walkway obstacle detection.
7. **3D Printed Enclosure:** `cad/sahay_head.step` and `cad/sahay_base.step` have not yet been 3D printed in PETG or fitted against physical caliper measurements.

---

## h. Known Gaps & Uncertainties

1. **Gate 2 Cold-Start Reviewer Sign-off Interrupted:** The second Teamwork Orchestrator (`dff1444a`) hit HTTP 429 quota while its 4 Gate 1/Gate 2 verifiers were running; `make check` (`73/73`, 0 banned patterns, `CONFIG_VALIDATION_OK`), `kicad-cli` ERC, remote `10.11.58.28` isolation, and SHA-256 parity were re-verified directly afterwards, but the separate cold-start Gate 2 peer reports (`GATE_RESULT.md`) were not finalized.
2. **Real-Floor Spill Generalization:** `spill_cls.onnx` (`91.08%` test accuracy) was trained on 6 public datasets (`wipe_puddle`, `wipe_spilled_water`, `Flood-detection`, `coco128`, `Floor`, `ISTD`), **not** yet on images from the actual demo hall floor; the evening-light test (`88.11%`) uses a deterministic tungsten/gamma transform (`apply_evening_light_shift`), not real evening captures.
3. **`LibreYOLO/coco128` Licence Dual Tag:** Listed as `CC-BY-4.0 / GPL-3.0` in `PROVENANCE.md` / `LICENSES.md` (used only for training crop extraction on the server, never imported into `board/`).
4. **BOM `GY-BME280-5V` Tax Display:** Listed at `₹295.00` on ElectronicsComp without an explicit separate GST line (`hardware/BOM_NOTES.md`).
5. **Caliper Verification:** `cad/measurements.yaml` dimensions should be verified with calipers against the actual bought USB speaker, USB mic, and camera module before printing.
