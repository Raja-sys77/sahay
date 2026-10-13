# Team Setup Report — Host-Side Preparation for Phases 2, 3, 4, 5

**Date/time (real, from `date -u`):** Tue Oct 13 04:12:08 UTC 2026
**Phase:** Host-side PREPARATION for Phases 2, 3, 4, and 5 (Board currently unpowered)

## 1. Team Composition & Role Justification
We spawn **5 agents** (at the cap of 5 spawned agents, excluding Orchestrator):

1. **Worker A (`worker_a_bench_harness`):**
   - *Phase 2 Preparation:* Implements benchmark framework.
   - *Ownership:* `config/bench_gates.yaml` (Master Brief gates), `bench/harness.py` (measurements harness with synthetic test mode).
   - *Rule:* Harness contains no hard-coded result. Unmeasured board benchmarks marked `WRITTEN, NOT RUN`.
2. **Worker B (`worker_b_hardware_abstractions`):**
   - *Phase 3 Preparation:* Implements hardware driver interfaces and bringup tools.
   - *Ownership:* `board/hardware/interfaces.py` (abstract classes for Camera, Mic, Speaker, LED, LiDAR, GPIO), `board/hardware/fakes.py` (fake in-memory drivers), `tools/bringup/` standalone scripts.
   - *Rule:* Real hardware drivers only filled when board is powered; host tests use fakes.
3. **Worker C (`worker_c_spatial_grounding`):**
   - *Phase 4 Preparation:* Implements spatial grounding calibration & zone resolution.
   - *Ownership:* `board/grounding/locate.py`, `tools/commission.py`, `tests/test_grounding.py` (tested against synthetic homography & polygon fixtures).
   - *Rule:* Commissioning tool handles offline scan files without physical LiDAR.
4. **Worker D (`worker_d_interaction_adapters`):**
   - *Phase 5 Preparation:* Implements multi-modal input/output adapters.
   - *Ownership:* `board/interaction/voice_kws.py`, `board/interaction/gesture_adapter.py`, `board/interaction/tts_feedback.py`, `tests/test_interaction_adapters.py`.
   - *Rule:* Connects voice/gesture streams to the existing `ConfirmFSM` using mock streams.
5. **Reviewer & Critic (`reviewer_critic`):**
   - *Independent Verification:*
     - Reviewer verifies all host suites pass via terminal `pytest -v`.
     - Re-runs `TEST-T1-SAFETY-01` to ensure no changes weakened the safety invariant.
     - Critic ensures no fabricated board numbers appear and all hardware-dependent artifacts are tagged `WRITTEN, NOT RUN`.

## 2. Filesystem & Merge Mechanism
- All agents operate strictly on the host PC in the `/home/magiclab/raja/Raja/vishy/sahay/` repository.
- Each worker owns non-overlapping files.
- The Orchestrator manages Git staging, commits, and report integration.

## 3. Board Access & Operator
- **No Board Operator.** The board is unpowered.
- All code is pure host-side Python; no SSH commands will be attempted.

## 4. Ownership Map
| Agent | Owned Files |
|---|---|
| Worker A | `config/bench_gates.yaml`, `bench/harness.py`, `tests/test_bench_harness.py` |
| Worker B | `board/hardware/interfaces.py`, `board/hardware/fakes.py`, `tools/bringup/*.py`, `tests/test_hardware_abstractions.py` |
| Worker C | `board/grounding/locate.py`, `tools/commission.py`, `tests/test_grounding.py` |
| Worker D | `board/interaction/voice_kws.py`, `board/interaction/gesture_adapter.py`, `board/interaction/tts_feedback.py`, `tests/test_interaction_adapters.py` |
| Reviewer & Critic | Read-only audit across all test suites, safety invariant re-check, `WRITTEN, NOT RUN` tag audits |
| Orchestrator | `reports/PREP-PHASES-2-5-REPORT.md`, `coordination/*`, overall integration |

## 5. Conflict Resolution Protocol
- Each file has a single owner.
- All modules integrate strictly with the frozen schemas (`common/schemas.py`) and config loader (`common/config.py`).
- Any interaction logic interfaces directly with `board/interaction/confirm_fsm.py` without modifying its core state machine.

---
**Status:** Awaiting human approval ("approved") before spawning agents or writing code.
