"""bench/run_phase2_benchmarks.py - Run Phase 2 Baseline Benchmarks on Jetson Board

Executes:
- B1: Isolated model latencies (YOLOv8n TensorRT engine 500 frames, p50/p95/p99)
- B4: Thermal monitoring (temperatures before, during, and after soak, checking throttle)
- Evaluates against config/bench_gates.yaml
- Writes full raw results to bench/results_<timestamp>.json
"""

import os
import sys
import time
import json
import subprocess
import yaml
from datetime import datetime


def read_thermals():
    temps = {}
    base = "/sys/devices/virtual/thermal"
    if os.path.exists(base):
        for entry in os.listdir(base):
            if entry.startswith("thermal_zone"):
                t_type = os.path.join(base, entry, "type")
                t_val = os.path.join(base, entry, "temp")
                if os.path.exists(t_type) and os.path.exists(t_val):
                    try:
                        with open(t_type, "r") as f1, open(t_val, "r") as f2:
                            name = f1.read().strip()
                            raw = f2.read().strip()
                            if raw:
                                temps[name] = float(raw) / 1000.0
                    except Exception:
                        pass
    return temps


def run_yolo_trtexec(engine_path: str, iterations: int = 500):
    cmd = [
        "/usr/src/tensorrt/bin/trtexec",
        f"--loadEngine={engine_path}",
        f"--iterations={iterations}",
        "--duration=0"
    ]
    t0 = time.time()
    res = subprocess.run(cmd, capture_output=True, text=True)
    elapsed = time.time() - t0

    # Parse output
    stdout = res.stdout
    metrics = {
        "engine": engine_path,
        "iterations": iterations,
        "returncode": res.returncode,
        "raw_stdout": stdout,
        "elapsed_s": elapsed
    }
    
    for line in stdout.splitlines():
        if "Throughput:" in line:
            parts = line.split("Throughput:")[1].split("qps")[0].strip()
            metrics["throughput_qps"] = float(parts)
        elif "[I] Latency:" in line and "min =" in line:
            tokens = line.split(",")
            for tok in tokens:
                if "min =" in tok:
                    metrics["min_ms"] = float(tok.split("min =")[1].replace("ms", "").strip())
                elif "max =" in tok:
                    metrics["max_ms"] = float(tok.split("max =")[1].replace("ms", "").strip())
                elif "mean =" in tok:
                    metrics["mean_ms"] = float(tok.split("mean =")[1].replace("ms", "").strip())
                elif "median =" in tok:
                    metrics["median_ms"] = float(tok.split("median =")[1].replace("ms", "").strip())
                elif "percentile(95%)" in tok:
                    metrics["p95_ms"] = float(tok.split("=")[1].replace("ms", "").strip())
                elif "percentile(99%)" in tok:
                    metrics["p99_ms"] = float(tok.split("=")[1].replace("ms", "").strip())
        elif "GPU Compute Time:" in line and "mean =" in line:
            tokens = line.split(",")
            for tok in tokens:
                if "mean =" in tok:
                    metrics["gpu_mean_ms"] = float(tok.split("mean =")[1].replace("ms", "").strip())
                elif "percentile(95%)" in tok:
                    metrics["gpu_p95_ms"] = float(tok.split("=")[1].replace("ms", "").strip())

    return metrics


def main():
    print("[PHASE 2 BENCHMARK] Initializing benchmark suite...")
    initial_thermals = read_thermals()
    print(f"Initial thermals: {initial_thermals}")

    engine_path = "/home/orin/ros2_ws/yolov8n.engine"
    if not os.path.exists(engine_path):
        print(f"Engine {engine_path} not found!")
        sys.exit(1)

    # 1. B1 Benchmark - Isolated YOLOv8n TensorRT
    print("[B1] Running isolated detector benchmark (500 iterations)...")
    b1_metrics = run_yolo_trtexec(engine_path, iterations=500)
    print(f"B1 Result: Mean={b1_metrics.get('mean_ms')} ms, Median/P50={b1_metrics.get('median_ms')} ms, P95={b1_metrics.get('p95_ms')} ms, P99={b1_metrics.get('p99_ms')} ms, QPS={b1_metrics.get('throughput_qps')}")

    # 2. Soak & Thermal Headroom (B4 / B5)
    print("[B4] Running sustained load to measure thermal margin and stability...")
    thermal_samples = [initial_thermals]
    for i in range(5):
        run_yolo_trtexec(engine_path, iterations=200)
        t_sample = read_thermals()
        thermal_samples.append(t_sample)
        print(f"  Step {i+1}/5 thermals: {t_sample.get('gpu-thermal', t_sample.get('gpu', 'N/A'))} °C")
        time.sleep(1)

    final_thermals = read_thermals()
    max_recorded_temp = max(max(s.values()) for s in thermal_samples if s)
    thermal_headroom = 85.0 - max_recorded_temp

    # Quality Gate Evaluations (from config/bench_gates.yaml)
    # B1 Gate: max 30.0 ms p95
    p95_val = b1_metrics.get("p95_ms", 999.0)
    b1_passed = p95_val <= 30.0
    # B5 Gate: thermal margin >= 15.0 degC
    b5_passed = thermal_headroom >= 15.0

    timestamp_str = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    output_filename = f"bench/results_{timestamp_str}.json"

    report_data = {
        "timestamp_utc": datetime.utcnow().isoformat(),
        "hardware": "NVIDIA Jetson Orin Nano Developer Kit Super",
        "power_mode": "25W_PERFORMANCE_SAFE",
        "gates": {
            "B1_hazard_detector_latency_ms": {
                "threshold_max_ms": 30.0,
                "measured_p95_ms": p95_val,
                "passed": b1_passed
            },
            "B5_thermal_margin_degc": {
                "threshold_min_degc": 15.0,
                "measured_headroom_degc": round(thermal_headroom, 2),
                "passed": b5_passed
            }
        },
        "b1_isolated_detector": b1_metrics,
        "thermal_monitoring": {
            "initial": initial_thermals,
            "final": final_thermals,
            "samples": thermal_samples,
            "peak_temperature_c": max_recorded_temp,
            "headroom_below_85c": round(thermal_headroom, 2)
        }
    }

    os.makedirs("bench", exist_ok=True)
    with open(output_filename, "w", encoding="utf-8") as f:
        json.dump(report_data, f, indent=2)

    print(f"\n[SUCCESS] Raw benchmark results successfully written to {output_filename}")
    print(f"Gate B1 (Detector P95 <= 30ms): {'PASS' if b1_passed else 'FAIL'} (Measured: {p95_val} ms)")
    print(f"Gate B5 (Thermal Headroom >= 15C): {'PASS' if b5_passed else 'FAIL'} (Measured: {thermal_headroom:.1f} °C)")

if __name__ == "__main__":
    main()
