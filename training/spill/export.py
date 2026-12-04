"""training/spill/export.py - Export spill_cls.pt to ONNX (opset 17) and Verify Parity

Exports static (1, 3, 128, 128) -> (1, 3) ONNX model and runs full ONNXRuntime
vs PyTorch logit and softmax-probability parity checks across the held-out test set
(max_abs_diff < 5e-4, max_prob_abs_diff < 1e-4, argmax_agreement == 1.0),
latency measurement, and SHA-256 recording.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from typing import Any, Dict, List, Optional
import numpy as np
import onnx
import onnxruntime as ort
import torch
from torch.utils.data import DataLoader

from training.spill.dataset import CLASSES, SpillCropDataset, build_transforms
from training.spill.train import build_model


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def export_and_verify(
    pt_path: str,
    onnx_path: str,
    meta_path: str,
    data_dir: str,
    verify_json_path: str,
) -> Dict[str, Any]:
    device = torch.device("cpu")
    ckpt = torch.load(pt_path, map_location=device)
    model = build_model(num_classes=len(CLASSES), pretrained=False)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()

    example_input = torch.randn(1, 3, 128, 128, dtype=torch.float32)
    os.makedirs(os.path.dirname(onnx_path), exist_ok=True)
    torch.onnx.export(
        model,
        example_input,
        onnx_path,
        export_params=True,
        opset_version=17,
        do_constant_folding=True,
        input_names=["input"],
        output_names=["logits"],
        dynamo=False,
    )

    onnx_model = onnx.load(onnx_path)
    onnx.checker.check_model(onnx_model)

    sess = ort.InferenceSession(onnx_path, providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name
    in_shape = sess.get_inputs()[0].shape
    out_shape = sess.get_outputs()[0].shape

    test_ds = SpillCropDataset(data_dir, "test", transform=build_transforms(is_train=False))
    test_loader = DataLoader(test_ds, batch_size=1, shuffle=False)

    max_abs_diff = 0.0
    max_prob_abs_diff = 0.0
    mean_abs_diffs: List[float] = []
    latencies_ms: List[float] = []
    agree_count = 0

    def _softmax_np(logits: np.ndarray) -> np.ndarray:
        shifted = logits - np.max(logits, axis=-1, keepdims=True)
        exp = np.exp(shifted)
        return exp / np.sum(exp, axis=-1, keepdims=True)

    with torch.no_grad():
        for x, _ in test_loader:
            pt_logits = model(x).numpy()
            x_np = x.numpy().astype(np.float32)
            t0 = time.perf_counter()
            ort_logits = sess.run(None, {in_name: x_np})[0]
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)

            diff = float(np.max(np.abs(pt_logits - ort_logits)))
            if diff > max_abs_diff:
                max_abs_diff = diff
            prob_diff = float(np.max(np.abs(_softmax_np(pt_logits) - _softmax_np(ort_logits))))
            if prob_diff > max_prob_abs_diff:
                max_prob_abs_diff = prob_diff
            mean_abs_diffs.append(float(np.mean(np.abs(pt_logits - ort_logits))))
            if int(np.argmax(pt_logits)) == int(np.argmax(ort_logits)):
                agree_count += 1

    n_test = len(test_ds)
    pt_sha = _sha256(pt_path)
    onnx_sha = _sha256(onnx_path)

    report = {
        "onnx_path": onnx_path,
        "opset_version": 17,
        "input_shape": in_shape,
        "output_shape": out_shape,
        "test_samples_checked": n_test,
        "max_abs_diff": max_abs_diff,
        "max_prob_abs_diff": max_prob_abs_diff,
        "mean_abs_diff": float(np.mean(mean_abs_diffs)) if mean_abs_diffs else 0.0,
        "argmax_agreement": round(agree_count / max(1, n_test), 6),
        "parity_passed": bool(max_abs_diff < 5e-4 and max_prob_abs_diff < 1e-4 and agree_count == n_test),
        "ort_cpu_latency_ms": {
            "mean": round(float(np.mean(latencies_ms)), 3) if latencies_ms else 0.0,
            "p50": round(float(np.percentile(latencies_ms, 50)), 3) if latencies_ms else 0.0,
            "p95": round(float(np.percentile(latencies_ms, 95)), 3) if latencies_ms else 0.0,
        },
        "sha256": {
            "spill_cls.pt": pt_sha,
            "spill_cls.onnx": onnx_sha,
        },
    }

    os.makedirs(os.path.dirname(verify_json_path), exist_ok=True)
    with open(verify_json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    if os.path.exists(meta_path):
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        meta["onnx_sha256"] = onnx_sha
        meta["opset_version"] = 17
        meta["max_abs_diff"] = max_abs_diff
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)

    if not report["parity_passed"]:
        raise RuntimeError(
            f"ONNX parity check failed: max_abs_diff={max_abs_diff}, max_prob_abs_diff={max_prob_abs_diff}, agree={agree_count}/{n_test}"
        )
    return report


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Export spill_cls.pt to ONNX opset 17 & verify.")
    parser.add_argument("--pt", default="/home/researchadmin/Raja/sahay/models/spill/spill_cls.pt")
    parser.add_argument("--onnx", default="/home/researchadmin/Raja/sahay/models/spill/spill_cls.onnx")
    parser.add_argument("--meta", default="/home/researchadmin/Raja/sahay/models/spill/spill_cls_meta.json")
    parser.add_argument("--data-dir", default="/home/researchadmin/Raja/sahay/data/spill_crops")
    parser.add_argument("--out-json", default="/home/researchadmin/Raja/sahay/results/spill_onnx_verify.json")
    args = parser.parse_args(argv)

    report = export_and_verify(args.pt, args.onnx, args.meta, args.data_dir, args.out_json)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
