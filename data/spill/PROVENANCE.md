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
