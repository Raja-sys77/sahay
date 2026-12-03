# Spill Classifier Training & Dataset Licenses

## 1. Pretrained Backbone Weights (`torchvision.models.mobilenet_v3_small`, `IMAGENET1K_V1`)

Source: PyTorch `torchvision` (`torchvision-0.25.0` / `torchvision-0.29.1`, `https://github.com/pytorch/vision`).
License: **BSD 3-Clause License**

```text
BSD 3-Clause License

Copyright (c) Soumith Chintala 2016, 
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

* Redistributions of source code must retain the above copyright notice, this
  list of conditions and the following disclaimer.

* Redistributions in binary form must reproduce the above copyright notice,
  this list of conditions and the following disclaimer in the documentation
  and/or other materials provided with the distribution.

* Neither the name of the copyright holder nor the names of its
  contributors may be used to endorse or promote products derived from
  this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

## 2. Extracted Training & Evaluation Datasets (6 Public Datasets, 1,788 Crops, 0 Group Leakage)

`training/spill/dataset.py` extracts the following **6** real public datasets into `data/spill_crops/` (1,201 `train` / 217 `val` / 370 `test` = **1,788** 128x128 RGB crops; `group_leakage_count: 0`):

| Dataset | URL | Target Class | License | Notes |
|---|---|---|---|---|
| `jordi2987/wipe_puddle` | https://huggingface.co/datasets/jordi2987/wipe_puddle | `liquid` | Apache-2.0 | Real video frames of liquid puddles on surfaces (50 episodes; ep 0–34 train, 35–41 val, 42–49 test) |
| `yrpark/dataset_wipe_spilled_water` | https://huggingface.co/datasets/yrpark/dataset_wipe_spilled_water | `liquid` | Open Research / Dataset Card | Real video frames of spilled water on surfaces (101 episodes; ep 0–69 train, 70–84 val, 85–100 test) |
| `duchieu260503/Flood-detection` | https://github.com/duchieu260503/Flood-detection | `liquid` | Public GitHub repository (attribution) | Real water surface frames (`Fixed Hikuwai.mp4`, 30 crops held out in `test` only) |
| `danypetkar/Floor` | https://github.com/danypetkar/Floor | `object` | Public GitHub repository (attribution) | Real floor clutter/object images (top 50% edge density, 70/15/15 file split) |
| `LibreYOLO/coco128` | https://huggingface.co/datasets/LibreYOLO/coco128 | `object` | CC-BY-4.0 / GPL-3.0 (Ultralytics COCO128) | Real indoor/floor object crops extracted via bounding boxes (70/15/15 image split) |
| `Donghyun99/ISTD` | https://huggingface.co/datasets/Donghyun99/ISTD | `shadow_light` | MIT | Real shadow crops extracted around binary masks (`train-*` 85/15 train/val, `test-*` test) |

## 3. Staged-Only Reference Dataset (Not Extracted into `spill_crops/`)

| Dataset | URL | Target Class | License | Notes |
|---|---|---|---|---|
| `Cow911/SingleImageWaterHazardDetectionWithRAU` | https://github.com/Cow911/SingleImageWaterHazardDetectionWithRAU | `liquid` | Research / Academic (attribution required) | Staged in `data/sources/` on the remote GPU server only; **not** extracted into `data/spill_crops/` by `dataset.py` |
