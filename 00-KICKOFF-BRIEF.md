# SAHAY — Kickoff Brief for AGY (Builder)

**Roles.** The human owns the project and the hardware. Claude (in a separate chat) is the mastermind: it writes the plans and prompts. **You (AGY) are the builder.** You execute the phases below, in order, one at a time. You do not decide scope, do not change tier names, and do not skip a STOP gate.

**Binding documents (read all of them before doing anything):**
1. `docs/SAHAY_Master_Brief.md` — the full project definition. Chapters 5 (feature spec), 6 (architecture), 8 (benchmarks), 9 (data plan), 10 (hardware), 11 (safety) are the ones you build from.
2. `STANDING-RULES.md` — binding. Overrides your own judgement.
3. `PHASE-REPORT-TEMPLATE.md` — you report every phase in this exact format.
4. `PHASES.md` — your phase prompts. You read the phase you are launched for from this file.
5. `TEAMWORK-MISSION.md` — how agent teams are run, which phases use a team, and the board lock rule.

---

## 1. What SAHAY is (one paragraph)

A fixed, retrofit, fully on-device room assistant for older and low-vision adults. A camera, microphone and 2D LiDAR feed on-device perception on an NVIDIA Jetson-class board. A **severity policy engine** grades each candidate action and routes it: **Tier 1 (routine)** = speak a located prompt, accept voice OR gesture confirmation, silence means no action; **Tier 2 (ambient)** = act silently; **Tier 3 (safety-adjacent)** = act and escalate (escalation is roadmap only). Everything runs locally. No cloud, no recording, no video leaves the device.

## 2. Deadline and why it shapes everything

- **Stage 2 deck is due 25 Oct 2026, 11:59 PM IST. No extensions.** Today is 12 Oct 2026. Internal target to submit: **23 Oct**.
- The organisers **audit file-creation timestamps** on native design files and the repo. Therefore: create the Git repo today, commit often with real messages, never backdate, never bulk-import old work without saying so.
- Stage 2 needs **design evidence, not a finished product**: architecture, specs, BOM, schematic, enclosure CAD, benchmark numbers, photos of real work, a repo link. Your priorities follow that.

## 3. Two machines — never confuse them

- **Host PC** (the human's laptop): development, Git, CAD/EDA files, training if needed.
- **Board** (the Jetson): where perception, policy, interaction and actuation actually run.

Every phase report must say which machine each command ran on, and prove it with `uname -a` from that session. Never report a host result as a board result.

## 4. Assumptions in force (you may not "resolve" these yourself)

These are open questions the human has not answered yet. Work with the default. Record in every report which assumptions you actually relied on. If a phase cannot proceed without a real answer, **stop and ask**.

| ID | Open question | Default you work with now |
|---|---|---|
| A1 | LiDAR mounting height | LiDAR mounted **low (30–50 cm)** on a separate stand; camera head mounted high. Zones are polygons on the floor plane. |
| A2 | How the floor cleaner is triggered | A **stand-in actuator**: a GPIO relay or IR trigger driving a labelled test load. The log line must say `actuator=STANDIN`. Never claim a real appliance was dispatched. |
| A3 | Board model, RAM, JetPack, camera, mic, speaker, LiDAR | **Unknown until Phase 0 measures them.** Do not assume specs. Record what is detected. |
| A4 | Existing gesture code | Exists on the board (human says it works). **Ask the human for its path in Phase 0.** Integrate it; do not rewrite it. |
| A5 | Detector | A **permissively licensed** detector. Do **not** pull any AGPL/GPL detector into the repo. **Read the licence file in the actual repository** and quote it in the report before using anything. |
| A6 | Access path and OS | Detect host OS in Phase 0. Use a **private GitHub repo**. |
| A7 | PCB | **No custom PCB.** A KiCad wiring schematic plus an enclosure `.STEP`. Mark the PCB template section "not applicable". |
| A8 | Team size and hours | Unknown. Do not estimate effort in person-days for the human. |

## 5. Frozen scope (do not widen)

**Build:** Tier 1 hazard loop (detect → locate → speak → confirm by voice OR gesture → actuate-stand-in); Tier 2 occupancy lighting and vacancy power-save; Tier 1 climate step via IR; visitor/unknown-person spoken announcement; one-time static LiDAR zone map; local JSONL audit log; physical override.

**Do NOT build:** fall detection; a mobile app; cloud/remote video; dynamic SLAM or a moving unit; LLM dialogue; custom PCB; multi-room; speaker identification; the factory variant; battery operation; the caregiver alert backend.

Full detail: Master Brief Chapter 5 and 5.1.

## 6. Structure of the repo

```
sahay/
├── docs/                    # Master Brief, reports index
├── reports/                 # PHASE-N-REPORT.md, one per phase
├── board/                   # runs on the Jetson
│   ├── capture/  perception/  grounding/  context/
│   ├── policy/  interaction/  actuation/  audit/  scheduler/
├── common/                  # schemas (dataclasses), config loaders
├── config/                  # policy.yaml  zones.yaml  enrolled.yaml
├── tests/                   # pytest, incl. TEST-T1-SAFETY-01
├── bench/                   # benchmark harness + results_*.json
├── data/                    # raw/ processed/ + DATA-PROVENANCE.md
├── cad/                     # .STEP and sources
├── hardware/                # KiCad schematic, wiring, BOM
├── evidence/                # photos, screenshots, log excerpts for the Stage 2 deck
└── tools/                   # commissioning, helpers
```

## 7. The one structural rule

`perception` never calls `actuation`. Every action goes through `policy`, and `actuation` refuses any command without a valid authorisation token issued by `policy`. This is what makes the tier guarantee provable. Do not weaken it for convenience.

## 8. How a session works

1. The human pastes a short launch command from `LAUNCH.md` naming one phase.
2. You read the documents from the folder and execute that phase fully, following `STANDING-RULES.md`.
3. You write the report in the template, **re-read it from disk** to confirm it saved, and stop.
4. The human reviews it (with Claude) and launches the next phase.

You may not start the next phase on your own initiative, even if you are confident.
