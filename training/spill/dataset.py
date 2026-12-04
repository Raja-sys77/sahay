"""training/spill/dataset.py - Real Public Dataset Extraction & PyTorch Dataset

Extracts 128x128 RGB crops for the 3-class spill classifier:
  0: liquid       (wipe_puddle, dataset_wipe_spilled_water, Flood-detection)
  1: object       (coco128 indoor/floor objects, Floor clutter dataset)
  2: shadow_light (ISTD shadow images + binary masks)

Enforces strict episode / image / source-level separation between train, val,
and test splits so zero frames from the same episode or source image leak
across splits.
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import subprocess
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None  # type: ignore

from PIL import Image
import torch
from torch.utils.data import Dataset
from torchvision import transforms

CLASSES = ["liquid", "object", "shadow_light"]
CLASS_TO_IDX = {c: i for i, c in enumerate(CLASSES)}

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)

# Indoor/household object category IDs in COCO (excluding person, vehicles, outdoor traffic, animals)
COCO_INDOOR_OBJECT_IDS = set(range(24, 80))


def build_transforms(is_train: bool = True, input_size: int = 128) -> transforms.Compose:
    """Build Stage 3 §13.6 transforms for training or deterministic evaluation."""
    if is_train:
        return transforms.Compose(
            [
                transforms.RandomResizedCrop(
                    input_size,
                    scale=(0.85, 1.0),
                    ratio=(0.9, 1.1),
                ),
                transforms.RandomHorizontalFlip(p=0.5),
                transforms.RandomRotation(degrees=10.0),
                transforms.ColorJitter(brightness=0.20, contrast=0.20),
                transforms.ToTensor(),
                transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
            ]
        )
    return transforms.Compose(
        [
            transforms.Resize((input_size, input_size)),
            transforms.ToTensor(),
            transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
        ]
    )


def apply_evening_light_shift(img: Image.Image) -> Image.Image:
    """Deterministic warm tungsten / low-light transform for evening domain-shift test eval."""
    arr = np.asarray(img, dtype=np.float32) / 255.0
    # Warm tungsten tint + dimmer gamma (evening indoor lighting)
    arr = np.power(np.clip(arr, 0.0, 1.0), 1.25)
    gains = np.array([1.05, 0.92, 0.72], dtype=np.float32).reshape(1, 1, 3)
    shifted = np.clip(arr * gains * 0.85 * 255.0, 0.0, 255.0).astype(np.uint8)
    return Image.fromarray(shifted, mode="RGB")


class SpillCropDataset(Dataset):
    """PyTorch Dataset backed by manifest.csv or class subdirectories."""

    def __init__(
        self,
        root_dir: str,
        split: str,
        transform: Optional[transforms.Compose] = None,
        evening_shift: bool = False,
    ):
        self.root_dir = root_dir
        self.split = split
        self.transform = transform or build_transforms(is_train=(split == "train"))
        self.evening_shift = evening_shift
        self.samples: List[Tuple[str, int, str, str]] = []

        manifest_path = os.path.join(root_dir, "manifest.csv")
        if os.path.exists(manifest_path):
            with open(manifest_path, "r", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    if row["split"] != split:
                        continue
                    rel_path = row["rel_path"]
                    label = row["label"]
                    if label not in CLASS_TO_IDX:
                        continue
                    full_path = os.path.join(root_dir, rel_path)
                    if os.path.exists(full_path):
                        self.samples.append(
                            (full_path, CLASS_TO_IDX[label], row["source"], rel_path)
                        )
        else:
            for cls_name in CLASSES:
                cls_dir = os.path.join(root_dir, split, cls_name)
                if not os.path.isdir(cls_dir):
                    continue
                for fn in sorted(os.listdir(cls_dir)):
                    if fn.lower().endswith((".png", ".jpg", ".jpeg")):
                        full_path = os.path.join(cls_dir, fn)
                        rel_path = os.path.join(split, cls_name, fn)
                        self.samples.append(
                            (full_path, CLASS_TO_IDX[cls_name], "directory", rel_path)
                        )

    def __len__(self) -> int:
        return len(self.samples)

    def class_counts(self) -> Dict[str, int]:
        counts = Counter(idx for _, idx, _, _ in self.samples)
        return {cls_name: counts.get(i, 0) for i, cls_name in enumerate(CLASSES)}

    def sample_weights(self) -> List[float]:
        counts = Counter(idx for _, idx, _, _ in self.samples)
        return [1.0 / max(1, counts[idx]) for _, idx, _, _ in self.samples]

    def __getitem__(self, index: int) -> Tuple[torch.Tensor, int]:
        path, label_idx, _, _ = self.samples[index]
        with Image.open(path) as im:
            rgb = im.convert("RGB")
        if self.evening_shift:
            rgb = apply_evening_light_shift(rgb)
        tensor = self.transform(rgb)
        return tensor, label_idx


def _save_crop_bgr(bgr: np.ndarray, out_path: str, size: int = 128) -> None:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    if cv2 is not None:
        resized = cv2.resize(bgr, (size, size), interpolation=cv2.INTER_LINEAR)
        cv2.imwrite(out_path, resized)
    else:
        rgb = bgr[..., ::-1]
        Image.fromarray(rgb).resize((size, size), Image.BILINEAR).save(out_path)


def _crop_with_margin(
    img_bgr: np.ndarray, x: int, y: int, w: int, h: int, margin: float = 0.20
) -> np.ndarray:
    ih, iw = img_bgr.shape[:2]
    px = max(4, int(round(w * margin)))
    py = max(4, int(round(h * margin)))
    x0 = max(0, x - px)
    y0 = max(0, y - py)
    x1 = min(iw, x + w + px)
    y1 = min(ih, y + h + py)
    return img_bgr[y0:y1, x0:x1]


def _read_av1_frames_ffmpeg(
    mp4_path: str, timestamps: List[float], width: int = 640, height: int = 480
) -> List[np.ndarray]:
    frames: List[np.ndarray] = []
    for ts in timestamps:
        cmd = [
            "ffmpeg",
            "-v",
            "error",
            "-c:v",
            "libdav1d",
            "-ss",
            f"{ts:.3f}",
            "-i",
            mp4_path,
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-",
        ]
        try:
            raw = subprocess.check_output(cmd, timeout=15)
        except Exception:
            continue
        expected = width * height * 3
        if len(raw) == expected:
            frames.append(np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 3)).copy())
    return frames


def extract_wipe_puddle(
    sources_dir: str, out_dir: str, rows: List[Dict[str, str]]
) -> int:
    """Extract liquid crops from jordi2987/wipe_puddle (50 episodes, Apache-2.0)."""
    import pyarrow.parquet as pq  # type: ignore

    base = os.path.join(sources_dir, "hf_wipe_puddle")
    ep_path = os.path.join(base, "meta/episodes/chunk-000/file-000.parquet")
    if not os.path.exists(ep_path):
        return 0

    d = pq.read_table(ep_path).to_pydict()
    mp4_path = os.path.join(
        base, "videos/observation.images.front/chunk-000/file-000.mp4"
    )
    count = 0
    for i in range(len(d["episode_index"])):
        ep_idx = int(d["episode_index"][i])
        if ep_idx < 35:
            split = "train"
        elif ep_idx < 42:
            split = "val"
        else:
            split = "test"

        from_ts = float(d["videos/observation.images.front/from_timestamp"][i])
        ts_list = [from_ts + 0.2, from_ts + 0.7, from_ts + 1.2, from_ts + 1.7]
        frames = _read_av1_frames_ffmpeg(mp4_path, ts_list)
        for fi, fr in enumerate(frames):
            # Localize red spill puddle using color channel contrast
            b = fr[:, :, 0].astype(np.int32)
            g = fr[:, :, 1].astype(np.int32)
            r = fr[:, :, 2].astype(np.int32)
            mask = ((r - np.maximum(b, g)) > 25).astype(np.uint8)
            ys, xs = np.nonzero(mask)
            if len(xs) >= 80:
                x0, x1 = int(xs.min()), int(xs.max())
                y0, y1 = int(ys.min()), int(ys.max())
                crop = _crop_with_margin(fr, x0, y0, max(16, x1 - x0), max(16, y1 - y0), margin=0.15)
            else:
                # Fallback to central workspace table patch
                crop = fr[100:440, 120:520]

            fname = f"wipe_puddle_ep{ep_idx:03d}_f{fi}.png"
            rel_path = os.path.join(split, "liquid", fname)
            _save_crop_bgr(crop, os.path.join(out_dir, rel_path))
            rows.append(
                {
                    "rel_path": rel_path,
                    "split": split,
                    "label": "liquid",
                    "source": "jordi2987/wipe_puddle",
                    "group_id": f"wipe_puddle_ep{ep_idx:03d}",
                }
            )
            count += 1
    return count


def extract_wipe_spilled_water(
    sources_dir: str, out_dir: str, rows: List[Dict[str, str]]
) -> int:
    """Extract clear spilled-water crops from yrpark/dataset_wipe_spilled_water (101 episodes)."""
    import pyarrow.parquet as pq  # type: ignore

    base = os.path.join(sources_dir, "hf_wipe_spilled_water")
    ep_files = sorted(
        glob.glob(os.path.join(base, "meta/episodes/**/*.parquet"), recursive=True)
    )
    if not ep_files:
        return 0

    count = 0
    for ef in ep_files:
        d = pq.read_table(ef).to_pydict()
        for i in range(len(d["episode_index"])):
            ep_idx = int(d["episode_index"][i])
            if ep_idx < 70:
                split = "train"
            elif ep_idx < 85:
                split = "val"
            else:
                split = "test"

            file_idx = int(d["videos/observation.images.top/file_index"][i])
            chunk_idx = int(d["videos/observation.images.top/chunk_index"][i])
            mp4_path = os.path.join(
                base,
                f"videos/observation.images.top/chunk-{chunk_idx:03d}/file-{file_idx:03d}.mp4",
            )
            from_ts = float(d["videos/observation.images.top/from_timestamp"][i])
            to_ts = float(d["videos/observation.images.top/to_timestamp"][i])
            dur = max(2.0, to_ts - from_ts)
            ts_list = [
                from_ts + 0.2,
                from_ts + min(0.9, dur * 0.04),
                from_ts + min(1.6, dur * 0.08),
                from_ts + min(2.4, dur * 0.12),
            ]
            frames = _read_av1_frames_ffmpeg(mp4_path, ts_list)
            # Also decode one frame near the end (wiped clean) to localize spill region via diff
            end_frames = _read_av1_frames_ffmpeg(mp4_path, [max(from_ts + 0.5, to_ts - 0.5)])
            end_fr = end_frames[0] if end_frames else None

            for fi, fr in enumerate(frames):
                h, w = fr.shape[:2]
                if end_fr is not None and cv2 is not None:
                    diff = cv2.absdiff(fr, end_fr).mean(axis=2)
                    roi = diff[80 : h - 40, 80 : w - 80]
                    thresh = (roi > max(12.0, float(np.percentile(roi, 88)))).astype(np.uint8)
                    num_lbl, _, stats, _ = cv2.connectedComponentsWithStats(thresh)
                    best_box = None
                    best_area = 0
                    for cid in range(1, num_lbl):
                        bx, by, bw, bh, area = stats[cid]
                        if area > best_area and bw >= 24 and bh >= 24:
                            best_area = int(area)
                            best_box = (int(bx + 80), int(by + 80), int(bw), int(bh))
                    if best_box is not None:
                        crop = _crop_with_margin(fr, *best_box, margin=0.20)
                    else:
                        crop = fr[100 : h - 60, 120 : w - 120]
                else:
                    crop = fr[100 : h - 60, 120 : w - 120]

                fname = f"wipe_water_ep{ep_idx:03d}_f{fi}.png"
                rel_path = os.path.join(split, "liquid", fname)
                _save_crop_bgr(crop, os.path.join(out_dir, rel_path))
                rows.append(
                    {
                        "rel_path": rel_path,
                        "split": split,
                        "label": "liquid",
                        "source": "yrpark/dataset_wipe_spilled_water",
                        "group_id": f"wipe_water_ep{ep_idx:03d}",
                    }
                )
                count += 1
    return count


def extract_flood_detection_test(
    sources_dir: str, out_dir: str, rows: List[Dict[str, str]]
) -> int:
    """Extract held-out real water surface crops from duchieu260503/Flood-detection into test."""
    vid_path = os.path.join(sources_dir, "Flood-detection/media/Fixed Hikuwai.mp4")
    if not os.path.exists(vid_path) or cv2 is None:
        return 0
    cap = cv2.VideoCapture(vid_path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    indices = np.linspace(0, max(0, total - 1), num=min(30, total), dtype=int)
    count = 0
    for idx in indices:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
        ok, fr = cap.read()
        if not ok or fr is None:
            continue
        h, w = fr.shape[:2]
        # Lower half water surface crop
        crop = fr[int(h * 0.45) : int(h * 0.92), int(w * 0.15) : int(w * 0.85)]
        fname = f"flood_hikuwai_f{int(idx):04d}.png"
        rel_path = os.path.join("test", "liquid", fname)
        _save_crop_bgr(crop, os.path.join(out_dir, rel_path))
        rows.append(
            {
                "rel_path": rel_path,
                "split": "test",
                "label": "liquid",
                "source": "duchieu260503/Flood-detection",
                "group_id": "flood_hikuwai",
            }
        )
        count += 1
    cap.release()
    return count


def extract_coco128_objects(
    sources_dir: str, out_dir: str, rows: List[Dict[str, str]]
) -> int:
    """Extract indoor/household object crops from LibreYOLO/coco128, split strictly by image."""
    lbl_dir = os.path.join(sources_dir, "coco128_extracted/coco128/labels/train2017")
    img_dir = os.path.join(sources_dir, "coco128_extracted/coco128/images/train2017")
    if not os.path.isdir(lbl_dir) or cv2 is None:
        return 0

    valid_imgs: List[Tuple[str, List[Tuple[int, int, int, int]]]] = []
    for fn in sorted(os.listdir(lbl_dir)):
        if not fn.endswith(".txt"):
            continue
        img_path = os.path.join(img_dir, fn[:-4] + ".jpg")
        if not os.path.exists(img_path):
            continue
        im = cv2.imread(img_path)
        if im is None:
            continue
        ih, iw = im.shape[:2]
        boxes: List[Tuple[int, int, int, int]] = []
        with open(os.path.join(lbl_dir, fn), "r", encoding="utf-8") as f:
            for line in f:
                parts = line.strip().split()
                if len(parts) < 5:
                    continue
                cid = int(parts[0])
                if cid not in COCO_INDOOR_OBJECT_IDS:
                    continue
                _, cx, cy, bw, bh = map(float, parts[:5])
                pw = int(round(bw * iw))
                ph = int(round(bh * ih))
                if pw < 12 or ph < 12:
                    continue
                px = max(0, int(round((cx - bw * 0.5) * iw)))
                py = max(0, int(round((cy - bh * 0.5) * ih)))
                boxes.append((px, py, pw, ph))
        if boxes:
            valid_imgs.append((img_path, boxes))

    n_imgs = len(valid_imgs)
    n_train = int(round(n_imgs * 0.70))
    n_val = int(round(n_imgs * 0.15))

    count = 0
    for idx, (img_path, boxes) in enumerate(valid_imgs):
        if idx < n_train:
            split = "train"
        elif idx < n_train + n_val:
            split = "val"
        else:
            split = "test"
        im = cv2.imread(img_path)
        stem = os.path.splitext(os.path.basename(img_path))[0]
        for bi, (bx, by, bw, bh) in enumerate(boxes):
            crop = _crop_with_margin(im, bx, by, bw, bh, margin=0.20)
            if crop.shape[0] < 10 or crop.shape[1] < 10:
                continue
            fname = f"coco128_{stem}_b{bi:02d}.png"
            rel_path = os.path.join(split, "object", fname)
            _save_crop_bgr(crop, os.path.join(out_dir, rel_path))
            rows.append(
                {
                    "rel_path": rel_path,
                    "split": split,
                    "label": "object",
                    "source": "LibreYOLO/coco128",
                    "group_id": f"coco128_{stem}",
                }
            )
            count += 1
    return count


def extract_floor_clutter_objects(
    sources_dir: str, out_dir: str, rows: List[Dict[str, str]]
) -> int:
    """Extract high-clutter floor images from danypetkar/Floor (split by file)."""
    floor_dir = os.path.join(sources_dir, "Floor/floor")
    if not os.path.isdir(floor_dir) or cv2 is None:
        return 0

    scored: List[Tuple[float, str]] = []
    for fn in sorted(os.listdir(floor_dir)):
        if not fn.lower().endswith((".jpg", ".jpeg", ".png")):
            continue
        p = os.path.join(floor_dir, fn)
        im = cv2.imread(p)
        if im is None:
            continue
        gray = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 80, 180)
        edge_density = float(np.mean(edges > 0))
        scored.append((edge_density, p))

    # Keep the top half with clear visible floor clutter/objects
    scored.sort(key=lambda t: t[0], reverse=True)
    selected = [p for _, p in scored[: max(1, len(scored) // 2)]]
    selected.sort()

    n = len(selected)
    n_train = int(round(n * 0.70))
    n_val = int(round(n * 0.15))

    count = 0
    for idx, p in enumerate(selected):
        if idx < n_train:
            split = "train"
        elif idx < n_train + n_val:
            split = "val"
        else:
            split = "test"
        im = cv2.imread(p)
        stem = os.path.splitext(os.path.basename(p))[0]
        fname = f"floor_{stem}.png"
        rel_path = os.path.join(split, "object", fname)
        _save_crop_bgr(im, os.path.join(out_dir, rel_path))
        rows.append(
            {
                "rel_path": rel_path,
                "split": split,
                "label": "object",
                "source": "danypetkar/Floor",
                "group_id": f"floor_{stem}",
            }
        )
        count += 1
    return count


def extract_istd_shadows(
    sources_dir: str,
    out_dir: str,
    rows: List[Dict[str, str]],
    max_train_val: int = 500,
    max_test: int = 180,
) -> int:
    """Extract real shadow-boundary crops from Donghyun99/ISTD (MIT) using binary masks."""
    import pyarrow.parquet as pq  # type: ignore

    data_dir = os.path.join(sources_dir, "hf_istd/data")
    if not os.path.isdir(data_dir) or cv2 is None:
        return 0

    def _process_shards(
        pattern: str, limit: int, is_test: bool
    ) -> int:
        shards = sorted(glob.glob(os.path.join(data_dir, pattern)))
        extracted = 0
        seen_names: set[str] = set()
        records: List[Tuple[str, np.ndarray]] = []

        for sp in shards:
            tbl = pq.read_table(sp)
            for i in range(tbl.num_rows):
                fname_raw = str(tbl["filename"][i].as_py())
                if fname_raw in seen_names:
                    continue
                seen_names.add(fname_raw)

                img_bytes = tbl["image"][i].as_py()["bytes"]
                msk_bytes = tbl["mask"][i].as_py()["bytes"]
                img = cv2.imdecode(np.frombuffer(img_bytes, np.uint8), cv2.IMREAD_COLOR)
                msk = cv2.imdecode(np.frombuffer(msk_bytes, np.uint8), cv2.IMREAD_GRAYSCALE)
                if img is None or msk is None:
                    continue

                ys, xs = np.nonzero(msk > 128)
                if len(xs) < 100:
                    continue
                x0, x1 = int(xs.min()), int(xs.max())
                y0, y1 = int(ys.min()), int(ys.max())
                crop = _crop_with_margin(img, x0, y0, max(24, x1 - x0), max(24, y1 - y0), margin=0.20)
                if crop.shape[0] < 16 or crop.shape[1] < 16:
                    continue
                records.append((fname_raw, crop))
                if len(records) >= limit:
                    break
            if len(records) >= limit:
                break

        n_rec = len(records)
        n_train = int(round(n_rec * 0.85))
        for idx, (fname_raw, crop) in enumerate(records):
            split = "test" if is_test else ("train" if idx < n_train else "val")
            stem = os.path.splitext(os.path.basename(fname_raw))[0]
            out_name = f"istd_{'te' if is_test else 'tr'}_{stem}.png"
            rel_path = os.path.join(split, "shadow_light", out_name)
            _save_crop_bgr(crop, os.path.join(out_dir, rel_path))
            rows.append(
                {
                    "rel_path": rel_path,
                    "split": split,
                    "label": "shadow_light",
                    "source": "Donghyun99/ISTD",
                    "group_id": f"istd_{'te' if is_test else 'tr'}_{stem}",
                }
            )
            extracted += 1
        return extracted

    c1 = _process_shards("train-*.parquet", max_train_val, is_test=False)
    c2 = _process_shards("test-*.parquet", max_test, is_test=True)
    return c1 + c2


def prepare_datasets(sources_dir: str, out_dir: str) -> Dict[str, Any]:
    """Build manifest.csv and extracted 128x128 RGB crops with zero split leakage."""
    os.makedirs(out_dir, exist_ok=True)
    rows: List[Dict[str, str]] = []

    counts_by_extractor = {
        "wipe_puddle": extract_wipe_puddle(sources_dir, out_dir, rows),
        "wipe_spilled_water": extract_wipe_spilled_water(sources_dir, out_dir, rows),
        "flood_detection": extract_flood_detection_test(sources_dir, out_dir, rows),
        "coco128": extract_coco128_objects(sources_dir, out_dir, rows),
        "floor": extract_floor_clutter_objects(sources_dir, out_dir, rows),
        "istd": extract_istd_shadows(sources_dir, out_dir, rows),
    }

    manifest_path = os.path.join(out_dir, "manifest.csv")
    with open(manifest_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=["rel_path", "split", "label", "source", "group_id"]
        )
        writer.writeheader()
        writer.writerows(rows)

    # Verify zero group_id leakage across train/val/test
    split_groups: Dict[str, set[str]] = {"train": set(), "val": set(), "test": set()}
    split_class_counts: Dict[str, Dict[str, int]] = {
        s: {c: 0 for c in CLASSES} for s in ("train", "val", "test")
    }
    source_counts: Dict[str, Dict[str, int]] = {}
    for r in rows:
        sp = r["split"]
        lb = r["label"]
        src = r["source"]
        split_groups[sp].add(r["group_id"])
        split_class_counts[sp][lb] += 1
        source_counts.setdefault(src, {"train": 0, "val": 0, "test": 0})
        source_counts[src][sp] += 1

    leak_tr_va = split_groups["train"] & split_groups["val"]
    leak_tr_te = split_groups["train"] & split_groups["test"]
    leak_va_te = split_groups["val"] & split_groups["test"]
    if leak_tr_va or leak_tr_te or leak_va_te:
        raise RuntimeError(
            f"Split leakage detected: tr_va={leak_tr_va}, tr_te={leak_tr_te}, va_te={leak_va_te}"
        )

    stats = {
        "total_crops": len(rows),
        "extractors": counts_by_extractor,
        "split_class_counts": split_class_counts,
        "source_counts": source_counts,
        "group_leakage_count": 0,
    }
    with open(os.path.join(out_dir, "stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
    return stats


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare 128x128 spill classification dataset.")
    parser.add_argument("--sources", default="/home/researchadmin/Raja/sahay/data/sources")
    parser.add_argument("--out", default="/home/researchadmin/Raja/sahay/data/spill_crops")
    args = parser.parse_args(argv)
    stats = prepare_datasets(args.sources, args.out)
    print(json.dumps(stats, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
