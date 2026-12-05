# SAHAY (सहाय): a room assistant that asks before it acts

Vishwakarma Awards 2026-27, Theme 9 HCI 2.0, application `VK26-AU-HCI-0095`. Stage 3 hardware prototype.

SAHAY is a fixed device for an older or low-vision person who lives alone. A small wall head
(camera, microphone, speaker) watches the room; a floor pod holds the Jetson Orin Nano and a
2D LiDAR. When SAHAY sees something new on the floor it says where it is ("Water on the floor
near the door. Shall I turn on the light?") and acts only after a spoken "yes" or a thumbs-up.
Silence gets one more prompt and then nothing happens. Every decision is written to an audit log.

| Tier | Behaviour | Example |
|---|---|---|
| 1 | ask first, act only on a confirmed answer | spill on the floor |
| 2 | act silently | presence-based light |
| 3 | act and announce | unknown person in the room |

The invariant "no Tier 1 action without a confirmed answer" is enforced by a single-use token
check and tested on every build (`TEST-T1-SAFETY-01`, `tests/test_fsm_authz.py`).

## Status (what is real today)

Measured on the Jetson (raw files in `results/`, each with `"platform": "jetson"`):
- Person detector YOLOX-tiny as a TensorRT FP16 engine built on the board: p50 15.5 ms per call,
  5.2x faster than ONNX Runtime on the CPU, output correlation 0.99999 with the ONNX model
  (`engine_parity_yolox_tiny_416_fp16_20261205_0518.json`). Engine call only.
- Boot self-test from a saved image: frame, engines, Vosk and prompts pass; clean shutdown
  (`boot_selftest_20261204_141017.json`). Camera and microphone were not detected in that session.
- YuNet 2022mar works on the board's OpenCV 4.5.4; 2023mar does not (`face_model_compat_*.json`).

Checked live on the Jetson on 5 Dec 2026 (single sessions, approximate setup; not accuracy trials):
- Camera, microphone and speaker; boot self-test with all four checks passing.
- Person detection; face enrolment, then recognition of the enrolled person across leave-and-return rounds.
- Voice commands. Without the hub, lamp and AC commands are answered "I couldn't do that".
- Gestures at close range (thumbs-up, open palm). Not yet tried as the answer to a live question.
- A bottle placed on the floor: detected, asked about, answered "yes" by voice, audited as not executed
  (`live_spill_20261205_113136.json`). Typed STOP puts SAHAY in safe idle; release resumes it.

Not working or not verified:
- Liquid spills: not demonstrated. The layer 2 classifier failed on a wet carpet
  (`live_spill_classifier_probe_20261205_1159.json`) and stays off.
- LiDAR and the ESP32 hub (lamp, IR, AC): future work. Code and PC tests exist; never run on hardware.
- The spec §21 trials are NOT MEASURED. `deck/results_table.md` is generated from `results/` and shows
  each of those rows as NOT MEASURED until its trial file exists.

Known limits:
- The ESP32 I/O hub (IR to the AC, LED ring, hardware STOP) is Phase 2 and not built. The runtime
  runs with `--no-esp32`; lamp and IR commands are answered "device not connected" and audited as
  not executed, so a "yes" to a spill prompt currently ends in "I couldn't do that".
- Spill detection uses layer 1 only (floor change against a clean reference). The trained
  classifier (layer 2) is off: its training data does not transfer to a real floor camera.
- The floor calibration in `config/zones.yaml` is a placeholder until it is redone on site
  with `tools/calibrate_floor.py`.
- The wake word is "sa hay": the Vosk model has no word "sahay" (`config/commands.yaml`).

## Hardware

- Wall head: USB camera, USB microphone, USB speaker (a USB-C headset works for development).
- Floor pod: Jetson Orin Nano 8 GB Developer Kit (JetPack 6.2), 2D LiDAR (model to confirm) at ~200 mm.
- Low voltage only (12 V DC at most). Optional add-ons on the Jetson header: 12 V lamp through a
  logic-level MOSFET, a software STOP button, a BME280.
- Schematic: `hardware/sahay.kicad_sch` (PDF and PNG next to it), ERC 0 errors / 0 warnings,
  pins checked against the firmware by `hardware/pin_check.py`. Design schematic, to be verified on the bench.
- Bill of materials: `hardware/BOM.csv` and `hardware/BOM_NOTES.md`; `python3 tools/bom_totals.py`
  totals each section and reconciles it with the KiCad BOM.
- Enclosures: parametric CadQuery model in `cad/v2/` (`python3 cad/v2/build.py` writes STEP, STL,
  renders and a fit-check report). Draft: 31 dimensions are still datasheet or assumed values
  (`cad/v2/MEASURE_SHEET.md` lists what to measure).

## Software

Six processes started by `board/runtime/main.py`, talking over bounded queues and a
shared-memory frame ring, each sending a heartbeat every second:

| Process | Does |
|---|---|
| `p_capture` | camera frames into shared memory, microphone audio |
| `p_vision` | YOLOX-tiny person detection (TensorRT), YuNet + SFace faces, spill layer 1 |
| `p_gesture` | MediaPipe thumbs-up / open palm, only while a prompt is waiting |
| `p_audio` | Vosk grammar recognition, Piper speech from pre-rendered prompts |
| `p_io` | LiDAR presence; ESP32 link (Phase 2) |
| `p_brain` | severity policy engine, confirm-before-act FSM, tokens, watchdog, audit log |

Safety: a process silent for 3 s puts SAHAY in SAFE-IDLE (every token revoked). At boot SAHAY
stays in SAFE-IDLE until every self-test check passes. A module that fails to load reports a
fault and stops, so it can never hide behind heartbeats. Thresholds live in `config/*.yaml`.

## Running it

On this PC:

```bash
make check                      # tests, banned-pattern scan, config validation
```

On the Jetson (everything lives in `/home/orin/sahay-stage3`, with a venv made by
`python3 -m venv --system-site-packages .venv` so it uses JetPack's TensorRT and OpenCV):

```bash
tools/bringup/sync_to_board.sh HEAD                      # from this PC: copy the committed tree
bash tools/bringup/build_engines.sh                      # on the board: TensorRT engine + parity
.venv/bin/python tools/bringup/boot_check.py             # boot self-test with camera and mic
.venv/bin/python -m board.runtime.main --profile demo --no-esp32 --no-lidar
.venv/bin/python -m webapp.server                        # web app on http://127.0.0.1:8765
```

Model files are not in git; each `models/*/download.sh` fetches them and checks a pinned SHA-256.
Licences are quoted in `models/*/LICENSES.md` and `docs/REFERENCES.md`.

Web app (`webapp/`, React + TypeScript UI in `webapp/ui`, built to `webapp/dist`, which is committed so
the Jetson needs no Node.js; rebuild with `cd webapp/ui && npm install && npm run build`):
live camera with detections, LiDAR floor map, conversation, the pending
question, every audited decision, process health and boot checks. It can start and stop the
runtime, send STOP / resume (same as the physical override) and typed commands, which use the
speech grammar and the same rules; it cannot answer a Tier 1 question for the resident.
Loopback only by default (use an SSH tunnel: `ssh -L 8765:127.0.0.1:8765 orin@<jetson-ip>`);
`--lan` needs the access key it prints.

Lab PC without a board: `python3 -m venv .venv && .venv/bin/pip install -r requirements-pc.txt`, download the
models, then `tools/lab_check.py person|face|gesture|voice` runs the real modules on sample files, and
`board.runtime.main --source file --path VIDEO --audio-path WAV --person-backend onnxruntime` runs everything.
Results from a PC are labelled `"platform": "lab-pc"` and are never Jetson numbers.

Setup and trials, in order: `tools/calibrate_floor.py` (4 tape markers plus a check point),
`tools/tune_spill.py`, `tools/enroll_face.py` (signed consent required; no images kept),
`tools/run_trials.py` for each spec §21 trial, then `tools/make_results_table.py` and
`tools/make_deck_assets.py`.

## Repository

```
board/      runtime code (runtime, vision, audio, interaction, brain, policy, io, capture, actuation, audit)
common/     config loading and validation, event schemas
config/     every threshold and setting (YAML)
tests/      unit and integration tests (fakes live only here)
tools/      bring-up, calibration, enrolment, tuning, trials, deck images
webapp/     web app: Python server (server.py), React UI source (ui/), built UI (dist/)
models/     download scripts and licences (weights are not committed)
results/    raw measurement files
hardware/   KiCad schematic, BOM, wiring
cad/v2/     enclosure CAD and its outputs
firmware/   ESP32 hub firmware (Phase 2)
training/   spill classifier training code (layer 2, currently off)
deck/       results table, sources, and deck/assets/ images for the Stage 3 slides
docs/       consent, FMEA, references, standards, master brief
```

Rules for anyone changing this repo: `STANDING-RULES.md`.
