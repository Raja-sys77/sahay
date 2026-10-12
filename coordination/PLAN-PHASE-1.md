# Phase 1 Execution Plan — Core Logic

**Phase:** Phase 1 — Core logic: schemas, config, policy engine, confirm state machine, safety test
**Status:** Approved by human. Executing.

## 1. Task Breakdown & Ownership

### Step 1: Interface & Config Freeze (Worker A)
- `common/schemas.py`: Dataclasses `LocatedEvent`, `ActionPlan`, `ConfirmResult`, `AuditRecord` with JSON serialization/deserialization and rigorous validation.
- `common/config.py`: Loaders and validators for `policy.yaml`, `zones.yaml`, `enrolled.yaml`.
- Example configuration files: `config/policy.yaml`, `config/zones.yaml`, `config/enrolled.yaml`.
- `tests/test_config.py` (`TEST-CONFIG-07`).
- **Milestone:** Commit, freeze interface, notify Workers B and C.

### Step 2: Pure Policy Engine (Worker B)
- `board/policy/engine.py`: Pure function `decide(event, context, policy_cfg) -> ActionPlan | None`.
- `tests/test_policy.py`:
  - `TEST-T2-NOPROMPT-04`
  - `TEST-POLICY-PURE-06`
  - `TEST-SUPPRESS-08`
  - `TEST-EXCLUSION-09`

### Step 3: Interaction, Authz, Stand-in & Audit (Worker C)
- `board/interaction/confirm_fsm.py`: FSM states `IDLE, PROMPTING, CONFIRMED, DECLINED, ABANDONED, ACTUATING` with clock injection and dual voice/gesture confirmation.
- `board/actuation/authz.py`: Token issuer and single-use verifier.
- `board/actuation/standin.py`: Stand-in actuator logging `actuator=STANDIN`.
- `board/audit/log.py`: Append-only JSONL audit log with fsync and rotation limit.
- `tests/test_fsm_authz.py`:
  - `TEST-T1-SAFETY-01`
  - `TEST-T1-TIMEOUT-02`
  - `TEST-T1-RACE-03`
  - `TEST-AUTHZ-05`

### Step 4: Verification & Attack Pass (Reviewer & Critic)
- `Makefile` / `tools/run_tests.sh`: Run pytest with `-v` across all 9 tests.
- **Reviewer:** Clean run of all tests, recording verbatim test output.
- **Critic:**
  - Mutation check on `TEST-T1-SAFETY-01` (deliberate bypass of `CONFIRMED` to verify test fails).
  - Grep verification for hardcoded thresholds (`T_CONFIRM`, `AREA_MIN`, `FACE_THRESH`).
  - Spec clause compliance check against Master Brief 6.3–6.6.

### Step 5: Report & STOP Gate (Orchestrator)
- Write `reports/PHASE-1-REPORT.md` using template.
- Write `coordination/TEAM-LOG.md`.
- STOP gate for human review.
