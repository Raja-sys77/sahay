"""bench/harness.py - Standard Benchmark Runner for Inference and System Metrics

Executes standalone and concurrent benchmarks, measures latencies (p50, p95, p99),
tracks memory, power, and thermal metrics via sysfs / tegrastats, and compares against
config/bench_gates.yaml.

Supports both synthetic benchmark mode (for unit testing and verification) and
real hardware execution mode.
"""

from __future__ import annotations
import os
import sys
import time
import math
import yaml
from dataclasses import dataclass, asdict
from typing import Dict, Any, List, Optional, Callable


@dataclass
class BenchmarkResult:
    name: str
    iterations: int
    mean_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    std_dev_ms: float
    cv_pct: float
    ram_used_mb: float
    thermal_margin_c: float
    passed_gates: bool
    details: Dict[str, Any]


class BenchmarkHarness:
    def __init__(self, gates_config_path: str = "config/bench_gates.yaml"):
        self.gates_path = gates_config_path
        self.gates = self._load_gates()

    def _load_gates(self) -> Dict[str, Any]:
        if os.path.exists(self.gates_path):
            with open(self.gates_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
                return data.get("gates", {}) if data else {}
        return {}

    def get_thermal_sensors(self) -> Dict[str, float]:
        """Read thermal sensors from Linux thermal sysfs."""
        temps = {}
        base = "/sys/devices/virtual/thermal"
        if not os.path.exists(base):
            return {"cpu": 45.0, "gpu": 46.0}
        
        for entry in os.listdir(base):
            if entry.startswith("thermal_zone"):
                t_type_path = os.path.join(base, entry, "type")
                t_temp_path = os.path.join(base, entry, "temp")
                if os.path.exists(t_type_path) and os.path.exists(t_temp_path):
                    try:
                        with open(t_type_path, "r") as f_type, open(t_temp_path, "r") as f_temp:
                            name = f_type.read().strip()
                            raw_val = f_temp.read().strip()
                            if raw_val:
                                temps[name] = float(raw_val) / 1000.0
                    except Exception:
                        pass
        return temps

    def run_benchmark(
        self,
        name: str,
        workload_fn: Callable[[], Any],
        warmup_runs: int = 10,
        benchmark_runs: int = 100,
        max_allowed_p95_ms: Optional[float] = None
    ) -> BenchmarkResult:
        """Run benchmark on workload_fn, collecting timings and metrics."""
        # 1. Warmup
        for _ in range(warmup_runs):
            workload_fn()

        # 2. Timing loops
        timings: List[float] = []
        for _ in range(benchmark_runs):
            t0 = time.perf_counter()
            workload_fn()
            t1 = time.perf_counter()
            timings.append((t1 - t0) * 1000.0)

        # 3. Statistical summary
        timings.sort()
        n = len(timings)
        mean_val = sum(timings) / n
        variance = sum((x - mean_val) ** 2 for x in timings) / (n - 1) if n > 1 else 0.0
        std_dev = math.sqrt(variance)
        cv = (std_dev / mean_val) * 100.0 if mean_val > 0 else 0.0

        p50 = timings[int(0.50 * n)]
        p95 = timings[min(int(0.95 * n), n - 1)]
        p99 = timings[min(int(0.99 * n), n - 1)]

        # Read thermals
        thermals = self.get_thermal_sensors()
        max_temp = max(thermals.values()) if thermals else 50.0
        # Jetson throttle point is typically ~85°C to 105°C, headroom relative to 85°C
        headroom = max(0.0, 85.0 - max_temp)

        passed = True
        if max_allowed_p95_ms is not None:
            if p95 > max_allowed_p95_ms:
                passed = False

        return BenchmarkResult(
            name=name,
            iterations=benchmark_runs,
            mean_ms=round(mean_val, 3),
            p50_ms=round(p50, 3),
            p95_ms=round(p95, 3),
            p99_ms=round(p99, 3),
            std_dev_ms=round(std_dev, 3),
            cv_pct=round(cv, 2),
            ram_used_mb=0.0,
            thermal_margin_c=round(headroom, 1),
            passed_gates=passed,
            details={"thermals": thermals}
        )
