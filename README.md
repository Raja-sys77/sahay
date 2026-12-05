<div align="center">

# SAHAY · सहाय

**A room assistant that asks before it acts**

On-device spatial assistance for older and low-vision people who live alone

Vishwakarma Awards 2026-27 · Theme 9: HCI 2.0 · `VK26-AU-HCI-0095`

[Overview](#overview) · [Architecture](#system-architecture) · [How it works](#how-it-works) · [Features](#features) · [Results](#results) · [Hardware](#hardware) · [Quick start](#running-it) · [Roadmap](#roadmap)

</div>

## Overview

Someone with low vision may not see a new object on the floor, find a remote, or know who has walked
in. SAHAY stays in the room, needs no wearable or screen, and speaks to them. It runs entirely on a
Jetson Orin Nano, and it never takes a risky action without a clear "yes".

## System architecture

![SAHAY system architecture](docs/images/architecture.png)

## How it works

1. **Sense:** camera and microphone watch and listen.
2. **Understand:** people, faces, new floor objects, speech and gestures are recognised on the device.
3. **Decide:** the policy engine picks a tier by risk.
4. **Ask:** "Something is on the floor in the walkway. Shall I turn on the light?"
5. **Act:** only on a confirmed answer, using a single-use signed token. Every decision is logged.

| Tier | Behaviour | Example |
|---|---|---|
| 1 | Ask first | floor hazard |
| 2 | Act silently | presence-based light |
| 3 | Announce | unknown person |

**Safety:** silence means no action. If any process stalls for 3 s, SAHAY enters safe idle and revokes
all tokens. If a device is not connected, it says it couldn't do that.

## Features

**In the current prototype**
- Person detection with TensorRT acceleration
- Face enrolment, greeting by name, unknown-person announcement
- New-object-on-floor detection with a spoken question and voice answer
- Offline voice commands and spoken replies
- Thumbs-up and open-palm recognition
- Web dashboard: live video, conversation, audit trail, system health, STOP

**Designed, integration pending**
- ESP32 hub: IR control of the AC, lamp, LED ring, temperature sensor, hardware STOP
  (firmware compiles; not yet run on hardware)
- 2D LiDAR presence and obstacle mapping (a sensor streaming LDROBOT-format data is read on the Jetson
  and drawn on the dashboard map; the one informal presence test did not pass, obstacle detection is untested)
- Liquid-spill recognition (a classifier is trained but does not yet work on real floors)

## Results

| Measurement | Result |
|---|---|
| Person detector on Jetson (engine call, median) | 15.5 ms, against 80.0 ms on CPU |
| Vision loop rate | 19.4 Hz |
| Floor object: detect, ask, voice "yes" | 1 of 1 live trial (no appliance connected) |
| Spill classifier, public test images, offline | 91.1% accuracy (n = 370); failed on a live wet carpet |

Live checks were single sessions in one lab room on 5 Dec 2026. Home trials, night-time and user
testing are still to be done. Raw files are in [`results/`](results/).

## Hardware

![Enclosure design: wall head, floor pod, STOP pad](docs/images/enclosure.png)

*CAD design, not yet manufactured.*

| Item | Details |
|---|---|
| Compute | Jetson Orin Nano 8 GB Developer Kit |
| Prototype I/O | USB camera, USB-C headset |
| Planned I/O | 2D LiDAR, ESP32 hub (IR, BME280, LED ring, lamp, STOP) |
| Design files | [schematic](hardware/sahay_schematic.pdf), [BOM](hardware/BOM.csv), [CAD](cad/v2/), [firmware](firmware/esp32/) |

Low voltage only. Enrolment needs consent and keeps no images ([consent](docs/CONSENT.md)).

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

## Roadmap

We are committed to completing these after the Stage 3 submission:

1. Connect the ESP32 hub and verify AC and lamp control by voice.
2. Validate LiDAR presence and obstacle detection, and calibrate zones.
3. Collect real floor data and retrain spill recognition.
4. Run accuracy and false-alarm trials.
5. Build the enclosures and test in homes with consenting users.

## Project journey

| Stage | Outcome |
|---|---|
| 1: Proposal | Problem and three-tier interaction |
| 2: Design | Policy engine, confirmation logic, token gate, first schematic and CAD |
| 3: Prototype | Running system on the Jetson, web dashboard, revised schematic and CAD |

Files cited in the Stage 2 submission are in the
[earlier snapshot](https://github.com/Raja-sys77/sahay/tree/350392d). Its 3 ms detector figure is
superseded by the result above.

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
firmware/   ESP32 hub firmware
training/   spill classifier training code (currently off)
deck/       results table, sources, and deck/assets/ images for the Stage 3 slides
docs/       consent, FMEA, references, standards, master brief
```

Rules for anyone changing this repo: `STANDING-RULES.md`.
