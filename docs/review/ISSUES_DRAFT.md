# Issue drafts from the 2026-12-03 review (to file with label `agy-todo`)

(I-12 was merged into I-3.) GitHub refused issue creation from the review session (`403 Resource not accessible by integration`). Each block below is one issue. Spec section numbers refer to the Stage 3 spec, which was not available to the reviewer. Check them against the spec when filing.

---
### I-1 [P0] p_audio misses heartbeats while speaking → watchdog SAFE-IDLE in the spill scene
Labels: `agy-todo`, `needs-hardware`
**Problem.** `board/audio/tts.py:204` plays prompts with a blocking `subprocess.run(aplay …)` inside the p_audio main loop (`board/runtime/procs.py run_audio`), and with Piper synthesis too if the WAV isn't pre-rendered. No heartbeat is sent meanwhile. `HEARTBEAT_S=1`, `DEAD_AFTER_S=3`; `spill_ask` is ~16 words (~5 s).
**Evidence.** `Watchdog(['p_audio'], dead_after_s=3)` with a heartbeat at t=0 → `dead_procs(current_time=3.5) == ['p_audio']`.
**Spec.** §9 (watchdog), §14 (TTS).
**Acceptance.** A unit test plays a ≥ 6 s WAV through `run_audio` (stand-in player that blocks 6 s) while p_brain's `Watchdog` runs, and SAFE-IDLE is not entered. Then on the Jetson: the full spill prompt plus re-prompt, 10/10 runs without SAFE-IDLE, with the audit log attached.

### I-2 [P0] SAFE-IDLE never clears after STOP release or a recovered fault
Labels: `agy-todo`
**Problem.** `procs.py:626-629` clears SAFE-IDLE only when `safe_idle_cause == "booting"`. After `override_pressed`, `watchdog_dead:*` or `fault:*`, the system stays inert until a restart. `prompts.yaml safe_idle` says "until I'm restarted", so it may be intended. Confirm against §9.4–9.5. Combined with I-1, one long prompt ends the demo.
**Acceptance.** Behaviour matches §9 exactly, with a test for each cause (override press/release, watchdog dead then alive, fault). If manual restart is intended, the demo script must put STOP last and the runbook must say how to restart in < 30 s.

### I-3 [P1] Spill classifier: retrain on our own floor data; report held-out real-floor accuracy
Labels: `agy-todo`, `needs-hardware`
**Problem.** Classes map 1:1 onto source datasets. The only unseen-source test (Flood-detection) is 1–5/30 correct. "Evening" is a re-tint of the same crops. A blank black frame → `liquid` p=0.61 > `CLS_MIN_CONF`. See `docs/review/REVIEW_20261203.md` §2 and `data/spill/PROVENANCE.md` §5.
**Spec.** §13 (layer 2), §18.1.
**Acceptance.** ≥ 3 capture sessions on the demo floor (liquid / shadow-light / object, day and evening) with `tools/capture_spill.py`. Every class has data from ≥ 2 sources. One whole session held out and never used for training or model selection. `results/spill_cls_eval.json` reports per-source accuracy on it. A black/blank frame is not `liquid` above threshold. Deck number replaced by the held-out-session number.

### I-4 [P1] Spill training data licences
Labels: `agy-todo`
**Problem.** As stated on each page (2026-12-03): yrpark/dataset_wipe_spilled_water has **no licence**; danypetkar/Floor has **no licence**; Flood-detection is free only "as long as the YOLOv8 LICENSE is satisfied" (AGPL-3.0); LibreYOLO/coco128 has **no licence stated**; ISTD is an "non-official" re-upload tagged MIT. `PROVENANCE.md` / `LICENSES.md` say "Open Research" and "CC-BY-4.0 / GPL-3.0", which are not on the pages. STANDING-RULES §10.
**Acceptance.** Each source either quotes its licence line verbatim with the URL, or is removed and the model retrained without it (ties into I-3).

### I-5 [P0] Hardware bring-up: firmware compile/flash, STOP latency, runtime on Jetson, 14 trials
Labels: `agy-todo`, `needs-hardware`
**Problem.** HANDOVER §g: nothing ran on hardware. Firmware has never compiled (the reviewer's PlatformIO toolchain download was blocked). STOP is polled in `loop()`, so latency depends on the longest blocking call.
**Acceptance.** `pio run` log committed. Flash log plus `boot` event captured over serial. STOP press → lamp-off latency measured (scope or high-speed video), 20 trials, raw numbers in `bench/results_*.json`. Host timeout tested by unplugging USB. `python3 -m board.runtime.main --profile demo` runs 30 min on the Jetson with `uname -a` pasted. All 14 rows of `deck/results_table.md` filled or left NOT MEASURED with a reason.

### I-6 [P1] KiCad: re-run ERC on KiCad 9; justify ignored checks; netlist vs firmware pins
Labels: `agy-todo`
**Problem.** Reviewer could not run KiCad 9. `hardware/erc_20261203.txt` ignores 4 check categories, including "Global label only appears once" and "Four connection points are joined together". There are 10 `PWR_FLAG` occurrences and 5 `no_connect`.
**Acceptance.** ERC report regenerated with no ignored categories, or a one-line justification per ignored category in `hardware/WIRING.md`. Netlist export (`kicad-cli sch export netlist`) checked by script: every firmware `PIN_*` in `main.cpp` lands on the labelled net. Schematic and deck labelled "design schematic, not yet built" until the breadboard photo exists.

### I-7 [P1] Deck: template compliance and real evidence
Labels: `agy-todo`, `needs-hardware`
**Problem.** Template comparison not possible (template not in repo). Maker Journey has no real photos. Footers and badges are 12 pt on 11 slides (rule ≥ 18 pt). Architecture diagram text is unreadable at slide size. Slide titles are numbered one off from page numbers. Slide 8 prints whatever the last 3 commits are at build time, so rebuild the deck last.
**Acceptance.** Slide-by-slide checklist against the official template committed in `deck/`. Every number traces to `results/` or `bench/`. Real bench clip, build photos and team ID photo. No text < 18 pt, or the template explicitly allows it.

### I-8 [P2] `config/enrolled.yaml` is tracked despite `.gitignore`
Labels: `agy-todo`
**Problem.** It is tracked since `919a13e` (placeholder IDs only, no names or embeddings). `.gitignore` does not apply to tracked files, so a real enrolment edit would be committed. Note: `git rm --cached` will delete the file on other checkouts at the next pull, so coordinate with the Jetson copy first.
**Acceptance.** `git ls-files config/enrolled.yaml` is empty. `make check` still uses `enrolled.example.yaml`. Real enrolment on the Jetson survives the pull.

### I-9 [P1] Token revocation on SAFE-IDLE is brain-local only
Labels: `agy-todo`
**Problem.** `BrainAdapter.enter_safe_idle` calls `self.auth.revoke_all()`, but p_io, p_audio and p_gesture each build their own `TokenAuthority` (`procs.py`). An already-queued token remains valid until TTL (2 s). The deck claims "revokes tokens".
**Acceptance.** Consumers reject any token issued before the latest `ring: safe_idle` they processed (e.g. an epoch counter in the token, checked on the consumer side). A test enqueues a lamp-on token, then SAFE-IDLE, and the consumer refuses the lamp-on.

### I-10 [P2] Hard-coded thresholds and CLI inconsistencies
Labels: `agy-todo`
- `conflict_window_s=0.5` hard-coded in `procs.py run_brain`. Move to `policy.yaml` timings.
- `confirm_fsm.py VOICE_YES/VOICE_NO` differ from `commands.yaml confirm_yes/confirm_no`. Load them from config.
- Rule 5 AC range `18–28` hard-coded (`engine.py`), while `io.yaml ir_codes` has `ac_22…ac_28` only. "Set AC to 20" sends a missing code. Align the range with the learned codes in config.
- `gesture_live` CLI uses `--file`; the others use `--path`.
- Pacing waits via `threading.Event().wait()` in `face.py:602` and `person.py:744` evade the `time.sleep` grep. Either allow them explicitly in the Makefile or use the process `stop_event`.
- `except Exception: pass` in `asr.py:467`, `gesture_live.py:218,224`, `audio_source.py:165-182`: log at debug at least.
**Acceptance.** `grep` for each literal returns only config loaders. Tests cover the 20 °C case.

### I-11 [P2] BOM follow-ups
Labels: `agy-todo`
Re-check the 4 Robu.in lines by hand (3, 12, 15, 24). Find a new source for line 23 PETG (dead link, now UNPRICED) and line 18 speaker (out of stock). Remove the pre-review totals from `BOM_NOTES.md` §2–4 or mark them superseded.
**Acceptance.** Every line has a working link and a price read on the date shown.

### I-13 [P1] Rule 7 demo scene: Tier 1 "turn on the light?" when Rule 12 already turned it on
Labels: `agy-todo`
**Problem.** Probe through the real `BrainAdapter`: `person_present` → Rule 12 Tier 2 `lamp on` is sent first. The following spill prompt asks to turn on a lamp that is already on, so the confirmed action has no visible effect. Demo script 0:30–1:20 runs exactly this sequence.
**Acceptance.** Per §7: either Rule 7 is not offered when the lamp is already on (announce only), or the confirmed action is visibly different. A test covers person → spill → confirm and checks the observable output.

### I-14 [P1] CAD: caliper-measure parts; resolve LiDAR stand vs D21
Labels: `agy-todo`, `needs-hardware`
**Problem.** `cad/measurements.yaml` has no measured values (all `datasheet_nominal_pending_caliper` / `stage3_spec_requirement`). `cad/sahay_lidar_stand.*` and deck "200 mm LiDAR stand" may contradict D21 (LiDAR stays on the parked AMR); `measurements.yaml` describes it as a mount on the AMR deck. Not deleted. Decide.
**Acceptance.** Each part has `source: caliper_measured` with value and date. Fit test of printed parts photographed. D21 decision written in `cad/` and reflected in the deck.
