"""tools/label_crops.py - Spill Crop Labeling & Agreement Check Tool (Stage 3 §13.5)

Interactive OpenCV keyboard labeling for floor-change crops:
  1 = liquid
  2 = object
  3 = shadow_light
  0 = skip
Also supports manifest generation and 10%-overlap inter-annotator agreement checks.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
from typing import Dict, List, Optional, Tuple

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None  # type: ignore

KEY_TO_LABEL: Dict[str, str] = {
    "1": "liquid",
    "2": "object",
    "3": "shadow_light",
    "0": "skip",
}


def compute_inter_annotator_agreement(
    labels_a: Dict[str, str], labels_b: Dict[str, str]
) -> Dict[str, float]:
    """Compute exact agreement rate on overlapping labeled crops."""
    common = sorted(set(labels_a.keys()) & set(labels_b.keys()))
    if not common:
        return {"overlap_count": 0, "agreed_count": 0, "agreement": 0.0}
    agreed = sum(1 for k in common if labels_a[k] == labels_b[k])
    return {
        "overlap_count": len(common),
        "agreed_count": agreed,
        "agreement": round(agreed / float(len(common)), 4),
    }


def apply_labels_to_manifest(
    assignments: List[Tuple[str, str]],
    out_dir: str,
    manifest_csv: str,
    copy_files: bool = True,
) -> int:
    """Write labeled crop manifest CSV and optionally copy crops into class subdirs."""
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(os.path.dirname(manifest_csv) or ".", exist_ok=True)
    written = 0
    with open(manifest_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["filename", "label", "source_path"])
        for src_path, label in assignments:
            if label == "skip":
                continue
            cls_dir = os.path.join(out_dir, label)
            os.makedirs(cls_dir, exist_ok=True)
            fname = os.path.basename(src_path)
            dst_path = os.path.join(cls_dir, fname)
            if copy_files and os.path.abspath(src_path) != os.path.abspath(dst_path):
                shutil.copy2(src_path, dst_path)
            writer.writerow([os.path.join(label, fname), label, src_path])
            written += 1
    return written


def label_interactive(crop_paths: List[str], out_dir: str, manifest_csv: str) -> int:
    if cv2 is None:
        raise RuntimeError("cv2 is required for interactive GUI crop labeling")

    assignments: List[Tuple[str, str]] = []
    win = "SAHAY Label Crops (1:liquid 2:object 3:shadow_light 0:skip q:quit)"
    cv2.namedWindow(win)
    try:
        for idx, path in enumerate(crop_paths):
            img = cv2.imread(path)
            if img is None:
                continue
            disp = cv2.resize(img, (384, 384), interpolation=cv2.INTER_NEAREST)
            cv2.putText(
                disp,
                f"{idx + 1}/{len(crop_paths)} {os.path.basename(path)}",
                (8, 24),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (0, 255, 255),
                1,
            )
            cv2.imshow(win, disp)
            while True:
                key_code = cv2.waitKey(0) & 0xFF
                ch = chr(key_code)
                if ch in KEY_TO_LABEL:
                    assignments.append((path, KEY_TO_LABEL[ch]))
                    break
                if ch in ("q", "\x1b"):
                    return apply_labels_to_manifest(assignments, out_dir, manifest_csv)
    finally:
        cv2.destroyWindow(win)

    return apply_labels_to_manifest(assignments, out_dir, manifest_csv)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Label spill crops interactively or verify overlap agreement.")
    parser.add_argument("--input-dir", default="data/spill/crops/unlabeled", help="Directory with crop images")
    parser.add_argument("--out-dir", default="data/spill/labeled", help="Output directory by class")
    parser.add_argument("--manifest", default="data/spill/labeled/manifest.csv", help="Output CSV manifest")
    parser.add_argument("--check-agreement", nargs=2, metavar=("CSV_A", "CSV_B"), help="Compare two label CSVs")
    args = parser.parse_args(argv)

    if args.check_agreement:
        csv_a, csv_b = args.check_agreement
        def _load_map(p: str) -> Dict[str, str]:
            with open(p, "r", encoding="utf-8") as f:
                return {row["filename"]: row["label"] for row in csv.DictReader(f)}
        stats = compute_inter_annotator_agreement(_load_map(csv_a), _load_map(csv_b))
        print(json.dumps(stats, indent=2))
        return 0

    exts = (".png", ".jpg", ".jpeg", ".bmp")
    crops = sorted(
        os.path.join(args.input_dir, fn)
        for fn in os.listdir(args.input_dir)
        if fn.lower().endswith(exts)
    )
    count = label_interactive(crops, args.out_dir, args.manifest)
    print(json.dumps({"labeled_count": count, "manifest": args.manifest}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
