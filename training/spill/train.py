"""training/spill/train.py - Train MobileNetV3-Small 3-Class Spill Classifier

Two-stage AdamW training on GPU:
  Stage 1: Train classifier head only (lr=1e-3, 5 epochs)
  Stage 2: Fine-tune full network (lr=1e-4, 20 epochs)
Uses class-balanced WeightedRandomSampler and 128x128 ImageNet normalization.
Evaluates on held-out test set + evening-light domain shift test slice, logging
per-class precision/recall/F1, confusion matrix, explicit failure cases,
low-confidence (< 0.6) examples, and blank/saturated frame behavior.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from sklearn.metrics import classification_report, confusion_matrix
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, WeightedRandomSampler
from torchvision import models

from training.spill.dataset import (
    CLASSES,
    IMAGENET_MEAN,
    IMAGENET_STD,
    SpillCropDataset,
    build_transforms,
)


def build_model(num_classes: int = 3, pretrained: bool = True) -> nn.Module:
    weights = models.MobileNet_V3_Small_Weights.IMAGENET1K_V1 if pretrained else None
    model = models.mobilenet_v3_small(weights=weights)
    in_features = model.classifier[-1].in_features
    model.classifier[-1] = nn.Linear(in_features, num_classes)
    return model


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


@torch.no_grad()
def evaluate_loader(
    model: nn.Module,
    loader: DataLoader,
    device: torch.device,
    dataset: SpillCropDataset,
    min_conf: float = 0.6,
) -> Dict[str, Any]:
    model.eval()
    criterion = nn.CrossEntropyLoss()
    total_loss = 0.0
    all_preds: List[int] = []
    all_targets: List[int] = []
    all_probs: List[List[float]] = []

    for x, y in loader:
        x = x.to(device)
        y = y.to(device)
        logits = model(x)
        loss = criterion(logits, y)
        total_loss += float(loss.item()) * x.size(0)
        probs = torch.softmax(logits, dim=-1).cpu().numpy()
        preds = np.argmax(probs, axis=-1)
        all_preds.extend(preds.tolist())
        all_targets.extend(y.cpu().numpy().tolist())
        all_probs.extend(probs.tolist())

    n = max(1, len(all_targets))
    acc = float(np.mean(np.array(all_preds) == np.array(all_targets)))
    report = classification_report(
        all_targets,
        all_preds,
        labels=[0, 1, 2],
        target_names=CLASSES,
        output_dict=True,
        zero_division=0,
    )
    cm = confusion_matrix(all_targets, all_preds, labels=[0, 1, 2]).tolist()

    # Collect explicit failure cases and low-confidence (< min_conf) cases
    failures: List[Dict[str, Any]] = []
    low_conf: List[Dict[str, Any]] = []
    for idx, (pred, target, prob_vec) in enumerate(zip(all_preds, all_targets, all_probs)):
        _, _, source, rel_path = dataset.samples[idx]
        max_p = float(max(prob_vec))
        entry = {
            "sample": rel_path,
            "source": source,
            "true_label": CLASSES[target],
            "pred_label": CLASSES[pred],
            "max_prob": round(max_p, 4),
            "probs": {CLASSES[c]: round(float(prob_vec[c]), 4) for c in range(len(CLASSES))},
        }
        if pred != target and len(failures) < 25:
            failures.append(entry)
        if max_p < min_conf and len(low_conf) < 25:
            low_conf.append(entry)

    return {
        "count": len(all_targets),
        "loss": round(total_loss / n, 4),
        "accuracy": round(acc, 4),
        "macro_f1": round(float(report["macro avg"]["f1-score"]), 4),
        "per_class": {
            cls_name: {
                "precision": round(float(report[cls_name]["precision"]), 4),
                "recall": round(float(report[cls_name]["recall"]), 4),
                "f1": round(float(report[cls_name]["f1-score"]), 4),
                "support": int(report[cls_name]["support"]),
            }
            for cls_name in CLASSES
        },
        "confusion_matrix": cm,
        "low_confidence_count": int(sum(1 for p in all_probs if max(p) < min_conf)),
        "failure_cases": failures,
        "low_confidence_cases": low_conf,
    }


@torch.no_grad()
def evaluate_edge_frames(model: nn.Module, device: torch.device, min_conf: float = 0.6) -> List[Dict[str, Any]]:
    """Evaluate blank black, blank white, and saturated solid frames."""
    model.eval()
    mean = torch.tensor(IMAGENET_MEAN, device=device).view(1, 3, 1, 1)
    std = torch.tensor(IMAGENET_STD, device=device).view(1, 3, 1, 1)

    cases = {
        "blank_black": np.zeros((128, 128, 3), dtype=np.float32),
        "blank_white": np.ones((128, 128, 3), dtype=np.float32),
        "saturated_red": np.stack(
            [np.ones((128, 128), dtype=np.float32), np.zeros((128, 128), dtype=np.float32), np.zeros((128, 128), dtype=np.float32)],
            axis=-1,
        ),
        "saturated_blue": np.stack(
            [np.zeros((128, 128), dtype=np.float32), np.zeros((128, 128), dtype=np.float32), np.ones((128, 128), dtype=np.float32)],
            axis=-1,
        ),
    }

    results: List[Dict[str, Any]] = []
    for name, arr in cases.items():
        t = torch.from_numpy(arr.transpose(2, 0, 1)).unsqueeze(0).to(device)
        t_norm = (t - mean) / std
        probs = torch.softmax(model(t_norm), dim=-1).squeeze(0).cpu().numpy()
        best_idx = int(np.argmax(probs))
        best_prob = float(probs[best_idx])
        results.append(
            {
                "case": name,
                "raw_pred": CLASSES[best_idx],
                "effective_kind": CLASSES[best_idx] if best_prob >= min_conf else "unknown",
                "max_prob": round(best_prob, 4),
                "probs": {CLASSES[c]: round(float(probs[c]), 4) for c in range(len(CLASSES))},
            }
        )
    return results


def train_and_evaluate(
    data_dir: str,
    model_dir: str,
    results_dir: str,
    epochs_stage1: int = 5,
    epochs_stage2: int = 20,
    batch_size: int = 64,
    seed: int = 42,
) -> Dict[str, Any]:
    torch.manual_seed(seed)
    np.random.seed(seed)

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU is required for remote spill training")
    device = torch.device("cuda")
    gpu_name = torch.cuda.get_device_name(0)

    train_ds = SpillCropDataset(data_dir, "train", transform=build_transforms(is_train=True))
    val_ds = SpillCropDataset(data_dir, "val", transform=build_transforms(is_train=False))
    test_ds = SpillCropDataset(data_dir, "test", transform=build_transforms(is_train=False))
    test_evening_ds = SpillCropDataset(
        data_dir, "test", transform=build_transforms(is_train=False), evening_shift=True
    )

    sampler = WeightedRandomSampler(
        weights=train_ds.sample_weights(),
        num_samples=len(train_ds),
        replacement=True,
    )
    train_loader = DataLoader(train_ds, batch_size=batch_size, sampler=sampler, num_workers=4, pin_memory=True)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=4, pin_memory=True)
    test_loader = DataLoader(test_ds, batch_size=batch_size, shuffle=False, num_workers=4, pin_memory=True)
    test_evening_loader = DataLoader(
        test_evening_ds, batch_size=batch_size, shuffle=False, num_workers=4, pin_memory=True
    )

    model = build_model(num_classes=len(CLASSES), pretrained=True).to(device)
    criterion = nn.CrossEntropyLoss()

    os.makedirs(model_dir, exist_ok=True)
    os.makedirs(results_dir, exist_ok=True)
    ckpt_path = os.path.join(model_dir, "spill_cls.pt")
    meta_path = os.path.join(model_dir, "spill_cls_meta.json")

    history: List[Dict[str, Any]] = []
    best_val_f1 = -1.0
    best_epoch = 0

    def _run_epochs(stage_name: str, n_epochs: int, optimizer: torch.optim.Optimizer, start_ep: int) -> int:
        nonlocal best_val_f1, best_epoch
        ep = start_ep
        for _ in range(n_epochs):
            ep += 1
            model.train()
            tr_loss = 0.0
            tr_correct = 0
            tr_total = 0
            t0 = time.perf_counter()
            for x, y in train_loader:
                x = x.to(device, non_blocking=True)
                y = y.to(device, non_blocking=True)
                optimizer.zero_grad()
                logits = model(x)
                loss = criterion(logits, y)
                loss.backward()
                optimizer.step()
                tr_loss += float(loss.item()) * x.size(0)
                tr_correct += int((logits.argmax(dim=-1) == y).sum().item())
                tr_total += int(x.size(0))

            val_metrics = evaluate_loader(model, val_loader, device, val_ds)
            dt = time.perf_counter() - t0
            rec = {
                "epoch": ep,
                "stage": stage_name,
                "train_loss": round(tr_loss / max(1, tr_total), 4),
                "train_acc": round(tr_correct / max(1, tr_total), 4),
                "val_loss": val_metrics["loss"],
                "val_acc": val_metrics["accuracy"],
                "val_macro_f1": val_metrics["macro_f1"],
                "epoch_s": round(dt, 2),
            }
            history.append(rec)
            print(json.dumps(rec), flush=True)

            if val_metrics["macro_f1"] >= best_val_f1:
                best_val_f1 = val_metrics["macro_f1"]
                best_epoch = ep
                torch.save(
                    {
                        "state_dict": model.state_dict(),
                        "classes": CLASSES,
                        "input_size": 128,
                        "best_epoch": best_epoch,
                        "best_val_macro_f1": best_val_f1,
                    },
                    ckpt_path,
                )
        return ep

    # Stage 1: freeze backbone, train head
    for param in model.features.parameters():
        param.requires_grad = False
    opt1 = torch.optim.AdamW(model.classifier.parameters(), lr=1e-3, weight_decay=1e-4)
    ep_cur = _run_epochs("stage1_head", epochs_stage1, opt1, 0)

    # Stage 2: unfreeze all, fine-tune full network
    for param in model.parameters():
        param.requires_grad = True
    opt2 = torch.optim.AdamW(model.parameters(), lr=1e-4, weight_decay=1e-4)
    _run_epochs("stage2_full", epochs_stage2, opt2, ep_cur)

    # Load best checkpoint for held-out evaluation
    ckpt = torch.load(ckpt_path, map_location=device)
    model.load_state_dict(ckpt["state_dict"])

    test_metrics = evaluate_loader(model, test_loader, device, test_ds)
    evening_metrics = evaluate_loader(model, test_evening_loader, device, test_evening_ds)
    edge_metrics = evaluate_edge_frames(model, device)

    train_log = {
        "architecture": "mobilenet_v3_small",
        "weights": "IMAGENET1K_V1",
        "device": gpu_name,
        "torch_version": torch.__version__,
        "seed": seed,
        "batch_size": batch_size,
        "epochs_stage1": epochs_stage1,
        "epochs_stage2": epochs_stage2,
        "dataset_counts": {
            "train": train_ds.class_counts(),
            "val": val_ds.class_counts(),
            "test": test_ds.class_counts(),
        },
        "best_epoch": best_epoch,
        "best_val_macro_f1": best_val_f1,
        "history": history,
    }
    with open(os.path.join(results_dir, "spill_train_log.json"), "w", encoding="utf-8") as f:
        json.dump(train_log, f, indent=2)

    eval_report = {
        "model": "mobilenet_v3_small",
        "classes": CLASSES,
        "cls_min_conf": 0.6,
        "device": gpu_name,
        "best_epoch": best_epoch,
        "held_out_test": test_metrics,
        "evening_light_domain_shift_test": evening_metrics,
        "edge_cases": edge_metrics,
    }
    with open(os.path.join(results_dir, "spill_cls_eval.json"), "w", encoding="utf-8") as f:
        json.dump(eval_report, f, indent=2)

    meta = {
        "architecture": "mobilenet_v3_small",
        "weights": "MobileNet_V3_Small_Weights.IMAGENET1K_V1",
        "classes": CLASSES,
        "input_shape": [1, 3, 128, 128],
        "output_shape": [1, 3],
        "normalization": {"mean": list(IMAGENET_MEAN), "std": list(IMAGENET_STD)},
        "cls_min_conf": 0.6,
        "best_epoch": best_epoch,
        "best_val_macro_f1": best_val_f1,
        "test_accuracy": test_metrics["accuracy"],
        "test_macro_f1": test_metrics["macro_f1"],
        "pt_sha256": _sha256(ckpt_path),
    }
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    return eval_report


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Train MobileNetV3-Small spill classifier.")
    parser.add_argument("--data-dir", default="/home/researchadmin/Raja/sahay/data/spill_crops")
    parser.add_argument("--model-dir", default="/home/researchadmin/Raja/sahay/models/spill")
    parser.add_argument("--results-dir", default="/home/researchadmin/Raja/sahay/results")
    parser.add_argument("--epochs-stage1", type=int, default=5)
    parser.add_argument("--epochs-stage2", type=int, default=20)
    parser.add_argument("--batch-size", type=int, default=64)
    args = parser.parse_args(argv)

    report = train_and_evaluate(
        data_dir=args.data_dir,
        model_dir=args.model_dir,
        results_dir=args.results_dir,
        epochs_stage1=args.epochs_stage1,
        epochs_stage2=args.epochs_stage2,
        batch_size=args.batch_size,
    )
    print(json.dumps({"test_accuracy": report["held_out_test"]["accuracy"], "test_macro_f1": report["held_out_test"]["macro_f1"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
