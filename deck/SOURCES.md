# SAHAY Stage 3 — Verified Data, Demographic, Model & Visual Sources

**Application ID:** `VK26-AU-HCI-0095` | **Theme 9:** HCI 2.0 — Designing Interaction Beyond Chat  
**Purpose:** Single authoritative citation registry (`deck/SOURCES.md`) backing Slide 1, Slide 4, Slide 12, and all datasets/models/hardware/CAD visuals in the Stage 3 submission deck (`§3.4`, `§16.6`).

---

## 1. Authorized Demographic & Clinical Statistics (§3.4)
These four sources are the **only** external statistics cited in the Stage 3 deck:

1. **Older Adult Population in India (138 million aged 60+ in 2021; >20% projected by 2050):**
   - **Citation:** United Nations Population Fund (UNFPA) India & International Institute for Population Sciences (IIPS), *India Ageing Report 2023: Caring for Our Elders — Institutional Responses*, New Delhi, September 2023.
   - **URL:** `https://india.unfpa.org/en/publications/india-ageing-report-2023`
2. **Solo Aging Prevalence (14.3% of surveyed older adults live alone — 15% urban, 13.4% rural):**
   - **Citation:** Agewell Foundation, *Study on Solo Aging: National Survey of 10,000 Older Persons Across India*, September 2024.
   - **URL:** `https://www.agewellfoundation.org/`
3. **Fall Prevalence Among Older Adults (12.5% of adults aged 60+ report a fall):**
   - **Citation:** Muhammad, T., Maurya, P., et al., *Longitudinal Ageing Study in India (LASI) Wave 1 (2017–19)* — "Prevalence and correlates of falls among older adults in India", *BMC Geriatrics*, 2022. *(Note: Fall prevalence varies across Indian studies (~12–15%); quoted strictly as 12.5% from LASI Wave 1, not as a single settled national figure.)*
   - **URL:** `https://bmcgeriatr.biomedcentral.com/`
4. **Low Vision / Visual Impairment Prevalence (~34% of older adults report low vision / visual impairment):**
   - **Citation:** Longitudinal Ageing Study in India (LASI) Wave 1 Visual Health Module, *BMC Public Health*, 2022.
   - **URL:** `https://bmcpublichealth.biomedcentral.com/`

---

## 2. Real Public Datasets Used for 3-Class Spill Classifier (`liquid`, `object`, `shadow_light`)
Real photographs and video frames only; no CG renders or generated images were used to train or evaluate the spill classifier (`training/spill/dataset.py`, **6 extracted public datasets**, **1,788 crops** across `train`=1,201 / `val`=217 / `test`=370, `group_leakage_count = 0`; see `data/spill/PROVENANCE.md`):

| Class | Dataset / Repository | License | Source URL |
|---|---|---|---|
| `liquid` | `jordi2987/wipe_puddle` | Apache-2.0 | `https://huggingface.co/datasets/jordi2987/wipe_puddle` |
| `liquid` | `yrpark/dataset_wipe_spilled_water` | Open Research / Dataset Card | `https://huggingface.co/datasets/yrpark/dataset_wipe_spilled_water` |
| `liquid` | `duchieu260503/Flood-detection` | Open GitHub Repo | `https://github.com/duchieu260503/Flood-detection` |
| `object` | `danypetkar/Floor` | Open GitHub Repo | `https://github.com/danypetkar/Floor` |
| `object` | `LibreYOLO/coco128` (COCO indoor object crops) | CC-BY-4.0 / Repo License | `https://huggingface.co/datasets/LibreYOLO/coco128` |
| `shadow_light` | `Donghyun99/ISTD` (real shadow pairs) | MIT | `https://huggingface.co/datasets/Donghyun99/ISTD` |

*Staged-only note:* `Cow911/SingleImageWaterHazardDetectionWithRAU` (`https://github.com/Cow911/SingleImageWaterHazardDetectionWithRAU`) was staged in `data/sources/` on the GPU server (`10.11.58.28`) only and was **not** extracted into `data/spill_crops/`.

---

## 3. Pretrained Models, Runtime Frameworks & Firmware Libraries

| Component | Upstream Project / Artifact | License | Source URL |
|---|---|---|---|
| Person Detector | Megvii `YOLOX-Nano` (`yolox_nano.onnx`) | Apache-2.0 | `https://github.com/Megvii-BaseDetection/YOLOX` |
| Face Detector | OpenCV Zoo `YuNet` (`face_detection_yunet_2022mar.onnx`) | MIT | `https://github.com/opencv/opencv_zoo/tree/c97242ce7f2a554e288b50eabd9f5df957e78801/models/face_detection_yunet` |
| Face Recognizer | OpenCV Zoo `SFace` (`face_recognition_sface_2021dec.onnx`) | Apache-2.0 | `https://github.com/opencv/opencv_zoo` |
| Spill Backbone | `torchvision` `MobileNetV3-Small` (`IMAGENET1K_V1`) | BSD-3-Clause | `https://pytorch.org/vision/` |
| Offline ASR | Alpha Cephei `Vosk` (`vosk-model-small-en-us-0.15`, `en-in-0.4`) | Apache-2.0 | `https://alphacephei.com/vosk/models` |
| Offline TTS | Rhasspy / OHF `Piper` (`en_US-lessac-medium`, invoked via external CLI) | MIT (code) | `https://github.com/rhasspy/piper` |
| Gesture Recognition | Google `MediaPipe` `gesture_recognizer.task` | Apache-2.0 | `https://developers.google.com/mediapipe` |
| ESP32 IR Library | `IRremoteESP8266` (referenced as PlatformIO dependency) | LGPL-2.1 | `https://github.com/crankyoldgit/IRremoteESP8266` |
| ESP32 Sensors / LEDs / JSON | `Adafruit BME280` (BSD), `FastLED`/`NeoPixel` (MIT), `ArduinoJson` (MIT) | Permissive | PlatformIO Registry |
| CAD Engine | `CadQuery 2.7.0` (OpenCASCADE Python parametric CAD) | Apache-2.0 | `https://github.com/CadQuery/cadquery` |

---

## 4. Hardware Datasheets & Mechanical References
- **NVIDIA Jetson Orin Nano Developer Kit Carrier Board Specification (`SP-11324-001`):** `https://developer.nvidia.com/downloads/assets/embedded/secure/jetson/orin_nano/docs/jetson_orin_nano_devkit_carrier_board_specification_sp11324-001_v1.1.pdf` (`100 × 79 mm` carrier footprint, `86 × 58 mm` mount holes).
- **Espressif ESP32-DevKitC V4 Reference:** `https://docs.espressif.com/projects/esp-idf/en/latest/esp32/hw-reference/esp32/get-started-devkitc.html` (`54.4 × 27.9 mm` PCB).
- **Vishay TSAL6200 940 nm IR Emitting Diode Datasheet (Doc. 81010):** `https://www.vishay.com/docs/81010/tsal6200.pdf` ($\phi = \pm 17^\circ$, $\lambda_p = 940\text{ nm}$).
- **Bosch Sensortec BME280 Datasheet:** `https://www.bosch-sensortec.com/products/environmental-sensors/humidity-sensors-bme280/`.
- **Worldsemi WS2812B 5050 Intelligent Control LED Datasheet:** Standard 12-LED ring (`OD 37 mm / ID 23 mm` nominal).

---

## 5. Visual & Media Attribution (Zero AI-Generated Visuals)
- **CAD Renders (`cad/preview_head.png`, `cad/preview_base.png`):** Team-generated directly from parametric `CadQuery 2.7.0` STL geometry (`cad/generate_models.py` + `cad/measurements.yaml`).
- **KiCad Circuit Schematic (`hardware/sahay_schematic.png`, `hardware/sahay_schematic.pdf`):** Team-generated directly from `hardware/sahay.kicad_sch` via `kicad-cli sch export pdf` + `pdftoppm` (`hardware/erc_20261203.txt`: 0 Errors, 0 Warnings).
- **System Architecture Diagram (Slide 2):** Team-generated programmatic vector diagram rendered from `SAHAY` Stage 3 frozen IPC/safety architecture (`tools/build_stage3_deck.py`).
- **Hardware & Team Lab Photos (Slide 5 & Maker Journey):** Marked `Awaiting physical lab capture (Jetson 10.11.58.25 offline)` until physical lab session captures real device and team ID-card photos.
