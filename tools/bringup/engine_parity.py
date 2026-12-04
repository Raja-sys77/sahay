#!/usr/bin/env python3
"""tools/bringup/engine_parity.py - Compare a TensorRT engine with its ONNX model on this machine.

Runs the engine through board.vision.trt_runner.TrtRunner (the code path p_vision uses) and the
ONNX model through ONNX Runtime CPU on the same inputs, and records output differences and
latency. Inputs: N seeded uniform-random tensors, plus one real image if --image is given
(resized to the engine input; raw 0-255 BGR for YOLOX, as board/vision/person.py feeds it).
Writes results/engine_parity_<engine name>_<UTC time>.json.

  python3 tools/bringup/engine_parity.py --engine models/yolox/yolox_nano_416_fp16.engine \
      --onnx models/yolox/yolox_nano.onnx --image evidence/captures/sample_camera_frame.jpg
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import socket
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, List

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from board.vision.trt_runner import TrtRunner  # noqa: E402


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _pct(xs: List[float], q: float) -> float:
    return round(float(np.percentile(np.asarray(xs), q)), 3)


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--engine", required=True)
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--n", type=int, default=20, help="random inputs")
    ap.add_argument("--warmup", type=int, default=5)
    ap.add_argument("--image", default=None)
    ap.add_argument("--max-abs-diff", type=float, default=None,
                    help="optional pass gate on max |trt - onnx| over all outputs")
    ap.add_argument("--out-dir", default="results")
    args = ap.parse_args(argv)

    import onnxruntime as ort  # type: ignore

    runner = TrtRunner(args.engine)
    shape = runner.input_shape
    sess = ort.InferenceSession(args.onnx, providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name

    rng = np.random.default_rng(0)
    inputs: List[Dict[str, Any]] = [
        {"kind": f"random_{i}", "x": rng.uniform(0.0, 255.0, shape).astype(np.float32)} for i in range(args.n)
    ]
    if args.image:
        import cv2  # type: ignore

        img = cv2.imread(args.image)
        if img is None:
            print(f"ERROR: cannot read {args.image}", file=sys.stderr)
            return 2
        x = cv2.resize(img, (shape[3], shape[2])).astype(np.float32).transpose(2, 0, 1)[None]
        inputs.append({"kind": "image", "x": np.ascontiguousarray(x)})

    for _ in range(args.warmup):
        runner.infer(inputs[0]["x"])

    trt_ms: List[float] = []
    ort_ms: List[float] = []
    per_input: List[Dict[str, Any]] = []
    for item in inputs:
        t0 = time.perf_counter()
        y_trt = runner.infer(item["x"]).astype(np.float32)
        trt_ms.append((time.perf_counter() - t0) * 1000.0)
        t0 = time.perf_counter()
        y_ort = np.asarray(sess.run(None, {in_name: item["x"]})[0], dtype=np.float32)
        ort_ms.append((time.perf_counter() - t0) * 1000.0)
        d = np.abs(y_trt - y_ort)
        per_input.append({
            "input": item["kind"],
            "max_abs_diff": float(d.max()),
            "mean_abs_diff": float(d.mean()),
            "corr": float(np.corrcoef(y_trt.ravel(), y_ort.ravel())[0, 1]),
        })
    runner.close()

    max_diff = max(r["max_abs_diff"] for r in per_input)
    out: Dict[str, Any] = {
        "check": "engine_parity",
        "platform": "jetson" if os.path.exists("/etc/nv_tegra_release") else "lab-pc",
        "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "host": socket.gethostname(),
        "uname": " ".join(platform.uname()),
        "engine": {"path": os.path.abspath(args.engine), "sha256": _sha256(args.engine), "input_shape": list(shape)},
        "onnx": {"path": os.path.abspath(args.onnx), "sha256": _sha256(args.onnx), "provider": sess.get_providers()},
        "runner": "board.vision.trt_runner.TrtRunner (cuda-python driver API)",
        "latency_note": "trt_ms = host->device copy + execute + device->host copy for one input; excludes pre/post-processing",
        "trt_ms": {"p50": _pct(trt_ms, 50), "p95": _pct(trt_ms, 95), "n": len(trt_ms)},
        "onnx_cpu_ms": {"p50": _pct(ort_ms, 50), "p95": _pct(ort_ms, 95), "n": len(ort_ms)},
        "max_abs_diff": max_diff,
        "min_corr": min(r["corr"] for r in per_input),
        "per_input": per_input,
    }
    if os.path.exists("/etc/nv_tegra_release"):
        with open("/etc/nv_tegra_release", encoding="utf-8") as f:
            out["nv_tegra_release"] = f.readline().strip()
    if args.max_abs_diff is not None:
        out["gate_max_abs_diff"] = args.max_abs_diff
        out["parity_passed"] = bool(max_diff <= args.max_abs_diff)

    os.makedirs(args.out_dir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    name = os.path.splitext(os.path.basename(args.engine))[0]
    path = os.path.join(args.out_dir, f"engine_parity_{name}_{stamp}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
        f.write("\n")
    print(json.dumps({k: out[k] for k in ("platform", "trt_ms", "onnx_cpu_ms", "max_abs_diff", "min_corr")}, indent=2))
    print(f"wrote {os.path.abspath(path)}")
    return 0 if out.get("parity_passed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
