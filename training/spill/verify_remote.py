"""training/spill/verify_remote.py - End-to-end Remote ONNX & SpillClassifier Verification"""

from __future__ import annotations

import argparse
import json
import os
from typing import List, Optional
import numpy as np
import onnxruntime as ort
import torch

from training.spill.dataset import CLASSES, SpillCropDataset, build_transforms
from training.spill.train import build_model


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Verify exported ONNX spill classifier against PyTorch.")
    parser.add_argument("--pt", default="/home/researchadmin/Raja/sahay/models/spill/spill_cls.pt")
    parser.add_argument("--onnx", default="/home/researchadmin/Raja/sahay/models/spill/spill_cls.onnx")
    parser.add_argument("--data-dir", default="/home/researchadmin/Raja/sahay/data/spill_crops")
    args = parser.parse_args(argv)

    ckpt = torch.load(args.pt, map_location="cpu")
    model = build_model(num_classes=len(CLASSES), pretrained=False)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()

    sess = ort.InferenceSession(args.onnx, providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name

    ds = SpillCropDataset(args.data_dir, "test", transform=build_transforms(is_train=False))
    correct = 0
    max_diff = 0.0
    for i in range(len(ds)):
        x, y = ds[i]
        with torch.no_grad():
            pt_out = model(x.unsqueeze(0)).numpy()
        ort_out = sess.run(None, {in_name: x.unsqueeze(0).numpy()})[0]
        diff = float(np.max(np.abs(pt_out - ort_out)))
        max_diff = max(max_diff, diff)
        if int(np.argmax(ort_out)) == y:
            correct += 1

    print(
        json.dumps(
            {
                "checked": len(ds),
                "onnx_accuracy": round(correct / max(1, len(ds)), 4),
                "max_abs_diff": max_diff,
                "onnx_exists": os.path.exists(args.onnx),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
