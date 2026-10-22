# SAHAY — Phase Prompts for AGY

Executed **one phase at a time**. Each ends in a STOP gate.

---

## HOW THESE PROMPTS ARE USED

You do not paste these phase prompts. The agents read this file from the folder. The only things pasted are the short launch commands in `LAUNCH.md`, which tell an agent which phase to execute. Read `TEAMWORK-MISSION.md` first for how teams run, which phases use a team, and the board lock rule.

---

# PHASE 0 — Environment audit and decision capture
**Machines:** Host PC, then Board.
**Objective:** Establish the real state of both machines and the real peripherals, and capture the facts the project does not yet know. Write no project code.

### Tasks
**On the host:**
1. Record OS, Python version, `git --version`, and whether `ssh` works. Detect Windows vs Linux; if Windows, note the shell and use script files instead of quoted one-liners from now on.
2. Create the private-repo-ready folder structure from Kickoff §6 in a new `sahay/` directory. Add `.gitignore` (exclude `data/raw/`, model weights, `*.log`, keys). `git init`. Make the **first commit** with message `chore: initial scaffold (Phase 0)`. Print `git log --format='%H %ad %s' --date=iso`.
3. Copy `00-KICKOFF-BRIEF.md`, `STANDING-RULES.md`, `PHASE-REPORT-TEMPLATE.md`, `PHASES.md` to the repo root and `SAHAY_Master_Brief.md` to `docs/`. Commit.

**On the board (every session starts with `uname -a`):**
4. Record, pasting full output: `uname -a`, `cat /etc/os-release`, `cat /etc/nv_tegra_release` (if present), `jetson_release` or `dpkg -l | grep -i nvidia-jetpack` (whichever works), `python3 --version`, `pip3 --version`, `nproc`, `free -h`, `df -h`, `tegrastats --interval 1000` for 5 seconds (wrap in `timeout 8`), `nvpmodel -q`.
5. Check the inference stack by importing, each in its own `timeout 60` call, and report the exact outcome of each (version or full error): `numpy`, `cv2` (and `cv2.getBuildInformation()` CUDA line), `torch` (and `torch.cuda.is_available()`), `onnxruntime`, `tensorrt`, `yaml`, `zmq`, `sounddevice`, `pyaudio`.
6. Detect peripherals and paste output: `lsusb`, `ls -l /dev/video*`, `v4l2-ctl --list-devices`, `arecord -l`, `aplay -l`, `ls -l /dev/ttyUSB* /dev/ttyACM* /dev/serial/by-id/ 2>&1`.
7. List GPIO capability: whether `Jetson.GPIO` imports, and `ls /dev/gpiochip*`.
8. Check network: `ip a`, and confirm the board can reach `github.com` (`timeout 10 curl -sI https://github.com | head -1`).
9. Search the board's home directories for the existing **gesture-recognition code**: `find / -iname '*gesture*' -not -path '*/proc/*' 2>/dev/null | head -50` (wrap in `timeout 60`). Do not modify anything found.

### Acceptance criteria
- A1: `uname -a` output from the board shows an aarch64 Linux kernel, pasted verbatim.
- A2: Board model, RAM, and JetPack/L4T version are written down from real output, not assumed.
- A3: Every import in task 5 has a recorded outcome (version or error).
- A4: Camera, microphone, speaker and LiDAR are each marked DETECTED or NOT DETECTED from real output.
- A5: The repo has at least one commit with a real timestamp.

### Output
Write `reports/PHASE-0-REPORT.md` in the template. Add a table **"Facts for the human to confirm"** listing: board model/RAM/JetPack as detected; which peripherals exist; the path(s) where gesture code was found; whether the board has internet.

**Open questions you must ask:** the path to the human's gesture code (if find was ambiguous); whether the human wants the LiDAR purchased/borrowed (if NOT DETECTED); which speaker and microphone will be used.

**STOP gate.**

---

# PHASE 1 — Core logic: schemas, config, policy engine, confirm state machine, safety test
**Machine:** Host PC (pure Python, no hardware needed). Re-run the test suite on the board at the end.
**Objective:** Implement the decision layer exactly as specified in Master Brief 6.3–6.6, with the safety invariant proven by test. This is the heart of the project and is fully testable today.

### Tasks
1. In `common/schemas.py` implement dataclasses `LocatedEvent`, `ActionPlan`, `ConfirmResult`, `AuditRecord` with the fields in Master Brief 6.3. Add JSON (de)serialisation and validation (reject unknown tiers, negative timeouts, empty zone).
2. In `common/config.py` implement loaders and validators for `policy.yaml`, `zones.yaml`, `enrolled.yaml` per Master Brief 6.6. Reject a config that is missing a required key or has an exclusion zone referenced by a non-exclusion rule. Write example configs to `config/`. **Every threshold lives in `policy.yaml`; none may be hard-coded anywhere.**
3. In `board/policy/engine.py` implement `decide(event, context, policy_cfg, zones_cfg) -> ActionPlan | None` (four arguments, because exclusion zones come from the zone config; still a pure function) as a **pure function** (no I/O, no clock, no globals) following the decision table in Master Brief 6.5. All behaviour parameterised by `policy.yaml`.
4. In `board/interaction/confirm_fsm.py` implement the Tier 1 confirm state machine from Master Brief 6.4: states `IDLE, PROMPTING, CONFIRMED, DECLINED, ABANDONED, ACTUATING`. The clock is **injected** so tests can fake time. Voice and gesture confirmations are interchangeable inputs. Handle a voice-and-gesture race so only one actuation token is ever issued per plan.
5. In `board/actuation/authz.py` implement token issue/verify: `actuation` must reject any command without a valid, unexpired, single-use token issued only by the confirm FSM or by policy for a Tier 2 action.
6. In `board/audit/log.py` implement an append-only JSONL audit log with `fsync` per record and a rotation size limit.
7. In `board/actuation/standin.py` implement the **stand-in actuator** as a clearly labelled stub that logs `actuator=STANDIN` and, when hardware exists (later phase), toggles a GPIO. For now it only logs.
8. Write `tests/` with pytest. **Mandatory tests, each named exactly:**
   - `TEST-T1-SAFETY-01`: exhaustively explore the FSM (every state × every input × timeout/no-timeout) and prove no path reaches `ACTUATING` without passing `CONFIRMED`.
   - `TEST-T1-TIMEOUT-02`: no confirmation → exactly `MAX_REPROMPT` re-prompts → `ABANDONED` → zero actuations.
   - `TEST-T1-RACE-03`: simultaneous voice "yes" and gesture thumbs-up → exactly one token.
   - `TEST-T2-NOPROMPT-04`: Tier 2 events never emit a prompt.
   - `TEST-AUTHZ-05`: actuation rejects a missing, expired, reused, or forged token.
   - `TEST-POLICY-PURE-06`: `decide()` called twice with identical input returns identical output and touches no global state.
   - `TEST-CONFIG-07`: invalid configs are rejected with a clear message.
   - `TEST-SUPPRESS-08`: `T_SUPPRESS` and `PROMPT_CAP` prevent repeat prompts.
   - `TEST-EXCLUSION-09`: an event inside an exclusion zone produces no plan.
9. Add a `Makefile` or `tools/run_tests.sh` that runs everything. Run pytest on the host with `-v` and paste the full output.
10. Copy the repo to the board (or `git pull` there) and run the same suite on the board. Paste the output with `uname -a`.

### Acceptance criteria
- All nine named tests exist and PASS on the host, full output pasted.
- The same suite passes on the board, with `uname -a` shown.
- `grep -rn "T_CONFIRM\|AREA_MIN\|FACE_THRESH" board/ common/ --include=*.py` shows these names only as config **keys**, never as literal numbers assigned in code (paste the grep).
- Commits exist for each module with real timestamps.

Write `reports/PHASE-1-REPORT.md`. **STOP gate.**

---

# PHASE 2 — Board benchmark baseline
**Machine:** Board. **Objective:** Measure — do not guess — what the board can sustain. This number determines whether the architecture holds.

### Tasks
1. **Licence check first.** Identify a permissively licensed real-time object detector and a pretrained weight. Open the actual licence files in the source repository and the weights page. Quote the licence name and key line in the report. **If the licence is AGPL or GPL, do not use it; pick another and say why.** If uncertain, stop and ask.
2. Confirm the board's power mode and clocks: `nvpmodel -q`, `jetson_clocks --show` (read-only). Do not change power modes without recording the before/after and getting the human's go-ahead.
3. Write `bench/harness.py` that implements benchmarks **B1–B7 from Master Brief 8.3**, writes raw measurements to `bench/results_<YYYYMMDD_HHMM>.json`, and prints a PASS/FAIL table against the stated gates. Gates are inputs from `config/bench_gates.yaml` (create it with the Master Brief values). **The harness must not contain any hard-coded result.**
4. Run B1 (isolated per-model latency, 500 frames each, p50/p95) for: the detector (FP16 where supported), a person detector, a face-embedding model, and the existing gesture pipeline. Use synthetic or recorded frames if no camera is available; **state which**.
5. Run B2 (concurrent, realistic schedule per Master Brief 8.1) for a 30-minute soak. Wrap in `timeout 2100`. Log `tegrastats` alongside.
6. Run B4 thermals during the soak: record peak temperature and whether clocks throttled.
7. Report every number from the JSON. Do not round in your favour.

### Acceptance criteria
- Licence quoted from the real file for every model used.
- `bench/results_*.json` exists, with raw samples, not only summaries.
- B1, B2, B4 results reported with their PASS/FAIL against the gate, **including failures**.
- No number in the report that is absent from the JSON.

If B2's gate fails, **do not tune around it**. Report the failing numbers and the measured contributors, then stop. Write `reports/PHASE-2-REPORT.md`. **STOP gate.**

---

# PHASE 3 — Peripheral bring-up
**Machine:** Board. **Objective:** Prove, one at a time, that each physical device works from code. Anything missing is reported as BLOCKED with the real error, never worked around silently.

### Tasks
For each item: write a small standalone script in `tools/bringup/`, run it with a `timeout`, paste output, and save one evidence artifact in `evidence/`.
1. **Camera:** capture 100 frames, report resolution, achieved FPS, and save 3 sample frames as JPEG.
2. **Microphone:** record 10 seconds, report sample rate and RMS level, and save the WAV.
3. **Speaker + TTS:** pick an **offline** TTS engine (licence-check it). Synthesise the Tier 1 prompt "Water on the floor near the door. Shall I send the cleaner?" Save the WAV, play it, and report synthesis latency over 20 runs.
4. **LED cue:** if a GPIO/RGB LED is wired, cycle amber/green/off. If not wired, mark NOT WIRED. Do not invent a result.
5. **LiDAR:** if a 2D LiDAR is connected, read one full 360° scan and save the raw point set as JSON. If not connected, mark NOT DETECTED and stop that item.
6. **Stand-in actuator:** if a **low-voltage** test load (LED/buzzer via GPIO) is wired, toggle it through `board/actuation/standin.py` using a valid token, and confirm an invalid token is refused. **Do not connect anything above low voltage.**
7. **Gesture:** run the existing gesture code unmodified against the live camera for 30 seconds and log what it reports.

### Acceptance criteria
Each of the seven items has exactly one status: WORKING (with artifact), BLOCKED (with real error), or NOT WIRED / NOT DETECTED. Write `reports/PHASE-3-REPORT.md`. **STOP gate.**

---

# PHASE 4 — Spatial grounding (LiDAR zone map + camera homography)
**Machine:** Board. **Pre-condition:** Phase 3 shows LiDAR WORKING and camera WORKING. If either is not, stop and report; do not simulate.
**Objective:** Implement commissioning: one static scan → named zones → camera-pixel-to-floor mapping → a detection resolves to a zone name.

### Tasks
1. `tools/commission.py scan`: take one 360° LiDAR sweep, build a simple 2D occupancy grid, save `config/scan_<ts>.json`. **No SLAM.** Handle a mid-scan dropout.
2. `tools/commission.py zones`: interactive naming of 3–5 zones as polygons in millimetres on the floor plane; each has `name`, `spoken_as`, `exclusion`. Writes `config/zones.yaml`.
3. `tools/commission.py homography`: using four floor markers at known positions, compute the camera-to-floor homography with OpenCV and save it in `zones.yaml`. Report reprojection error in millimetres from real measurements.
4. `board/grounding/locate.py`: map a pixel bounding-box centre to floor coordinates, then to a zone name; return the zone and a confidence. Exclusion zones return `None`.
5. Test with at least 12 marked floor points (3 per zone). Report predicted vs. true zone for **all** points in a table.
6. Add pytest `tests/test_grounding.py` using recorded fixtures.

### Acceptance criteria
- `zones.yaml` validates through the Phase 1 loader.
- The 12-point table is in the report, every row shown, with the measured zone-correct rate stated as `k/12`.
- Reprojection error reported with units.

Write `reports/PHASE-4-REPORT.md`. **STOP gate.**

---

# PHASE 5 — Interaction: voice keyword, TTS, gesture, light cue in the live confirm loop
**Machine:** Board. **Objective:** Wire the real input and output channels into the Phase 1 confirm FSM.

### Tasks
1. Offline keyword spotting for "yes" and "no" (licence-check the engine). Run on CPU. Report recall over **50 recorded utterances** of each word at 1 m and 3 m. Record with a ceiling fan or comparable broadband noise playing if available; state the noise source used. Report false-accept rate on 50 non-keyword utterances.
2. Wrap the existing gesture code as an input source emitting `thumbs_up` / `open_palm` events into the FSM. Report recognition over 30 trials of each at 2 m and 4 m.
3. Connect TTS and the LED cue as FSM outputs, so a prompt speaks and the LED goes amber, confirmation turns it green.
4. Run the FSM live **with a scripted fake event** (no vision yet) 20 times: 10 confirmed by voice, 10 by gesture. Show the audit log lines for all 20.
5. Run 10 no-response trials. Show every audit line and confirm **zero actuations**.

### Acceptance criteria
- Recall and false-accept counts reported as raw counts (`k/50`) for every condition. No rounding to look better.
- 20 confirmed trials and 10 timeout trials all shown. Timeout trials: actuation count = 0.
- `TEST-T1-SAFETY-01` still passes after this phase's changes (re-run and paste).

Write `reports/PHASE-5-REPORT.md`. **STOP gate.**

---

# PHASE 6 — Hazard data capture and detector fine-tune
**Machine:** Host (labelling/training) and Board (capture, inference). **Pre-condition:** the human has agreed a safe capture area.
**Objective:** Measure the sim-to-real gap honestly.

### Tasks
1. Write `data/DATA-PROVENANCE.md` and the capture protocol per Master Brief 9.1: liquids, surfaces, lighting, volumes, and the **confounder** set (sun patches, shadows, dark mats, glossy objects, wet footprint, reflective bowl).
2. Write `tools/capture.py` that records frames from the camera with a metadata sidecar (surface, lighting, liquid, volume). **Do not run it on a floor the human has not prepared.** Stop and ask the human to stage the spill; you cannot do it.
3. Write the labelling convention and a labelling script setup (single class `liquid`, plus `obstruction`). Labelling itself is done by the human or with the human's tool; report what you can automate.
4. Check the licence of any public synthetic spill dataset **before downloading**. Quote it. If unusable, say so and do not use it.
5. Build the split exactly as Master Brief 9.2: **hold out one entire surface and one entire lighting condition**.
6. Evaluate the pretrained/synthetic-only model on the real held-out set → record zero-shot numbers. Fine-tune on the real training split → re-evaluate. Report both with per-condition recall and false positives per hour.

### Acceptance criteria
- Raw counts of frames per condition are reported.
- Zero-shot vs fine-tuned numbers both reported, with the per-condition table.
- The worst-performing condition is named explicitly.

Write `reports/PHASE-6-REPORT.md`. **STOP gate.**

---

# PHASE 7 — Integrated Tier 1 + Tier 2 loop and trial run
**Machine:** Board. **Objective:** Run the full pipeline (capture → perception → grounding → context → policy → confirm → stand-in actuation → audit) end to end, then run the scripted reliability trials.

### Tasks
1. Implement the four-process layout from Master Brief 6.7 with a local message broker and the watchdog / SAFE-IDLE behaviour from 6.9. Boot sequence per 6.10.
2. Implement Tier 2: occupancy → lighting (stand-in), and vacancy → power-save (stand-in).
3. Run the **minimum live demo from Master Brief 12.2** end to end 10 times; show every audit line.
4. Run **50 scripted trials** (suggested mix: 20 confirmed by gesture, 10 confirmed by voice, 10 no response, 5 declined, 5 confounder-only): record success/failure per trial in `bench/trials_<ts>.json`.
5. Kill each process once during operation and show the system entering SAFE-IDLE with no actuation.
6. Re-run B3 (detection → prompt spoken) end to end, 50 events, p50/p95.

### Acceptance criteria
- All 50 trials listed individually in the report (table).
- Unconfirmed events: actuation count 0.
- Watchdog behaviour demonstrated for all four processes.
- Measured end-to-end latency reported from the JSON.

Write `reports/PHASE-7-REPORT.md`. **STOP gate.**

---

# PHASE 8 — Stage 2 evidence pack (can start after Phase 1; run alongside Phases 2–7)
**Machine:** Host. **Objective:** Produce the design artifacts the Stage 2 template requires, from real project state only.

### Tasks
1. **System block diagram** (Mermaid source + rendered PNG) matching Master Brief 6.1, with subsystems labelled: Mechanical, Power, Electronic, Firmware/Logic.
2. **Target specifications table** with three columns: Parameter | Target | Selected hardware/protocol. **Every target is taken from the Master Brief gates; every hardware entry is what Phase 0/3 actually detected.** Anything unconfirmed is `TBC`.
3. **Wiring schematic** in KiCad (`hardware/sahay.kicad_sch`): board header pinout, IR LED driver, relay/test-load driver, RGB LED, I2C/UART peripherals, power distribution and voltage regulation. Show **low-voltage only** and label the mains section "installer-wired, not part of this schematic". Run the KiCad ERC and save its output.
4. **BOM** (`hardware/BOM.csv`): component, exact part/model **as detected or specified by the human**, quantity, local/imported, lead time, unit cost. **Anything not read from a real listing this session is `UNPRICED` with the cell blank.** Do not write a price you did not see.
5. **Enclosure brief** for the human's CAD: dimensions of the head and LiDAR stand from the real devices' datasheets (cite the datasheet), a ventilation note based on the measured Phase 2 thermals, and mounting points. If you can generate a parametric CAD, produce a `.STEP`; otherwise produce the dimensioned drawing and say you did not produce a `.STEP`.
6. **FMEA table** (Failure mode | Hazard | Embedded fail-safe) from Master Brief 11.1 and 6.9, each fail-safe pointing to the file and test that implements it.
7. **Standards list:** name only standards you can verify exist and are relevant. For each, state what it covers in one line and whether the design claims compliance or only "considered". Do not claim compliance or certification.
8. **Deck data file** `evidence/deck_data.json`: every real number from Phases 2–7 keyed by the slide that will use it, with the source report and line.
9. **References list** for every external source, dataset, library and image used, with URL and licence.
10. **`evidence/HUMAN-TODO.md`:** the items only the human can produce — lab photos with institutional ID badges, a mentor review photo (if any), screenshots of the CAD/KiCad UI, the repo link, the Application ID **VK26-AU-HCI-0095** on slide 1, and any team-change email before submission.

### Acceptance criteria
- Every figure in `deck_data.json` traces to a report and a raw file.
- No price, part number, standard or compliance claim that was not verified in this session.
- ERC output saved and quoted.

Write `reports/PHASE-8-REPORT.md`. **STOP gate.**

---

## Schedule against the 25 Oct deadline (internal target: submit 23 Oct)

| Day | Date | Phases |
|---|---|---|
| 1 | Mon 12 Oct | Opener, **P0**, start **P1** |
| 2–3 | 13–14 Oct | Finish **P1**; start **P2**; start **P8** (diagram, specs, schematic) |
| 4–5 | 15–16 Oct | **P2**, **P3** |
| 6–8 | 17–19 Oct | **P4**, **P5**; human stages spills for **P6** |
| 9–11 | 20–22 Oct | **P6/P7** as far as they get; **P8** completes |
| 12 | 23 Oct | Deck built from `deck_data.json`; submit |
| 13–14 | 24–25 | Buffer only |

If a phase is not finished by its day, Stage 2 still goes in with what is real. Slides the template marks as applicable but empty are marked "not applicable" or "in progress", never filled with invented content.
