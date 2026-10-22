# Team Setup — Parallel Work-Package Run (Step 0)

**Date:** 2026-10-22  
**Coordinator / Orchestrator:** Lead Agent  
**Authorization:** Parallel multi-package execution authorized by human with peripheral bringup (camera, mic, LiDAR) out of scope.  
**Team Cap:** Exactly 8 spawned agents (+ 1 Orchestrator), meeting the raised 8-agent cap.

---

## 1. Agent Roster & Strict Ownership Map

No file or directory has multiple owners. Any cross-cutting requests flow strictly through `coordination/REQUESTS.md`.

| Agent Name | Role | Owned Directories & Files | Permitted Operations |
|---|---|---|---|
| **Board Operator** | Exclusive Board Operator | `coordination/board_out/`, `coordination/REQUESTS.md` (read/mark done), `bench/tegrastats_soak.log` | **The ONLY agent authorized to use SSH.** Runs board commands under timeout with board lock. Never writes passwords to disk. |
| **Worker A** | Runtime Core | `board/runtime/`, `tests/test_runtime*.py` | Implements Phase 7 four-role multiprocessing runtime (no ZeroMQ), 2 s heartbeats, 6 s watchdog, SAFE-IDLE fallback, token revocation, boot sequence (Master Brief 6.10), Tier 2 wiring, unscheduled restart logging, and demo 12.2 fake-driven loop. |
| **Worker B** | Voice & AI Engines | `board/interaction/new_engines/`, `board/interaction/*_engine.py`, `tests/test_engines*.py` | Licence checks for offline KWS, offline TTS, and face embedding. Blocked if GPL/AGPL/non-commercial. Writes adapters behind existing interfaces; tests with synthetic audio/inputs; requests board venv installs via `REQUESTS.md`. |
| **Worker C** | Grounding, Data Tools & Bench | `board/grounding/`, `tools/commission.py`, `tools/capture.py`, `tools/data/`, `bench/`, `tools/bringup/`, `tests/test_grounding*.py`, `tests/test_bench*.py` | Homography 8-point fit / 4-point held-out test; LiDAR scan-to-occupancy loader; data capture tooling (WRITTEN, NOT RUN) per Master Brief Ch 9; unprivileged sysfs sampling bench harness; TRT Python probe (`tools/bringup/trt_infer_probe.py`). |
| **Worker D** | Hardware Docs & EDA | `hardware/`, `evidence/target_specifications.md`, `evidence/deck_data.json`, `docs/FMEA.md`, `docs/STANDARDS.md`, `docs/REFERENCES.md` | Runs KiCad CLI ERC on `sahay.kicad_sch`, exports netlist/PDF/SVG, verifies netlist against `wiring_notes.md`, verifies 40-pin header against Jetson.GPIO, shortlists 2 camera/mic/speaker/LiDAR candidates (unpriced), updates BOM for Orin Nano, updates FMEA, target specs, and deck data. |
| **Worker E** | Parametric CAD Draft | `cad/` | Parametric CadQuery or OpenSCAD enclosure script citing NVIDIA developer kit docs; clears fan intake/exhaust; exports `cad/sahay_head_draft.step` and preview PNG (or marks STEP NOT PRODUCED); updates `evidence/HUMAN-TODO.md`. |
| **Reviewer** | Independent Auditor | `coordination/REVIEWER-AUDIT.md` (no project code files) | Clean clone validation; executes full test suite on host and via Board Operator on board; format/schema parse checks (JSON, CSV, YAML, Mermaid, ERC); test counting; git log `--stat` ownership violation checks. |
| **Critic** | Adversarial Auditor | `coordination/CRITIC-AUDIT.md` (no project code files) | Mutation testing: Phase 1 safety mutations + 1 mutation per new adapter, watchdog, and boot gate; claims audit (every number traces to raw file, every licence quoted, no secrets in history, zero references to other user directories, git ls-files model check). |

---

## 2. Merge Mechanism for Isolated Copies

Each worker operates on its non-overlapping owned directory tree.
1. **Branching & Commits:** Workers develop within their strictly partitioned subdirectories (`board/runtime/`, `board/grounding/`, `cad/`, `hardware/`, etc.).
2. **Local Commit Rule:** Each milestone is committed locally to `master` with atomic, descriptive git commit messages (`feat(runtime): ...`, `docs(compliance): ...`). No worker pushes to any remote.
3. **Collision Avoidance:** Because file ownership is strictly disjoint, direct commits to `master` cleanly append without git merge conflicts.
4. **Phase 1 Freeze:** Files in `board/policy/`, `board/actuation/authz.py`, `board/interaction/confirm_fsm.py`, `common/schemas.py`, and `common/config.py` remain **STRICTLY FROZEN**. Any requested modification must be logged in `coordination/REQUESTS.md` and approved by the Orchestrator.

---

## 3. Communication & `coordination/REQUESTS.md` Workflow

Cross-agent requests (specifically for board executions, venv installations, and pin data) follow an asynchronous FIFO queue:
1. **Worker Posts Request:** An agent appends a structured entry to `coordination/REQUESTS.md`:
   ```markdown
   ### [REQ-XXX] Requester: Worker B -> Board Operator
   - Action: Run MediaPipe hand-landmarker synthetic latency test
   - Command: timeout 120 python3 ~/sahay/bench/test_mediapipe_synth.py
   - Output File Target: coordination/board_out/req_xxx.txt
   - Status: PENDING
   ```
2. **Board Operator Executes:** Board Operator reads `PENDING` items, locks the board, executes via SSH with strict timeouts, redirects verbatim output to `coordination/board_out/<n>.txt`, and updates status to `DONE` with the exit code.
3. **No Direct SSH:** No agent other than the Board Operator executes SSH commands or communicates directly with the Jetson IP.

---

## 4. Hardware State & Out-of-Scope Invariants

- **Camera, Microphone, Speaker, LiDAR:** Physical devices are NOT connected. All peripheral checks record `NOT DETECTED` once and halt further hardware I/O testing.
- **Unmeasured Hardware Attributes:** Explicitly designated `WRITTEN, NOT RUN` or `NOT MEASURED`.
- **Credential Safety:** Board Operator and all workers are forbidden from writing passwords or plaintext sudo credentials to any script, log, or commit.

---

## 5. Orchestrator Deliverables
Upon completion of all workstreams:
- `reports/PARALLEL-RUN-REPORT.md`: Comprehensive table of all workstreams marked `DONE`, `PARTIAL`, `BLOCKED`, or `NOT RUN` with full evidence links.
- `coordination/TEAM-LOG-PARALLEL.md`: Chronological log naming each agent's individual git commits.

---

**STOP GATE:** Setup file written. Pausing for human review and explicit approval:
`approved. Proceed with all workstreams. Camera, microphone and LiDAR remain out of scope.`
