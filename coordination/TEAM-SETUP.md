# Team Setup Report — Phase 1 (Core Logic)

**Date/time (real):** Mon Oct 12 17:54:00 UTC 2026
**Phase:** Phase 1 — Core logic: schemas, config, policy engine, confirm state machine, safety test

## 1. Team Composition & Role Justification
We intend to spawn **5 agents** (respecting the 5-spawned-agent cap, excluding Orchestrator):

1. **Worker A (`worker_a_schema_config`):** 
   - *Role:* Implements shared interfaces and configuration loaders.
   - *Ownership:* `common/schemas.py`, `common/config.py`, `config/*.yaml`, `tests/test_config.py`.
   - *Timing:* **Must finish and freeze first.**
2. **Worker B (`worker_b_policy_engine`):**
   - *Role:* Implements severity policy evaluation logic and pure decision table.
   - *Ownership:* `board/policy/engine.py`, `tests/test_policy.py` (covering `TEST-T2-NOPROMPT-04`, `TEST-POLICY-PURE-06`, `TEST-SUPPRESS-08`, `TEST-EXCLUSION-09`).
   - *Timing:* Starts after Worker A's interface is frozen.
3. **Worker C (`worker_c_interaction_authz`):**
   - *Role:* Implements interaction FSM, authorization tokens, standin actuator, and audit log.
   - *Ownership:* `board/interaction/confirm_fsm.py`, `board/actuation/authz.py`, `board/audit/log.py`, `board/actuation/standin.py`, `tests/test_fsm_authz.py` (covering `TEST-T1-SAFETY-01`, `TEST-T1-TIMEOUT-02`, `TEST-T1-RACE-03`, `TEST-AUTHZ-05`).
   - *Timing:* Starts after Worker A's interface is frozen.
4. **Reviewer (`reviewer`):**
   - *Role:* Independent verification. Clones/checks out commits, re-runs pytest independently with `-v`, inspects output verbatim, verifies hard-coded threshold greps. Never accepts worker summary.
5. **Critic (`critic`):**
   - *Role:* Safety attack & specification compliance. Performs mutation check against confirm FSM (breaking safety invariant to verify `TEST-T1-SAFETY-01` fails), checks all thresholds are in `policy.yaml`, verifies against Master Brief Chapters 6.3–6.6.

## 2. Filesystem & Merge Mechanism
- All agents operate within the local repository checkout `/home/magiclab/raja/Raja/vishy/sahay/`.
- Strict file ownership boundaries prevent concurrent edits to the same files.
- Orchestrator integrates commits sequentially and performs all Git merges.

## 3. Board Access & Operator
- Board is currently unpowered.
- Phase 1 is strictly host-side pure Python logic; **no Board Operator is needed or permitted to access hardware in this phase**.

## 4. Ownership Map
| Agent | Owned Files |
|---|---|
| Worker A | `common/schemas.py`, `common/config.py`, `config/policy.yaml`, `config/zones.yaml`, `config/enrolled.yaml`, `tests/test_config.py` |
| Worker B | `board/policy/engine.py`, `tests/test_policy.py` |
| Worker C | `board/interaction/confirm_fsm.py`, `board/actuation/authz.py`, `board/audit/log.py`, `board/actuation/standin.py`, `tests/test_fsm_authz.py` |
| Reviewer | Read-only across all code; writes verification reports |
| Critic | Read-only across all code; scratch branch for mutation checks only |
| Orchestrator | `reports/PHASE-1-REPORT.md`, `coordination/*`, `Makefile`, overall integration |

## 5. Conflict Resolution Protocol
- If two agents need changes to the same file, the requesting agent writes a request to `coordination/REQUESTS.md`.
- No agent may edit a file owned by another agent.
- Interfaces are written and frozen by Worker A before Worker B and Worker C begin implementation.

---
**Status:** Awaiting human approval ("approved") before assigning work or spawning subagents.
