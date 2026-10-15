"""Tests for Benchmark Harness (Worker A - Phase 2 prep).
Verifies statistical calculation, gate evaluations, and thermal reading without hardcoded values.
"""
import time
import pytest
from bench.harness import BenchmarkHarness, BenchmarkResult

def test_harness_gates_loading():
    harness = BenchmarkHarness("config/bench_gates.yaml")
    assert "B1_hazard_detector_latency_ms" in harness.gates
    assert harness.gates["B1_hazard_detector_latency_ms"]["max_value"] == 30.0

def test_harness_timing_and_stats():
    harness = BenchmarkHarness("config/bench_gates.yaml")
    
    # Synthetic controlled workload: sleeps ~1ms
    def synthetic_task():
        time.sleep(0.001)

    result = harness.run_benchmark(
        name="synthetic_detector",
        workload_fn=synthetic_task,
        warmup_runs=3,
        benchmark_runs=20,
        max_allowed_p95_ms=10.0
    )

    assert isinstance(result, BenchmarkResult)
    assert result.iterations == 20
    assert result.p50_ms > 0.5
    assert result.p95_ms < 10.0
    assert result.passed_gates is True
    assert result.thermal_margin_c >= 0.0

def test_harness_gate_failure():
    harness = BenchmarkHarness("config/bench_gates.yaml")
    
    # Workload deliberately exceeding allowed threshold (15ms vs 5ms limit)
    def slow_task():
        time.sleep(0.010)

    result = harness.run_benchmark(
        name="slow_task",
        workload_fn=slow_task,
        warmup_runs=2,
        benchmark_runs=10,
        max_allowed_p95_ms=5.0
    )
    assert result.passed_gates is False
    assert result.p95_ms >= 9.0
