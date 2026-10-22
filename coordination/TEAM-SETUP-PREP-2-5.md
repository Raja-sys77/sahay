# Team Setup Report — Host-Side Preparation for Phases 2, 3, 4, 5 (Updated)

**Date/time (real):** Tue Oct 13 10:46:00 UTC 2026
**Phase:** Host-side PREPARATION for Phases 2, 3, 4, and 5 (Board unpowered)

## 1. Team Composition & Role Justification (6 Spawned Agents)
Cap raised to **6 spawned agents** (excluding Orchestrator), splitting Reviewer and Critic:

1. **Worker A (`worker_a_bench_harness`):**
   - *Phase 2 Preparation:* Implements benchmark framework.
   - *Ownership:* `config/bench_gates.yaml` (Master Brief gates), `bench/harness.py` (measurement harness with synthetic test mode), `tests/test_bench_harness.py`.
   - *Rule:* Harness contains no hard-coded results. Unmeasured board benchmarks marked `WRITTEN, NOT RUN`.
2. **Worker B (`worker_b_hardware_abstractions`):**
   - *Phase 3 Preparation:* Implements hardware driver interfaces and bringup tools.
   - *Ownership:* `board/hardware/interfaces.py` (abstract classes for Camera, Mic, Speaker, LED, LiDAR, GPIO), `board/hardware/fakes.py` (fake in-memory drivers), `tools/bringup/` standalone scripts, `tests/test_hardware_abstractions.py`.
   - *Order Rule:* **Writes and freezes `board/hardware/` interfaces first before Worker D begins.**
3. **Worker C (`worker_c_spatial_grounding`):**
   - *Phase 4 Preparation:* Implements spatial grounding calibration & zone resolution.
   - *Ownership:* `board/grounding/locate.py`, `tools/commission.py`, `tests/test_grounding.py` (tested against synthetic homography & polygon fixtures).
   - *Rule:* Commissioning tool handles offline scan files without physical LiDAR.
4. **Worker D (`worker_d_interaction_adapters`):**
   - *Phase 5 Preparation:* Implements multi-modal input/output adapters and interaction configuration.
   - *Ownership:* `config/interaction.yaml` (new interaction thresholds, never in `policy.yaml`), `board/interaction/voice_kws.py`, `board/interaction/gesture_adapter.py`, `board/interaction/tts_feedback.py`, `tests/test_interaction_adapters.py`.
   - *Dependency Rule:* Starts only after Worker B freezes hardware interfaces.
   - *Adversarial Input Rule:* Adapter tests must prove that noise, an unknown word, a low-confidence match, or a "no" never produces confirmation; only exact keywords/gestures above thresholds can.
5. **Reviewer (`reviewer`):**
   - *Role:* Independent test execution and completeness verification.
   - *Checks:* Verifies all host test suites pass via terminal `pytest -v`.
6. **Critic (`critic`):**
   - *Role:* Adversarial mutation testing & strict factual auditor.
   - *Checks:* Creates at least one mutation per adapter breaking tests, shows failure, restores clean code; re-runs the three original Phase 1 mutations; verifies everything not run on the board is labeled `WRITTEN, NOT RUN` with zero fake numbers.

## 2. Frozen Interfaces Rule
- All Phase 1 modules are strictly **FROZEN**: `board/policy/engine.py`, `board/interaction/confirm_fsm.py`, `board/actuation/authz.py`, `board/audit/log.py`, `common/schemas.py`, `common/config.py`, `config/policy.yaml`.
- No agent may modify any Phase 1 file; any requested changes must be filed in `coordination/REQUESTS.md`.

## 3. Board Access & Operator
- **No Board Operator.** The board is unpowered.
- All code is pure host-side Python; no SSH commands will be attempted.

## 4. Ownership Map
| Agent | Owned Files |
|---|---|
| Worker A | `config/bench_gates.yaml`, `bench/harness.py`, `tests/test_bench_harness.py` |
| Worker B | `board/hardware/interfaces.py`, `board/hardware/fakes.py`, `tools/bringup/*.py`, `tests/test_hardware_abstractions.py` |
| Worker C | `board/grounding/locate.py`, `tools/commission.py`, `tests/test_grounding.py` |
| Worker D | `config/interaction.yaml`, `board/interaction/voice_kws.py`, `board/interaction/gesture_adapter.py`, `board/interaction/tts_feedback.py`, `tests/test_interaction_adapters.py` |
| Reviewer | Read-only audit across all test suites |
| Critic | Adversarial mutations on adapters + Phase 1 mutation re-run + `WRITTEN, NOT RUN` audits |
| Orchestrator | `reports/PREP-PHASES-2-5-REPORT.md`, `coordination/*`, overall integration |

---
**Status:** Approved by human. Executing.
