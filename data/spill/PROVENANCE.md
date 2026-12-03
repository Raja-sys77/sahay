# SAHAY Spill Classifier Dataset Provenance (`data/spill/PROVENANCE.md`)

**Spec Authority:** Stage 3 Specification §13.1, §13.5, §13.6, §18.1  
**Extraction Pipeline:** `training/spill/dataset.py` (run on remote RTX 4090 server `10.11.58.28` inside `/home/researchadmin/Raja/sahay/`)  
**Visual Policy:** Real photographs and video frames only; no CG renders or generated images.

---

## 1. Extracted Dataset Summary (`data/spill_crops/`, 1,788 Crops, 0 Group Leakage)

`training/spill/dataset.py` extracts **6 real public datasets** into `128x128` RGB crops across 3 classes (`liquid`, `object`, `shadow_light`) with strict episode / source-image `group_id` isolation across `train`, `val`, and `test` (`group_leakage_count = 0`):

| Split | `liquid` | `object` | `shadow_light` | Split Total |
|---|---:|---:|---:|---:|
| `train` | 420 | 356 | 425 | **1,201** |
| `val` | 88 | 54 | 75 | **217** |
| `test` | 126 | 64 | 180 | **370** |
| **Total** | **634** | **474** | **680** | **1,788** |

*(Counts verified from `results/spill_train_log.json` `dataset_counts` and `results/spill_cls_eval.json` `held_out_test.count = 370`.)*

---

## 2. Extracted Real Public Sources (6 Datasets)

| Class | Dataset / Repository | License | Split & Grouping Rule (`group_id`) | Source URL |
|---|---|---|---|---|
| `liquid` | `jordi2987/wipe_puddle` | Apache-2.0 | 50 episodes (`wipe_puddle_epXXX`); ep 0–34 `train`, 35–41 `val`, 42–49 `test` | `https://huggingface.co/datasets/jordi2987/wipe_puddle` |
| `liquid` | `yrpark/dataset_wipe_spilled_water` | Open Research / Dataset Card | 101 episodes (`wipe_water_epXXX`); ep 0–69 `train`, 70–84 `val`, 85–100 `test` | `https://huggingface.co/datasets/yrpark/dataset_wipe_spilled_water` |
| `liquid` | `duchieu260503/Flood-detection` | Open GitHub Repo | 30 frames from `Fixed Hikuwai.mp4` (`flood_hikuwai`); held out in `test` only | `https://github.com/duchieu260503/Flood-detection` |
| `object` | `LibreYOLO/coco128` | CC-BY-4.0 / GPL-3.0 | Indoor COCO IDs 24–79, 70/15/15 split by source image (`coco128_<stem>`) | `https://huggingface.co/datasets/LibreYOLO/coco128` |
| `object` | `danypetkar/Floor` | Open GitHub Repo | Top 50% edge-density floor clutter images, 70/15/15 split by file (`floor_<stem>`) | `https://github.com/danypetkar/Floor` |
| `shadow_light` | `Donghyun99/ISTD` | MIT | Binary shadow-mask crops; `train-*` parquet 85/15 `train`/`val`, `test-*` parquet `test` (`istd_{tr,te}_<stem>`) | `https://huggingface.co/datasets/Donghyun99/ISTD` |

---

## 3. Staged-Only Source Clarification

- `Cow911/SingleImageWaterHazardDetectionWithRAU` (`https://github.com/Cow911/SingleImageWaterHazardDetectionWithRAU`) was staged under `data/sources/` on the remote GPU server (`10.11.58.28`) only as a candidate water-hazard reference and was **not** extracted into `data/spill_crops/` by `training/spill/dataset.py`.

---

## 4. Training & Evaluation Provenance

- **Backbone:** `torchvision.models.mobilenet_v3_small` (`IMAGENET1K_V1`, BSD-3-Clause), trained on `NVIDIA GeForce RTX 4090` (`results/spill_train_log.json`).
- **Held-out Test (`370` crops):** accuracy `91.08%`, macro F1 `0.8833` (`results/spill_cls_eval.json`).
- **Evening-Light Domain Shift (`370` crops):** accuracy `88.11%`, macro F1 `0.8580` (`results/spill_cls_eval.json`).
- **Local Capture Status:** On-board Jetson hall spill capture (`tools/capture_spill.py`) awaits physical lab bringup (`NOT MEASURED (Jetson 10.11.58.25 offline)`). Raw crop images are ignored by `.gitignore` (`data/spill/*/`); only `data/spill/PROVENANCE.md` is committed.

---

## 5. Independent review audit (2026-12-03) — read this before quoting any spill number

Full audit: `docs/review/REVIEW_20261203.md` §5. Summary of what the evidence in `results/spill_cls_eval.json` and `training/spill/dataset.py` shows:

**a. Class = dataset source.** Every class comes from its own disjoint set of datasets; no source contributes to two classes.

| Class | Sources (crops, all splits) |
|---|---|
| `liquid` | wipe_puddle 200, wipe_spilled_water 404, Flood-detection 30 (test only) |
| `object` | coco128 431, Floor 43 |
| `shadow_light` | ISTD 680 (100% one dataset) |

A classifier can therefore score highly by recognising the *dataset* (camera, scene, robot-arm table, COCO photo style, ISTD outdoor shadows) rather than liquid vs shadow vs object. Train/val/test are split by episode/image *within* each source, so the 91.08% test figure is in-distribution for the same sources.

**b. The one out-of-source test fails.** Flood-detection (30 liquid crops) is the only test source never seen in training. All 25 failure cases that `train.py` records (it caps the list at 25) are Flood-detection crops, 24 predicted `object`. With 29 liquid errors in the confusion matrix, between 1 and 5 of the 30 Flood crops (3–17%) were classified correctly, against ≥ 92/96 for the in-source wipe-episode crops. Best validation macro-F1 was 0.9947 because validation contains no out-of-source data.

**c. "Evening-light" is not a domain-shift test.** It is `apply_evening_light_shift()` (gamma 1.25, channel gains [1.05, 0.92, 0.72], ×0.85) applied to the same 370 test crops. It measures robustness to a colour transform, not to real evening captures or a new floor.

**d. Edge cases.** A blank black frame is classified `liquid` with p = 0.6126, above `CLS_MIN_CONF` = 0.6, so the effective kind is `liquid`. A saturated red frame is also `liquid` (p = 0.6474).

**e. Licences, as stated on each source page on 2026-12-03:**

| Source | What the page actually says | Status |
|---|---|---|
| jordi2987/wipe_puddle | `license: apache-2.0` | OK |
| yrpark/dataset_wipe_spilled_water | no licence tag, no README/card | **No licence → all rights reserved.** "Open Research / Dataset Card" above is not on the page |
| duchieu260503/Flood-detection | README: "free to use, re-use, or develop, as long as the YOLOv8 LICENSE is satisfied" | **AGPL-3.0 condition** (Ultralytics) |
| LibreYOLO/coco128 | no card, no licence tag (only `coco128.zip`) | **Unstated.** "CC-BY-4.0 / GPL-3.0" above is not on the page; COCO images carry Flickr terms |
| danypetkar/Floor | no LICENSE file in repo | **No licence → all rights reserved** |
| Donghyun99/ISTD | `license: mit`, but card says "This is a non-official ISTD dataset" | MIT tag on a re-upload; original ISTD terms not established |

**Honest wording for the deck:** "Layer-2 spill classifier is a feasibility prototype: a MobileNetV3-Small trained on 1,788 crops from 6 public datasets reaches 91% on held-out crops *from the same datasets*, but fails on the one unseen liquid source (≤ 5/30 correct). It has not yet been tested on our own floor. W3 replaces this with on-site data."

**What W3 must still do:** capture our own floor data (liquid, shadow/light patch and object, on the demo floor, day and evening, several sessions), train with sources mixed inside every class, and report accuracy on a held-out *session* of real floor data that is never used for training or model selection.
