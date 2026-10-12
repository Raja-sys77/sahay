# SAHAY — Master Brief

**Internal source of truth. Version 1.0, 20 September 2026.**

This file is self-contained. A person or an AI reading only this file, with no chat history, should be able to continue any task on this project without asking questions.

**Evidence tags used throughout:** `[VERIFIED — source]` checked against a real source; `[ESTIMATE — basis]` a reasoned number with its basis stated; `[ASSUMPTION]` a working assumption not yet tested; `[UNKNOWN — must test]` an open question that must be measured.

---

## 0. How to use this file with another AI

### 0.1 Copy-paste context preamble

> You are helping me with SAHAY, a hardware project for the Vishwakarma Awards 2026-27 (Theme 9: HCI 2.0). I am pasting a Master Brief below. Treat it as the single source of truth. Read it fully before answering.
>
> SAHAY is a fixed, retrofit, on-device spatial assistant for older and low-vision adults living alone. A camera, microphone array and 2D LiDAR feed on-device perception. A severity policy engine grades every candidate action by reversibility and risk and picks one of three behaviours: **Tier 1 (routine)** = ask first, confirm by voice OR gesture, silence means no action; **Tier 2 (ambient)** = act silently; **Tier 3 (safety-adjacent)** = act and escalate to a caregiver. Prompts are spatially grounded ("water on the floor near the door") using a one-time static LiDAR zone map. Everything runs locally; the internet is used only for the optional caregiver alert.
>
> My task for you is: [STATE TASK]. Use the chapter numbers in the brief to ground your answer.

### 0.2 Standing rules for the assistant

1. **Do not invent facts.** No fabricated prices, benchmarks, patents, datasets, model names or citations. If you do not know, write `[UNKNOWN — must test]`.
2. **Keep the terminology exactly.** Tier 1 / Tier 2 / Tier 3; severity policy engine; spatial grounding; zone map; confirm-before-act; audit log. Do not rename tiers or invent synonyms.
3. **Respect the frozen scope** in Chapter 5. If you think something should be added, say so separately — do not silently widen scope.
4. **Tag uncertainty** on every non-trivial claim using the four tags above.
5. **Two registers.** The jury-facing submission (Chapter 16) uses no brand names and no status tags. This internal brief uses both freely. Never leak internal voice into jury-facing text.
6. **Never claim a check passed unless you ran it.**

---

## 1. Snapshot

**The idea.** SAHAY is a fixed sensing head that sits in one room of an older person's home. It watches for everyday household hazards — a spill on the floor, an obstruction in a walkway — and for context such as occupancy and whether a person entering is known. It then decides *how* to involve the resident based on how risky and how reversible the action would be: ask first, act silently, or act and escalate. Prompts are spoken and mirrored as a light cue, and confirmation is accepted by voice or by gesture. All inference runs on the device in the room.

**One-sentence pitch.** SAHAY is a retrofit room assistant that grades every action by risk and asks before it acts, so an older person with low vision can handle household hazards without a screen, a wearable, or someone watching a camera feed.

**Locked scope (frozen for Stage 1 and the December prototype).**

- Tier 1 hazard loop: detect → locate → speak → confirm by voice or gesture → actuate.
- Tier 2 ambient: occupancy-driven lighting; unoccupied power-save.
- Tier 1 climate: propose a temperature step, confirm, send via infrared.
- Visitor / unknown-person spoken announcement.
- One-time static LiDAR zone map with installer-named zones.
- Local audit log.

**Explicit non-goals.**

- Not a fall detector. Fall detection is **not** claimed, demoed or validated.
- Not a medical device. No diagnostic, vital-sign or health claim.
- No cloud processing, no video recording, no remote live video.
- No mobility. The unit does not move.
- No dynamic SLAM. The LiDAR scan is one-time and static.
- No multi-room mesh in the prototype.
- No mobile app.

---

## 2. Competition brief

**Programme.** Vishwakarma Awards 2026-27, Maker Bhavan Foundation. National hardware challenge for student teams of 2-5 from recognised Indian STEM and Design institutions. A significant, demonstrable hardware component is mandatory. `[VERIFIED — competition site supplied by user]`

**Theme 9: HCI 2.0 — Designing Interaction Beyond Chat.** "Designing Intent-Driven, Physical, Spatial, and Multi-Sensory Hardware Interfaces for the Next 50 Years." Mentor institute: Ashoka University.

Theme questions, verbatim:
- What replaces applications when computers understand intent?
- How should interfaces coordinate speech, gesture, vision, gaze and touch?
- When should AI communicate explicitly, and when should it remain invisible?
- How can systems infer context without becoming intrusive?
- How should humans supervise increasingly autonomous computational systems?

SDG alignment: SDG 9; SDG 10 (reduced inequalities via accessible control interfaces). ANRF alignment: AI, HCI, Cyber-Physical Systems.

Focus areas: (1) Spatial Computing & Intent-Driven Physical Interfaces; (2) Tangible, Haptic & Multi-Modal Interfaces; (3) Agentic Hardware & Embodied Intelligent Systems.

**How SAHAY answers the theme questions directly** — use this in the pitch:

| Theme question | SAHAY's answer |
|---|---|
| What replaces applications? | The room. A spoken, located prompt replaces opening an app and reading a screen. |
| How to coordinate modalities? | Two output channels always (speech + light), two input channels accepted interchangeably (voice OR gesture). |
| When explicit, when invisible? | That is exactly the tier decision: Tier 2 invisible, Tier 1 explicit, Tier 3 explicit and escalating. |
| Context without intrusion? | On-device only, no recording, hard exclusion zones, consented face enrolment, local audit log. |
| How should humans supervise autonomy? | Graded supervision: authority is retained where actions are irreversible or risky, released where they are not. |

**Stages and dates.**

| Stage | Window | Required output |
|---|---|---|
| Application & shortlisting | 10 Aug – 20 Sep 2026 | Application form + written proposal (.doc). No PPT, no video. |
| Design Specification | Sep – Oct 2026 | Design proposal deck (PPT). No prototype video required. |
| Prototype | Oct – Dec 2026 | Working prototype video (3 min) + updated PPT |
| Semi-finals (virtual) | Dec 2026 – Jan 2027 | 5-minute presentation with prototype demo |
| Finals | Dec 2026 – Feb 2027 | 3-day bootcamp + physical demo and pitch |

Ashoka University track: online interviews Dec, finalists announced Dec; bootcamp and final pitch Jan. `[VERIFIED — competition site]`

**Prizes.** ₹2,00,000 first / ₹1,00,000 second / ₹50,000 third per theme; ₹30,000 prototyping grant for every finalist team. `[VERIFIED — competition site]`

**Judging criteria (official, verbatim).** Relevance; Effectiveness; Clarity; Uniqueness; Patentability (IP belongs to team members); Commercial Viability; Fact Check; Ease of Use.

**Stage 1 template (the eight required headings).** Title; Problem Statement (one statement); Solution proposed; Implementation Plan; Safety and Efficiency Analysis; Scalability and Future Development; Innovation Advantage; Visual Impact & User Journey.

**Rules worth knowing.** Teams may apply with multiple ideas, across multiple themes, and a student may be on multiple teams. Six-month build-and-mentor journey. Prior work is allowed.

**Current status.** Stage 1 submission written and verified (Chapter 16). Not yet submitted at time of writing.

---

## 3. Idea history and decision log

| # | Decision | Alternative considered | Reason | Status |
|---|---|---|---|---|
| D1 | Frame as accessible living for older / low-vision adults (SDG 10) | Generic smart-home convenience gadget | Convenience framing is a vitamin, not a painkiller, and scores badly on Relevance. Accessibility framing makes SDG 10 substantive rather than bolted on. | **Kept** |
| D2 | Severity-tiered autonomy as the core contribution | Uniform confirm-gating; uniform autonomy | Uniform confirm is abandoned within a week; uniform autonomy is a liability. Tiering answers two theme questions natively and is the strongest Clarity argument. | **Kept** |
| D3 | Dual-channel confirmation (voice OR gesture) | Voice only | Ceiling fans, accents, hearing aids switched off. A single channel is a single point of failure for exactly the user we target. | **Kept** |
| D4 | 2D LiDAR used for a one-time static zone scan | Full dynamic SLAM | Community reports of instability on low-cost A1-class units with common SLAM libraries `[VERIFIED — library documentation notes unresolved issues with A1-class units]`. A fixed device does not need SLAM. Static scan is a far simpler, well-supported use case. | **Kept, scope-limited** |
| D5 | Drop the off-the-shelf cloud camera as a component | Use a consumer 1080p cloud camera as the sensor | Community reports show broken streams, firmware lock and cloud dependence. Retained only as a price/capability benchmark, never as a build dependency. | **Dropped** |
| D6 | Caregiver alert layer specified, not demoed | Build the notification backend for December | Needs backend and notification infrastructure beyond a hardware prototype window. Describing it honestly is stronger than a half-working demo. | **Deferred to roadmap** |
| D7 | Fall detection excluded from all claims | Claim fall detection as a feature | No certification, no reliability validation possible in the window, and it pulls the product toward medical-device regulation. | **Dropped** |
| D8 | Infrared as the primary actuation path | Wi-Fi / Matter smart-appliance control | Matches the installed base of Indian homes. Network path is a supported architecture, not a second build. | **Kept** |
| D9 | Industrial (factory-floor) extension presented as architecture only | Build a second prototype for the factory case | Two builds in one Stage 1 dilutes the entry. Same engine, different thresholds — say it, don't build it. | **Deferred** |
| D10 | Jury-facing document uses zero brand names | Name the compute board and competitors | Named competitors invite direct comparison on their terms; naming components dates the document and invites "why that board?" | **Kept** |
| D11 | Removed the "~90% of events" claim | Keep it as a rhetorical figure | Unsourced and unmeasurable. Deleted outright rather than softened. | **Dropped** |
| D12 | Statistics cut to four, each with a reference | Many statistics, loosely sourced | Four defensible numbers beat ten vague ones under Fact Check. | **Kept** |

**What the validation changed.** Three things: the unsourced 90% figure was deleted; the cloud camera moved from component to benchmark; and the document voice moved from internal-audit ("we deliberately do not claim…") to confident third-person, because status tags and self-audit read as insecurity to a jury even when they are intellectually honest.

---

## 4. Users, problem and evidence

### 4.1 Personas

**Kamala, 74 — primary user.** Lives alone in Chennai. Moderate low vision (cannot comfortably read 9 pt text or a phone screen). Hearing is fine but she keeps a ceiling fan running most of the day. Owns a robot vacuum her son set up and which she has never commanded herself. Smartphone-capable for calls and voice notes only. Values independence and does not want to be watched.

**Ravi, 46 — the payer.** Kamala's son, works in Bengaluru, calls twice a day. Would pay for reassurance. Would *not* install a camera that streams his mother's living room to his phone — he knows she would object, and he would feel wrong watching. Wants to know something happened and was handled, not to see it.

**Shanthi, 52 — domestic help, 3 hours daily.** Present in the home unpredictably. Must not trigger intruder alerts once enrolled. Will not be trained on the system.

**Facility manager — secondary channel.** Runs a 40-unit senior living facility. Cares about installation time per unit, support burden, and whether one staff member can commission a room without an engineer.

### 4.2 Verified statistics

| # | Claim | Source | Tag |
|---|---|---|---|
| 1 | India had roughly 138 million adults aged 60+ in 2021; the 60+ share is projected to roughly double to over 20% by 2050 | UNFPA India Ageing Report 2023, and UN Population Division projections | `[VERIFIED — web search, Sep 2026]` |
| 2 | 14.3% of surveyed elderly live alone (15% urban, 13.4% rural); 41.9% of those had lived alone 5+ years | Agewell Foundation, *Study on Solo Aging*, survey of 10,000 elderly, Sep 2024 | `[VERIFIED — PTI report, Sep 2024]` |
| 3 | Fall prevalence among adults 60+ is 12.5% (13.6% women, 11.4% men) | LASI Wave 1 (2017-19), n=28,567, published BMC Geriatrics 2022 | `[VERIFIED — web search]` |
| 4 | ~34% of older adults have low vision; blindness 1.63%; falls rise with worsening visual impairment | LASI Wave 1, published BMC Public Health 2022 | `[VERIFIED — web search]` |
| 5 | Samsung Ballie was shelved: absent from CES 2026, described to Bloomberg as an internal "active innovation platform", sign-up page removed | Bloomberg via Android Authority / SamMobile / heise, Jan-Feb 2026 | `[VERIFIED — web search]` |

**Note on statistic 3 vs 4.** Different LASI analyses report fall prevalence between roughly 12% and 15% depending on the subsample and recall window; one review cites a range of 14–53% across Indian studies. Use 12.5% with its source, and do not present a single national fall figure as settled.

### 4.3 What is and is not claimed

**Claimed:** that screen-and-app interfaces exclude this user group; that a spoken, located, confirm-before-act interaction is usable by them; that hazards on the floor are a real and frequent household problem; that the system can detect, locate, prompt and actuate reliably enough to demonstrate — with the reliability envelope reported, including failures.

**Not claimed:** that SAHAY prevents falls; that it detects falls; that it reduces injury rates; any clinical outcome; any accuracy number not yet measured; that the underlying detection components are novel.

---

## 5. Locked feature specification

Status key: **DEMO** = must work live in December; **MOCK** = staged or scripted for the video, disclosed as such; **ROADMAP** = described only, never demoed.

| ID | Feature | Tier | Status | Acceptance criterion |
|---|---|---|---|---|
| F1 | Floor-hazard detection (liquid/obstruction) in a fixed zone | T1 | DEMO | Detects a ≥15 cm water spill on the demo floor surface within 5 s in ≥90% of 50 trials `[UNKNOWN — must test]` |
| F2 | Spatial grounding of the detection to a named zone | T1 | DEMO | Correct zone named in ≥95% of detections across 4 named zones |
| F3 | Spoken located prompt + light cue | T1 | DEMO | Prompt audible at 3 m over a running ceiling fan; LED state changes within 200 ms of speech start |
| F4 | Voice confirmation ("yes"/"no") | T1 | DEMO | ≥90% keyword recall at 3 m with fan on, ≤1 false accept in 50 trials |
| F5 | Gesture confirmation (thumbs-up / open palm) | T1 | DEMO | ≥90% recognition at 2-4 m in the demo lighting range |
| F6 | Timeout → no action, one re-prompt, then stop | T1 | DEMO | Zero actuations on any un-confirmed event across 50 trials. **Hard gate.** |
| F7 | Appliance dispatch (floor-cleaning robot) on confirm | T1 | DEMO | Robot starts within 3 s of confirmation in ≥95% of trials |
| F8 | Occupancy → lighting raise | T2 | DEMO | Light on within 2 s of entry; no prompt ever emitted |
| F9 | Vacancy → power-save | T2 | DEMO | Triggers after configured vacancy period; no false trigger with a seated still person for 10 min |
| F10 | Climate step via infrared, confirm-gated | T1 | DEMO | Correct IR code sent on confirm; system never states the appliance's resulting state |
| F11 | Known/unknown person announcement | T3 | DEMO | Enrolled faces recognised ≥90%; unknown announced, never used to lock/unlock anything |
| F12 | Local audit log | — | DEMO | Every decision logged with timestamp, tier, trigger, action, outcome; readable on device |
| F13 | Physical override / kill switch | — | DEMO | Cuts all actuation within 1 s regardless of system state |
| F14 | Caregiver alert (SMS/push) | T3 | ROADMAP | Not demoed. Described in documents only. |
| F15 | Learned routine baselines to suppress repeat prompts | T1 | ROADMAP | Not demoed. |
| F16 | Floor-projected hazard pointer | T1 | ROADMAP | Not demoed. |
| F17 | Multi-room coordination | — | ROADMAP | Not demoed. |
| F18 | Network/Matter appliance path | T1/T2 | ROADMAP | Architecture described; IR is the only built path. |

### 5.1 Do NOT build list

These are tempting and would sink the schedule. Do not start any of them before February 2027.

1. **Fall detection.** Reliability cannot be validated in the window; drags in medical-device questions.
2. **A mobile app.** The entire premise is that there is no app.
3. **Cloud dashboard / remote video.** Breaks the privacy architecture that is the differentiator.
4. **Dynamic SLAM / a moving unit.** D4, D9.
5. **Natural-language conversation / LLM dialogue.** Keyword spotting is enough; open dialogue adds failure modes and compute for no judging benefit.
6. **Custom PCB.** Off-the-shelf modules until after the finals.
7. **Multi-room mesh.** One room, done well.
8. **Speaker identification / voice biometrics.** Adds privacy exposure for no scored gain.
9. **Building the factory-floor variant.** D9.
10. **Battery operation.** Mains-powered; a fixed device near a socket is fine.

---

## 6. System architecture

### 6.1 Block diagram (Mermaid source)

```mermaid
flowchart TD
  subgraph SENSE[Sensing]
    CAM[Camera]
    MIC[Microphone array]
    LID[2D scanning LiDAR]
    TMP[Temperature sensor]
  end
  subgraph PERC[Perception - on device]
    HAZ[Hazard detector]
    PER[Person detector]
    FAC[Face embedding + match]
    GES[Gesture recogniser]
    KWS[Voice keyword spotter]
  end
  subgraph GROUND[Spatial grounding]
    ZMAP[Static zone map]
  end
  CTX[Context and state<br/>occupancy, time, known/unknown, recent events]
  POL[SEVERITY POLICY ENGINE<br/>grades by reversibility and risk]
  T1[Tier 1 - ask first]
  T2[Tier 2 - act silently]
  T3[Tier 3 - act and escalate]
  HCI[Human confirmation loop<br/>speech + light out, voice OR gesture in]
  ACT[Actuation<br/>IR, relay, appliance trigger]
  LOG[(Local audit log)]
  ALERT[Caregiver alert - ROADMAP]

  CAM --> HAZ & PER & FAC & GES
  MIC --> KWS
  LID --> ZMAP
  TMP --> CTX
  HAZ & PER --> ZMAP
  ZMAP --> CTX
  FAC --> CTX
  CTX --> POL
  POL --> T1 --> HCI --> ACT
  POL --> T2 --> ACT
  POL --> T3 --> ACT
  T3 -.-> ALERT
  GES --> HCI
  KWS --> HCI
  ACT --> LOG
  POL --> LOG
```

A rendered version of this architecture, in the form used for the jury document, is `SAHAY_Figure1_System_Pipeline.png`.

### 6.2 Modules, responsibilities and interfaces

| Module | Responsibility | Input | Output |
|---|---|---|---|
| `capture` | Owns camera and mic; publishes timestamped frames and audio chunks | hardware | `Frame`, `AudioChunk` |
| `perception` | Runs detectors on a schedule set by the scheduler; never decides anything | `Frame` | `Detection[]` |
| `grounding` | Maps a detection's image coordinates to a named zone | `Detection`, zone config | `LocatedEvent` |
| `context` | Maintains occupancy, time-of-day, known/unknown, recent-event memory | `LocatedEvent[]` | `ContextState` |
| `policy` | The only module that decides. Pure function of (`LocatedEvent`, `ContextState`, policy config) → `ActionPlan` | events + state | `ActionPlan` |
| `interaction` | Runs the T1 confirm state machine; owns TTS and LED | `ActionPlan` | `ConfirmResult` |
| `actuation` | Executes IR / relay / appliance commands. Refuses any command without a valid authorisation token from `policy` | `ActionPlan` + token | device commands |
| `audit` | Append-only local log | everything | log file |
| `scheduler` | Duty-cycles perception models to hold compute and thermals | `ContextState` | model enable/disable |

**Design rule:** `perception` never calls `actuation`. All paths go through `policy`. This is what makes the tier guarantee auditable and is the single most important structural property of the codebase.

### 6.3 Message schemas

```json
// LocatedEvent
{
  "event_id": "evt_20261203_081402_113",
  "ts": "2026-12-03T08:14:02.113+05:30",
  "type": "floor_hazard",
  "subtype": "liquid",
  "confidence": 0.87,
  "bbox": [412, 588, 233, 141],
  "zone": "kitchen_door",
  "zone_confidence": 0.95,
  "area_est_cm2": 640
}
```

```json
// ActionPlan
{
  "plan_id": "pln_20261203_081402_113",
  "event_id": "evt_20261203_081402_113",
  "tier": 1,
  "action": "dispatch_floor_cleaner",
  "prompt_text": "Water on the floor near the door. Shall I send the cleaner?",
  "requires_confirmation": true,
  "confirm_channels": ["voice", "gesture"],
  "timeout_s": 20,
  "max_reprompts": 1,
  "reason": "T1: irreversible-ish actuation, reversible outcome, non-urgent"
}
```

```json
// ConfirmResult
{
  "plan_id": "pln_20261203_081402_113",
  "outcome": "confirmed",          // confirmed | declined | timeout
  "channel": "gesture",             // voice | gesture | none
  "latency_ms": 4120
}
```

```json
// AuditRecord
{
  "ts": "2026-12-03T08:14:06.233+05:30",
  "event_id": "evt_...", "plan_id": "pln_...",
  "tier": 1, "action": "dispatch_floor_cleaner",
  "confirmed_by": "gesture",
  "executed": true,
  "result": "ok",
  "policy_version": "1.0.3"
}
```

### 6.4 Tier 1 confirm-loop state machine

```
IDLE
 └─ LocatedEvent + policy → tier 1 ──────────────► PROMPTING
PROMPTING   (speak prompt, LED = amber, start timeout T_CONFIRM)
 ├─ voice "yes" | gesture thumbs-up ────────────► CONFIRMED
 ├─ voice "no"  | gesture open-palm ────────────► DECLINED
 ├─ timeout AND reprompts < MAX_REPROMPT ───────► PROMPTING (reprompt_count++)
 └─ timeout AND reprompts = MAX_REPROMPT ───────► ABANDONED
CONFIRMED   (LED = green) → issue token → ACTUATING → LOGGED → IDLE
DECLINED    (LED = off) → log, suppress this zone for T_SUPPRESS → IDLE
ABANDONED   (LED = off) → log as "no action", suppress zone for T_SUPPRESS → IDLE
```

**Invariant (must be unit-tested):** no path from `PROMPTING` reaches `ACTUATING` without passing through `CONFIRMED`. Test ID `TEST-T1-SAFETY-01`.

### 6.5 Policy decision table with named parameters

| Condition | Tier | Action | Governing parameters |
|---|---|---|---|
| `floor_hazard`, area ≥ `AREA_MIN`, subtype in `WET_SET`, occupancy = present | 1 | prompt → dispatch cleaner | `AREA_MIN`=200 cm², `T_CONFIRM`=20 s, `MAX_REPROMPT`=1 |
| `floor_hazard`, subtype in `OILY_SET` or area ≥ `AREA_HUMAN_ONLY` | 1 | prompt, **announce only**, no actuation | `AREA_HUMAN_ONLY`=2000 cm² |
| `floor_hazard`, occupancy = absent | — | log only, re-evaluate on return | `T_VACANCY` |
| `temp` > `TEMP_HIGH` for `TEMP_DWELL`, occupancy = present | 1 | prompt → IR temperature step | `TEMP_HIGH`=30 °C, `TEMP_DWELL`=10 min |
| `person_entered`, occupancy transitions absent→present | 2 | raise lighting | `LUX_TARGET`, `T_LIGHT_ON`=2 s |
| occupancy absent for `T_VACANCY` | 2 | power-save / dim | `T_VACANCY`=20 min |
| `face_unknown` at entry zone, time in `QUIET_HOURS` | 3 | announce + (roadmap) caregiver alert | `QUIET_HOURS`=22:00-06:00, `FACE_THRESH`=0.62 |
| `face_unknown` outside quiet hours | 3 | announce only | `FACE_THRESH` |
| Any zone with a plan in last `T_SUPPRESS` and unchanged state | — | suppress | `T_SUPPRESS`=15 min |
| Prompts issued in last hour ≥ `PROMPT_CAP` | — | suppress all T1 prompts | `PROMPT_CAP`=6/hour |

All values above are **`[ASSUMPTION]` defaults to be tuned during the data phase (Chapter 9)** — none is measured yet. They must live in `policy.yaml`, never hard-coded.

### 6.6 Configuration formats

```yaml
# zones.yaml — produced once by the commissioning scan
scan_id: scan_20261015_1
origin: {x_mm: 0, y_mm: 0, theta_deg: 0}
camera_homography: [[...],[...],[...]]   # image plane -> floor plane
zones:
  - name: kitchen_door
    spoken_as: "near the door"
    polygon_mm: [[1200,300],[2100,300],[2100,1400],[1200,1400]]
    exclusion: false
  - name: couch
    spoken_as: "by the couch"
    polygon_mm: [[300,1800],[1500,1800],[1500,2800],[300,2800]]
    exclusion: false
  - name: bedroom_doorway
    spoken_as: "the bedroom door"
    polygon_mm: [[2600,200],[3200,200],[3200,900],[2600,900]]
    exclusion: true        # hard exclusion, never processed
```

```yaml
# policy.yaml
version: 1.0.3
timings: {T_CONFIRM: 20, MAX_REPROMPT: 1, T_SUPPRESS: 900, T_VACANCY: 1200}
thresholds: {AREA_MIN: 200, AREA_HUMAN_ONLY: 2000, FACE_THRESH: 0.62, TEMP_HIGH: 30, TEMP_DWELL: 600}
limits: {PROMPT_CAP_PER_HOUR: 6}
quiet_hours: {start: "22:00", end: "06:00"}
tier_overrides: {}          # per-household tuning goes here, never in code
```

```yaml
# enrolled.yaml — embeddings only, no images
enrolled:
  - id: person_01
    label: "resident"
    embedding_file: emb/person_01.npy
    consented_on: "2026-10-15"
  - id: person_02
    label: "helper (daytime)"
    embedding_file: emb/person_02.npy
    consented_on: "2026-10-15"
```

### 6.7 Process model on the board

Four OS processes, message-passing over a local broker (ZeroMQ or equivalent) so any one can crash and restart without taking the system down:

1. `p_capture` — camera + mic, real-time priority.
2. `p_perception` — GPU-bound; hosts all models; obeys `scheduler` enable/disable.
3. `p_brain` — grounding + context + policy + interaction state machine + audit. CPU only, deliberately lightweight so it never waits on the GPU.
4. `p_actuation` — IR/relay/appliance I/O; holds the only handle to GPIO.

**Watchdog:** `p_brain` pings the others every 2 s. Any process silent for 6 s → the watchdog kills actuation authority and the system drops to SAFE-IDLE.

### 6.8 Latency budget (target, not measured)

| Segment | Target | Tag |
|---|---|---|
| Frame capture → hazard detection result | ≤ 700 ms | `[UNKNOWN — must test]` |
| Detection → zone grounding | ≤ 50 ms | `[ESTIMATE — polygon test is trivial]` |
| Grounding → policy decision | ≤ 20 ms | `[ESTIMATE — rule evaluation]` |
| Policy → speech start | ≤ 800 ms | `[UNKNOWN — depends on TTS]` |
| **Detection → prompt spoken (headline)** | **≤ 2.0 s** | `[UNKNOWN — must test]` |
| Confirmation utterance/gesture → actuation | ≤ 1.5 s | `[UNKNOWN — must test]` |

### 6.9 Failure and fallback modes

| Failure | Detection | Fallback |
|---|---|---|
| Perception process dies | watchdog | SAFE-IDLE; LED slow red; no actuation |
| GPU OOM / thermal throttle | model latency > 3× baseline | drop hazard detector to lower input resolution; disable face model; log degradation |
| Microphone fails | no audio frames 10 s | gesture-only confirmation; announce "voice not available" once |
| Camera fails | no frames 5 s | SAFE-IDLE; no tier can fire |
| LiDAR absent at boot | no scan file | run with zone map from file; if file missing, refuse T1 (cannot locate) and log |
| Appliance unreachable | no IR ack (none exists) / robot does not start | announce "I could not start the cleaner"; never claim success |
| Network down | ping | no effect on T1/T2; T3 caregiver alert queues locally |
| Power loss mid-action | boot flag | boot to SAFE-IDLE; never resume a stale plan |

### 6.10 Boot and recovery

1. Mount config; verify `zones.yaml` and `policy.yaml` checksums.
2. Load models; run a 5-frame self-test on a stored sample.
3. Verify actuation hardware present; do **not** send any command.
4. Enter SAFE-IDLE; require 30 s of stable operation before enabling T1.
5. Log a boot record with config versions.

### 6.11 Commissioning flow (installer-facing)

1. Mount the head 1.8–2.2 m high with the hazard zone in frame; connect mains.
2. Run `sahay commission --scan` → 360° LiDAR sweep, writes `scan_*.json`.
3. Walk the room; for each zone, stand in it and speak the name → writes `zones.yaml` with `spoken_as`.
4. Mark exclusions (bedroom, bathroom) → `exclusion: true`. Irreversible from the UI.
5. Enrol 2-3 faces with explicit spoken consent recorded in `enrolled.yaml`.
6. Pair IR appliances: `sahay commission --learn-ir ac` then confirm one command visibly.
7. Run `sahay selftest` → one scripted T1 loop end-to-end with the resident present.
8. Hand over: show the override switch and the phrase "no" / open palm.
---

## 7. Reverse-engineered stage-by-stage build table

Effort assumes a 3-person team (1 embedded, 1 CV/ML, 1 mechanical/design) working ~12 h/week each. `[ASSUMPTION — team composition; correct this if wrong]`

| Stage | Candidate open-source basis | Licence / status | Hardware | Known failure modes | Effort (person-days) | Risk |
|---|---|---|---|---|---|---|
| Sensing / capture | GStreamer or OpenCV capture; ALSA/PortAudio for mic | BSD/LGPL, actively maintained | USB camera, USB mic array | Frame drops under GPU load; USB bandwidth contention with two devices | 4 | Low |
| Hazard detection | YOLO-family detector fine-tuned; bootstrap from a public synthetic liquid-spill video dataset `[VERIFIED — such a dataset exists publicly]` | Check dataset licence before use — **do this first** | edge module | Sim-to-real gap; transparent liquid on reflective tile; glare; shadows read as spills | 18 | **High** |
| Person detection | Pretrained person class from the same detector, or a pretrained people-detection model | permissive | edge module | Occlusion; seated still person read as absent | 3 | Low |
| Face embedding + match | Open face-embedding model + cosine similarity against stored vectors; documented precedent on this hardware class `[VERIFIED — multiple public Jetson-class projects]` | permissive, maintained | edge module | Low light; profile faces; threshold tuning; domestic help mis-flagged | 8 | Medium |
| Gesture | Hand-landmark pipeline → simple classifier | permissive | edge module | Range >4 m; sleeves; backlight | 3 (**already working**) | Low |
| Voice keyword | Offline keyword spotter (small-footprint wake/command model) | permissive | mic array | Ceiling-fan noise; accent; TV audio | 10 | **High** |
| TTS | Offline neural or formant TTS | permissive | speaker | Latency; intelligibility to hearing-impaired users | 4 | Medium |
| LiDAR scan + zone map | 2D LiDAR Python driver; static occupancy grid; no SLAM | permissive, maintained | 2D LiDAR | Driver instability; mirror/glass surfaces; homography calibration error | 8 | Medium |
| Camera→floor homography | OpenCV `findHomography` with 4 floor markers | BSD | — | Calibration drift if the head is bumped | 4 | Medium |
| Policy engine | Own code. Pure function, no library needed | — | — | Scope creep into "smart" heuristics; keep it a table | 6 | Low |
| Confirm state machine | Own code | — | — | Race between voice and gesture confirm; double actuation | 5 | Medium |
| IR actuation | GPIO IR LED + `lirc`-style learn/replay `[VERIFIED — long-established pattern]` | GPL — note licence if distributing | IR LED, transistor driver | **Stateless appliances: cannot read back real state**; code learning failures on some remotes | 6 | Medium |
| Relay lighting | GPIO → opto-isolated relay board | — | relay module | **Mains safety**; inrush; chatter | 4 | **High (safety)** |
| Appliance trigger | IR or physical button actuation on the cleaner | — | cleaner | Robot ignores command if docked/charging | 4 | Medium |
| Audit log | Append-only JSONL + rotation | — | — | Disk fill | 2 | Low |
| Scheduler / duty-cycling | Own code over the model wrappers | — | — | Thrash if enable/disable oscillates | 4 | Medium |
| Enclosure | Printed or laser-cut | — | — | Thermals; LiDAR needs clear 360°; camera FOV obstruction | 10 | Medium |
| **Total** | | | | | **~103 p-d** | |

**Blockers and fallbacks.**

- **Sim-to-real spill detection is the single real blocker.** Fallback ladder: (a) fine-tune on own real footage; (b) add a simple wet-specular-reflection classical CV cue as a second vote; (c) restrict the demo claim to a defined floor surface and lighting range and *say so*; (d) last resort — demo with a high-contrast liquid (e.g. tea) and report water separately.
- **Voice in fan noise.** Fallback: gesture is a first-class channel, not a backup, so the demo survives a total voice failure. This is a design-level hedge, already made.
- **IR learning fails on a given remote.** Fallback: use a different appliance for the demo; note the limitation.

---

## 8. Compute budget and benchmark plan

**Target board.** An edge AI computing module with GPU acceleration in the Orin Nano class. Faster than the older Nano generation on which the public face-recognition precedents ran. `[VERIFIED — precedent projects exist on the older, slower generation]`

**Known reference point.** A public face-recognition deployment on the *previous-generation* Nano reported roughly 5 FPS for embedding + match. `[VERIFIED — public project report]` This is a floor, not a prediction for our board.

**The unprofiled risk.** Nobody has measured spill detection + person detection + face + gesture + keyword spotting running *concurrently* on this board. `[UNKNOWN — must test]` Do not write any FPS or latency number into any deliverable until this is measured.

### 8.1 Scheduling strategy (duty-cycling)

| Model | When it runs | Rationale |
|---|---|---|
| Person detector | always, low resolution, ~5 FPS | cheapest gate for everything else |
| Hazard detector | always, ~2 FPS | hazards are not time-critical at sub-second scale |
| Face embedding | **only** on person-entered-frame events, at entry zone, max 1 Hz for 5 s | the expensive model; no reason to run it continuously |
| Gesture | **only** while a T1 prompt is pending, ~10 FPS | bounded 20 s windows |
| Keyword spotter | always (CPU/DSP, not GPU) | cheap, and must catch "no" at any time |

This is the single biggest compute lever and it is free — it follows from the tier design.

### 8.2 Optimisation order

1. Export to the board's inference runtime (TensorRT-class) with FP16.
2. Reduce hazard-detector input resolution until accuracy degrades measurably; stop one step before.
3. INT8 quantisation **only** if FP16 misses target, and re-measure accuracy — quantisation can silently hurt small-object detection, which is exactly what a spill is.
4. Batch nothing. Latency matters, throughput does not.

### 8.3 Benchmark plan with pass/fail gates

Run before the October Design Specification. Record every number in `bench/results_YYYYMMDD.json`.

| # | Measurement | Method | PASS | FAIL action |
|---|---|---|---|---|
| B1 | Per-model latency, isolated, FP16 | 500 frames each, report p50/p95 | — (baseline) | — |
| B2 | Concurrent latency, realistic schedule (8.1) | 30-min soak, p95 | hazard p95 ≤ 700 ms | drop resolution, then drop face to on-demand only |
| B3 | Detection → prompt spoken | instrumented end-to-end, 50 events | p95 ≤ 2.0 s | profile TTS; pre-synthesise the fixed prompt fragments |
| B4 | Sustained thermals | 60-min soak at ambient 32 °C | no throttle, or ≤10% clock loss | add heatsink/fan; reduce duty cycle |
| B5 | Memory headroom | peak RSS + GPU mem | ≥15% free | unload face model between events |
| B6 | Power draw | inline meter, 60 min | ≤ board rating, stable | — |
| B7 | 24 h stability | run overnight ×2 | zero unplanned restarts | fix before any demo |

**Rule:** if B2 or B3 fails, the correct response is to cut a model from the concurrent set (e.g. make face detection entry-zone-only), **not** to quietly lower the claim later.

---

## 9. Data plan

**Problem.** The public spill dataset is synthetic. Zero-shot transfer to a real Indian home floor is unproven. `[ASSUMPTION — treat transfer as failed until measured]`

### 9.1 Collection protocol (cheap, safe, 2-3 days)

- **Liquids:** water, tea with milk, plain milk, cooking oil, a fizzy drink. Five types.
- **Surfaces:** vitrified tile (glossy), matte ceramic, cement/red-oxide, a rug edge. Four surfaces.
- **Lighting:** bright daylight, overcast daylight, single warm bulb at night. Three conditions.
- **Volumes:** ~50 ml, ~200 ml, ~500 ml.
- **Confounders — record these deliberately, they are the false-positive set:** sunlight patches, shadows, dark floor mats, a glossy magazine, a phone on the floor, a wet footprint, a reflective steel bowl.
- Target: **≥ 600 labelled frames** across the grid, plus ≥ 300 confounder frames. `[ESTIMATE — enough to fine-tune a detector head and to measure, not enough to claim generality]`
- **Safety:** spill on a tarpaulin-bounded area, mop immediately, no one walks the wet zone during capture, no oil on a walkway.

### 9.2 Splits and measurement

- Hold out **one entire surface** and **one entire lighting condition** from training. This measures generalisation, not memorisation.
- Report per-condition recall and per-condition false positives per hour. A single mAP number is misleading for this product.
- Headline metrics to report honestly in December: recall at the operating threshold, false positives per 8-hour day, and the worst-case condition named explicitly.

### 9.3 Sim-to-real test

1. Evaluate the synthetic-only model on the real held-out set → record. This number is the honest "zero-shot" result.
2. Fine-tune on real training split → re-evaluate → record the delta.
3. Report both. The delta is a genuinely interesting engineering finding and plays well under Clarity.

### 9.4 Labelling

CVAT or Label Studio, polygon or box, single class `liquid` plus `obstruction`. Two labellers on a 10% overlap to measure agreement. `[ASSUMPTION — agreement will be lower than expected on thin water films; check it]`

---

## 10. Hardware

**Every price below is `[UNKNOWN — must price]`.** Nothing here has been checked against a live Indian retail listing. Fill this table from current listings before the October deck, and put the source and date in the last column.

| Item | Class | Qty | Prototype ₹ | Production (1k) ₹ | Source + date |
|---|---|---|---|---|---|
| Edge AI module w/ GPU (dev kit) | compute | 1 | `[UNKNOWN]` | production module instead | |
| USB camera, ≥1080p, wide FOV | sensing | 1 | `[UNKNOWN]` | | |
| USB microphone array | sensing | 1 | `[UNKNOWN]` | | |
| 2D scanning LiDAR (~6 m) | sensing | 1 | `[UNKNOWN]` | omit in single-zone variant | |
| Temperature/humidity sensor | sensing | 1 | `[UNKNOWN]` | | |
| IR LED + driver transistor | actuation | 1 | `[UNKNOWN]` | | |
| Opto-isolated relay module | actuation | 1 | `[UNKNOWN]` | | |
| RGB LED indicator | interaction | 1 | `[UNKNOWN]` | | |
| Speaker + small amp | interaction | 1 | `[UNKNOWN]` | | |
| PSU | power | 1 | `[UNKNOWN]` | | |
| Enclosure (printed) | mech | 1 | `[UNKNOWN]` | injection moulded | |
| microSD / NVMe | storage | 1 | `[UNKNOWN]` | | |
| **Total** | | | `[UNKNOWN]` | `[UNKNOWN]` | |

**Benchmark prices to gather for the comparison** (categories, for the internal argument only): a consumer 1080p cloud home camera; a mid-range robot vacuum; a personal emergency response pendant with its annual subscription. All `[UNKNOWN — must price]`.

### 10.1 Wiring and mains safety — non-negotiable

- Mains switching **only** through an opto-isolated relay module rated ≥2× the lamp load.
- Relay board in its own compartment, physically separated from the logic board, with a fixed barrier.
- No mains conductor inside the printed enclosure without strain relief and a proper gland.
- Earth the metal chassis if any.
- **Never** switch a heating element, a geyser, a latching load or a lock.
- All mains work verified by a second person before power-on. Log it.
- For the demo, prefer a mains-plug smart socket over in-wall wiring.

### 10.2 Placement

Head at 1.8–2.2 m, tilted ~25-30° down, hazard zone occupying the lower half of the frame. LiDAR needs an unobstructed 360° horizontal band — do not sink it into a recess. Keep the camera off a direct window sightline to avoid backlight and auto-exposure hunting. Mic ≥1 m from the speaker to reduce self-hearing.

### 10.3 Power and thermals

Mains-powered, no battery (D10 in the do-not-build list). Expect the board to need active or substantial passive cooling in an Indian summer room at 32-35 °C ambient — this is exactly what benchmark B4 tests. Vent the enclosure top and bottom.

---

## 11. Safety, privacy and regulatory

### 11.1 Hazard analysis (internal, fuller than the jury version)

| # | Hazard | Cause | Severity | Mitigation | Residual |
|---|---|---|---|---|---|
| H1 | Cleaner driven into liquid | T1 confirmed on a wet event with a dry-only appliance | Medium | Only dispatch a wet-rated unit; oily/large events are announce-only (`AREA_HUMAN_ONLY`) | Low |
| H2 | Cleaner drags a cable / trips resident | appliance behaviour, not ours | Medium | Announce dispatch before starting; resident can decline | Medium — **state this limit** |
| H3 | Mains relay fault / fire | mis-wiring, under-rated relay | **High** | 10.1 in full; second-person verification | Low |
| H4 | IR command hits wrong device | shared code space | Low | Small enumerated command set; never locks/heaters | Low |
| H5 | Missed hazard | detector FN | Low (status quo) | Threshold favours reporting; documented envelope | Medium |
| H6 | False alarm storm | detector FP | Medium (abandonment) | `PROMPT_CAP`, `T_SUPPRESS`, single re-prompt | Medium |
| H7 | Actuation without confirmation | state-machine bug | **High (trust)** | `TEST-T1-SAFETY-01` invariant test in CI; actuation requires a policy token | Low |
| H8 | Resident falls while cleaner active | coincidence | Medium | No claim of fall handling; override switch | Medium |
| H9 | Wrong intruder alert on domestic help | face FN | Medium (social harm) | Enrol helper; announce-only, never lock; easy re-enrol | Medium |
| H10 | Data exposure | misconfiguration | **High** | No recording; no cloud; embeddings not images; exclusion zones | Low |
| H11 | Power loss mid-action | mains cut | Low | Boot to SAFE-IDLE, never resume | Low |
| H12 | Resident cannot stop the system | UI failure | **High** | Physical override switch, F13 | Low |

### 11.2 Honest safety claim boundary

> SAHAY is an assistive-convenience system with a safety-adjacent alert layer. It reduces the effort required to notice and act on an everyday household hazard. It does **not** detect falls, does not monitor health, does not summon emergency services, and must not be represented as doing any of those.

Put this sentence in the deck, the video description and the Q&A prep. It is the sentence that keeps the project out of medical-device territory.

### 11.3 India DPDP Act 2023 posture

`[ASSUMPTION — not legal advice; confirm with a lawyer before any commercial sale]`

- **Personal data processed:** live video frames (transient, in-memory only), face embeddings (persisted), audio (transient), event log (persisted, no imagery).
- **Minimisation:** frames are never written to disk. Embeddings are non-reversible derivations, not images.
- **Consent:** face enrolment is explicit and per-person, recorded with a date in `enrolled.yaml`. This matters most for the domestic helper, who is a data principal too and is easy to forget.
- **Purpose limitation:** embeddings are used only for known/unknown classification, never for attendance, timing, or behaviour profiling.
- **Storage limitation:** audit log rotates; add a configurable retention (default 30 days).
- **Rights:** provide a documented way to delete an enrolled person and to export/erase the audit log.
- Because processing is local and nothing is transferred, cross-border transfer rules do not bite. Say this plainly — it is a genuine architectural advantage.

### 11.4 Medical-device boundary (CDSCO)

`[ASSUMPTION — confirm before commercialisation]` Avoiding any diagnostic, monitoring-of-physiological-parameter or emergency-response claim is what keeps SAHAY outside medical-device classification. The moment "fall detection" or "health monitoring" appears in marketing, that changes. This is the main reason D7 exists.

### 11.5 Consumer electrical safety

Mains-switching products for sale in India will need appropriate electrical safety compliance. For the competition prototype, prefer a certified off-the-shelf smart plug over custom mains switching wherever possible. `[ASSUMPTION — confirm applicable standard before any sale]`

---

## 12. Timeline and demo plan

### 12.1 Week-by-week

**Oct 2026 — to the Design Specification deck**

| Wk | Focus | Output |
|---|---|---|
| 1 | Run benchmarks B1/B2 on the board with placeholder models; licence-check the spill dataset | `bench/results`, licence note |
| 2 | Real spill capture (Chapter 9); start labelling | ≥600 labelled frames |
| 3 | Fine-tune hazard detector; zero-shot vs fine-tuned comparison; LiDAR scan + homography working | sim-to-real delta recorded |
| 4 | Policy engine + T1 state machine in code with the safety invariant test; assemble deck | **Design deck submitted** |

**Nov 2026 — to a working loop**

| Wk | Focus | Output |
|---|---|---|
| 5 | Voice keyword in fan noise; TTS latency; LED cue | F3/F4 measured |
| 6 | Integrate gesture (already working) into the confirm loop; race-condition tests | F5/F6 pass |
| 7 | IR learn/replay; relay lighting with mains safety review; appliance dispatch | F7/F8/F10 pass |
| 8 | Enclosure v1; thermal soak B4; 24 h stability B7 | hardware frozen |

**Dec 2026 — to the video and semi-final**

| Wk | Focus | Output |
|---|---|---|
| 9 | 50-trial reliability run; record per-condition numbers | reliability table |
| 10 | Fix the worst failure mode found; re-run affected trials | updated table |
| 11 | Shoot and cut the 3-minute video; update deck | **video + PPT submitted** |
| 12 | Semi-final rehearsal; Q&A drill (Chapter 13.7) | 5-min pitch ready |

**Jan-Feb 2027 — finals.** Harden the enclosure; make commissioning demonstrable by a stranger; rehearse the live demo with two independent failure recoveries.

### 12.2 Minimum live demo (must work, unassisted)

1. Pour water in the named zone.
2. System speaks the located prompt; LED turns amber.
3. Confirm **by gesture** (more visually legible on camera than voice).
4. Cleaner dispatched; LED green; audit line appears on a screen.
5. Walk out and back in → light rises silently, **no prompt** — this is the moment that proves tiering.
6. Pour again, say nothing → timeout → one re-prompt → silence, **no action**. This is the strongest single moment in the demo.

### 12.3 Mocked vs real vs roadmap (disclose in the video)

- **Real:** everything in 12.2.
- **Mocked (must be captioned as such):** the caregiver alert screen, if shown at all — preferably not shown.
- **Roadmap (spoken, never shown):** caregiver layer, routine baselines, floor projection, industrial variant.

### 12.4 Three-minute video storyboard

| Time | Shot | Audio |
|---|---|---|
| 0:00-0:15 | Kamala's living room, wide. Water spills, unnoticed. | "Every year, a wet floor in a home like this goes unseen." |
| 0:15-0:30 | Phone screen, small text, fumbling. | "Today the fix is an app she cannot read." |
| 0:30-0:45 | The unit on the shelf, close. | "SAHAY watches one room, and runs entirely on the device." |
| 0:45-1:15 | **Live loop:** detect → spoken prompt → thumbs-up → cleaner starts. On-screen caption of the actual prompt text. | prompt audio plays clean |
| 1:15-1:35 | She walks in, light rises. No prompt. | "Low-risk actions never ask. That is deliberate." |
| 1:35-2:00 | Spill again; she says nothing; re-prompt; silence; nothing happens. | "Silence means no action. Authority stays with her." |
| 2:00-2:25 | Screen recording of the tier table + audit log. | "Every action is graded by risk, and every decision is logged locally." |
| 2:25-2:45 | Architecture figure; "no cloud, no recording" overlay. | privacy architecture in one line |
| 2:45-3:00 | Measured reliability numbers on screen, including the worst condition. | "Here is where it works, and here is where it does not — yet." |

The last shot is unusual and deliberate: showing a failure condition on screen is the highest-trust move available and directly serves Clarity and Fact Check.

### 12.5 Semi-final and finals plan

Five minutes: 45 s problem with one statistic; 60 s live demo (12.2 steps 1-4); 45 s the tiering moment (steps 5-6); 60 s architecture + privacy; 45 s market and cost; 45 s roadmap and ask. Keep 2 minutes of Q&A ammunition in reserve (13.7).

---

## 13. Validation record

### 13.1 Claim audit (A1)

| Claim | Status |
|---|---|
| Elderly living alone in India ~14.3% | `[VERIFIED — Agewell 2024]` |
| 138 M adults 60+; doubling by 2050 | `[VERIFIED — UNFPA]` |
| Fall prevalence 12.5% | `[VERIFIED — LASI/BMC Geriatrics 2022]` |
| Low vision ~34% among older adults | `[VERIFIED — LASI/BMC Public Health 2022]` |
| Mobile home robot category shelved | `[VERIFIED — Bloomberg via multiple outlets, Jan-Feb 2026]` |
| Public liquid-spill dataset exists | `[VERIFIED]` |
| Face recognition runs on this hardware class | `[VERIFIED — public projects, older generation, ~5 FPS]` |
| IR blaster via GPIO + LIRC is established | `[VERIFIED]` |
| 2D LiDAR static mapping is well supported | `[VERIFIED]`; dynamic SLAM on A1-class units is flaky `[VERIFIED]` |
| Consumer cloud camera local integration is unreliable | `[VERIFIED — community reports]` |
| Combined pipeline FPS on our board | `[UNKNOWN — must test]` |
| Spill detection real-world accuracy | `[UNKNOWN — must test]` |
| BOM cost | `[UNKNOWN — must price]` |
| "~90% of events are Tier 2" | **REMOVED — was unsourced** |

### 13.2 Harsh judge critique, scored today

| Criterion | Score | The question you must be able to answer in the room |
|---|---|---|
| Relevance | 7/10 | "Is a spill really the priority for a 74-year-old, or are you inflating a minor inconvenience?" → Answer: the spill is the *demonstrable instance* of a general class (unnoticed floor hazards); the framing is interface exclusion, backed by the low-vision statistic. |
| Effectiveness | 5/10 | "Show me it working with four models at once." → Currently unprofiled. This is the weakest score and B2/B3 fix it. |
| Clarity | 8/10 | "What is the weakest link between 'sensor sees X' and 'life is better'?" → Honest answer: that the resident trusts it enough to keep it switched on after a month of false positives. |
| Uniqueness | 6/10 | "What stops a large company copying this in one firmware update?" → Nothing technically; the defensibility is the local-only architecture, which is against their business interest, plus execution. |
| Patentability | 4/10 | "What is actually novel?" → The combination and method, not the components. Do not overclaim. |
| Commercial viability | 5/10 | "What does it cost?" → Unanswerable today. Price the BOM before October. |
| Fact check | 8/10 | "Who tried this and failed?" → The mobile-home-robot category; cite the shelving and explain why fixed+retrofit avoids its cost trap. |
| Ease of use | 7/10 | "What does a 75-year-old do when it false-alarms at 3 a.m.?" → Quiet hours, prompt cap, and a physical override. |

**Projected after the recommended changes (Chapter 13.6):** Relevance 8, Effectiveness 7, Clarity 9, Uniqueness 7, Patentability 4, Commercial 7, Fact check 9, Ease of use 8.

### 13.3 Panel disagreements (A3) — where the experts genuinely conflict

- **CV researcher vs embedded engineer.** The CV researcher wants higher resolution and a bigger backbone for thin-film water. The embedded engineer says that breaks the thermal and latency budget. *Resolution:* fix latency first, then buy accuracy with the schedule (duty-cycling), not with resolution.
- **HCI academic vs product manager.** The academic argues the tiering should be *learned* per household to be intellectually interesting. The PM argues a learned policy is unauditable and unexplainable to a jury and a family. *Resolution:* keep the rule table for the prototype; learned baselines are roadmap (F15). An auditable policy is the stronger claim for this theme anyway.
- **Accessibility expert vs privacy lawyer.** The accessibility expert wants the caregiver to see more, to make the product sellable to the payer. The lawyer wants the minimum data footprint. *Resolution:* audit view, never video. This is the compromise, and it happens to be the differentiator.
- **Elderly user vs adult-child buyer.** Kamala does not want to be watched. Ravi wants reassurance. These are genuinely opposed. *Resolution:* the product deliberately sides with Kamala, and sells Ravi "it was handled" instead of "here is a video". Be able to say this out loud — it is a values position, not a feature.
- **Investor vs ethicist.** The investor wants a subscription for recurring revenue. The ethicist says a safety-adjacent device that stops working on payment failure is indefensible. *Resolution:* one-time hardware + paid commissioning; optional caregiver service can be subscription *without* degrading local function.
- **Skeptical judge.** "I have seen fifty smart-home-for-elders pitches." The only answer that lands is the tiering demo moment (12.2 step 6) — the system doing *nothing*, on purpose, visibly.

### 13.4 Pre-mortem — it is February 2027 and we lost

| Rank | Cause | Early warning | Prevent now |
|---|---|---|---|
| 1 | Spill detection never worked reliably on real floors | Zero-shot eval is poor and fine-tuning gains little by end of Oct wk3 | Start data capture in week 2, not week 6; have the fallback ladder ready (Ch. 7) |
| 2 | Combined pipeline too slow; demo laggy | B2/B3 fail in October | Benchmark in week 1 with placeholder models |
| 3 | Live demo failed on stage | Any unrecovered failure in rehearsal | Two independent recovery paths; gesture confirm as primary; rehearse with the fan on |
| 4 | Judges saw it as "another smart home camera" | Feedback mentions Alexa/cameras | Lead with the *no-action* moment, not the detection |
| 5 | Could not answer "what does it cost" | BOM table still `[UNKNOWN]` in November | Price it before the October deck |
| 6 | False-alarm rate made it unusable in testing | >2 FP per day in the soak | Tune `PROMPT_CAP`/`T_SUPPRESS` early; collect the confounder set deliberately |
| 7 | Patentability challenged and we overclaimed | Any deck slide says "novel detection" | Keep the system-and-method framing everywhere |
| 8 | Mains/relay incident during build | Any improvised wiring | Enforce 10.1; use a certified smart plug for the demo |
| 9 | Team bandwidth collapsed at exam time | Milestones slipping two weeks running | Front-load Oct-Nov; December is integration only |
| 10 | Privacy objection from a judge or mentor | Questions about the camera in a bedroom | Exclusion zones demonstrated live in the commissioning flow |

### 13.5 Track fit (A5)

| Track | Fit | Note |
|---|---|---|
| **HCI 2.0 (Theme 9)** | **9/10** | The tiering *is* an answer to two of the theme's five questions. Spatial grounding hits focus area 1; multimodal in/out hits focus area 2; the fixed agentic head hits focus area 3. **Submit here.** |
| Assistive Solutions (EnAble India) | 8/10 | Strong fit on beneficiary, weaker on the "interaction beyond chat" novelty that makes the idea distinctive. A legitimate second submission with the framing rotated toward accessibility outcomes. |
| AI in Hardware & Manufacturing | 5/10 | Only via the factory-floor extension, which is not being built. Do not submit. |

Rules permit multiple submissions. If bandwidth allows, a second entry under Assistive Solutions re-framed around independence outcomes is low marginal cost. `[ASSUMPTION — confirm the rules permit the same project across two themes, not just the same team]`

### 13.6 Feature evaluation (B6)

**Kept:** LED/light cue as a second output channel (high value for hearing loss, ~2 p-d, low risk, no privacy cost); physical override switch (high value, trivial, strong safety story); local audit log (high value for the caregiver argument, low cost, *improves* the privacy story).

**Deferred:** floor-projected hazard pointer (high demo impact but new optics and a new failure mode); learned routine baselines (high value, needs longitudinal data we will not have); caregiver alert (needs backend).

**Rejected:** haptic wristband as a third confirmation channel — adds a charged wearable to a product whose entire premise is "nothing to wear or charge". Rejecting it is itself a good answer to a judge's question about modality choice.

### 13.7 Win strategy (C1-C3)

**Five highest-leverage changes, ranked.**

1. **Benchmark the combined pipeline in week 1.** Converts the weakest score (Effectiveness 5) into a defensible one. Cost: a week that feels like it is not building features.
2. **Price the BOM against category alternatives.** Converts Commercial Viability 5 → 7. Cost: a day of tedious listing work.
3. **Make the "no action" moment the centrepiece of the demo and the video.** Converts Uniqueness 6 → 7 and Clarity 8 → 9. Cost: gives up the instinct to show the most impressive-looking capability.
4. **Report the failure envelope on screen.** Converts Fact Check 8 → 9 and disarms the hardest question. Cost: nerve.
5. **Drop every brand name from jury-facing material.** Stops the comparison being fought on a competitor's terms. Cost: some concreteness.

**One-sentence pitch.** See Chapter 1.

**The wow moment.** Not the detection. It is the moment the resident says nothing, the system re-prompts once, and then *deliberately does nothing* — and the judges realise the restraint is the product.

**Three most likely judge questions.**

1. *"How is this different from a camera plus a robot vacuum?"* — A camera moves the problem to a relative's phone and a vacuum cleans on a timer. Neither knows a hazard occurred, where it is, or whether the resident agreed. SAHAY is the perception and consent layer between them, and it never sends video anywhere.
2. *"What is actually patentable here?"* — The system and method: grading actions by reversibility and risk, coupling that grade to a spatially grounded prompt, and accepting confirmation on either of two channels, entirely on-device. Not the detectors — those are public work and we build on them openly.
3. *"What happens when it is wrong?"* — Asymmetric by design. A false positive costs one dismissible sentence. A false negative leaves the resident exactly where they were without the system. And no un-confirmed Tier 1 event ever actuates anything — that invariant is a unit test, not a promise.

---

## 14. Open questions, tests and decisions

### 14.1 Things only you can decide

1. Team size, names and skills — Chapter 7 assumes 3 people at 12 h/week.
2. Budget ceiling in ₹.
3. Whether to also submit under Assistive Solutions (13.5).
4. Whether to name the compute board in jury-facing material (currently generic).
5. Which floor-cleaning appliance you will actually dispatch, and whether it is wet-rated (drives H1).
6. Whether the demo room is a lab or a real home.
7. Retention default for the audit log (30 days proposed).
8. Whether to keep the Stage 1 submission at 6 pages or cut a table to reach 5.

### 14.2 Things you must test

| Test | Owner | By |
|---|---|---|
| B1-B7 benchmark suite | embedded | Oct wk 1-4 |
| Zero-shot vs fine-tuned spill accuracy | CV | Oct wk 3 |
| Keyword recall with a ceiling fan at 3 m | embedded | Nov wk 5 |
| Gesture recognition at 2-4 m in evening light | CV | Nov wk 6 |
| IR learn/replay on the actual appliance | embedded | Nov wk 7 |
| Relay load test + second-person mains review | mech | Nov wk 7 |
| 24 h stability ×2 | all | Nov wk 8 |
| 50-trial reliability run | all | Dec wk 9 |

### 14.3 Ten actions for the next seven days

1. Submit the Stage 1 application (deadline 20 Sep 2026) — **today**.
2. Confirm team roster and weekly hours; correct Chapter 7 effort estimates.
3. Licence-check the public spill dataset before any training use.
4. Flash the board, install the inference runtime, run B1 with a stock detector.
5. Price the full BOM from live Indian listings; fill Chapter 10 and remove the `[UNKNOWN]` tags.
6. Buy or confirm access to a wet-rated floor-cleaning appliance.
7. Book/confirm the demo room and check its floor surfaces against the Chapter 9 grid.
8. Capture a first 100 real spill frames as a pilot; sanity-check labelling effort.
9. Stand up the repo with the module skeleton from 6.2 and write `TEST-T1-SAFETY-01` first.
10. Draft the October deck outline against the milestone table.

---

## 15. Prompt library

Each prompt is self-contained. Paste the Chapter 0.1 preamble first, then the prompt. Cited chapters must be included in what you paste.

**P1 — Perception pipeline.** "Using Chapters 5, 6.2, 6.3 and 8 of the brief, write the `perception` module in Python for an edge AI module with GPU acceleration. It must expose `detect(frame) -> Detection[]`, host a hazard detector, a person detector, a face-embedding matcher and a gesture recogniser, and obey enable/disable from a scheduler as described in 8.1. Use the FP16 inference runtime. Do not call actuation. Include the duty-cycling logic and a latency instrumentation hook writing to the format in 8.3."

**P2 — Policy engine and state machine.** "Using Chapters 6.4 and 6.5, implement `policy` as a pure function `(LocatedEvent, ContextState, PolicyConfig) -> ActionPlan | None`, plus the Tier 1 confirm state machine exactly as specified. Load all thresholds from `policy.yaml` (6.6) — no hard-coded numbers. Write pytest tests including `TEST-T1-SAFETY-01`: prove no path reaches ACTUATING without passing CONFIRMED."

**P3 — LiDAR zone-mapping script.** "Using Chapters 6.6 and 6.11, write `sahay commission --scan`: take one static 360° 2D LiDAR sweep, build an occupancy grid, let an installer name zones interactively, compute the camera→floor homography from four marked points, and emit `zones.yaml` in the exact schema given. No SLAM. Handle the LiDAR driver dropping out mid-scan."

**P4 — Voice keyword spotting and TTS.** "Using Chapters 5 (F3, F4) and 6.7, implement offline keyword spotting for yes/no plus offline TTS, running on CPU in process `p_brain`. Target: ≥90% recall at 3 m with broadband fan noise. Include a noise-robustness test harness and report p50/p95 latency from policy decision to speech start."

**P5 — IR and relay actuation.** "Using Chapters 6.2, 6.9, 7 and 10.1, write the `actuation` module: GPIO IR learn/replay, opto-isolated relay control, and appliance dispatch. It must refuse any command lacking a valid policy authorisation token. Implement the SAFE-IDLE behaviour and the watchdog interaction from 6.7/6.9. Add explicit comments where mains safety rules apply."

**P6 — Benchmark harness.** "Using Chapter 8.3, write a benchmark harness that runs B1-B7, writes `bench/results_YYYYMMDD.json`, and prints a PASS/FAIL table against the stated gates. Include the 30-minute concurrent soak and thermal logging. Do not fabricate numbers."

**P7 — October Design Specification deck.** "Using Chapters 1-12 and 16, draft a 12-15 slide design specification deck. Include: problem with the four verified statistics, the tier table, the architecture figure, the benchmark results (leave placeholders I will fill from real runs), the BOM, the hazard table, and the milestone plan. Jury-facing voice per Chapter 0.2 rule 5 — no brand names, no status tags."

**P8 — Three-minute video script.** "Using Chapter 12.4, write a shot-by-shot script with exact voiceover, on-screen captions and timings totalling 3:00. Mark clearly which shots are live-captured and which are screen recordings. Keep the final shot showing measured failure conditions."

**P9 — Semi-final pitch and Q&A drill.** "Using Chapters 12.5 and 13.2/13.7, write a 5-minute pitch script with timings, then 15 hostile judge questions with honest answers grounded in the brief. Flag any question I currently cannot answer."

**P10 — Repository scaffold and README.** "Using Chapters 6.2, 6.6 and 6.7, generate a repo scaffold: four process entry points, message schemas as dataclasses, config loaders with validation, a ZeroMQ broker wrapper, the watchdog, pytest layout, and a README explaining the `perception → policy → actuation` rule and why nothing may bypass it."

---

## 16. Appendix: final text of the Stage 1 submission

This is the text of `SAHAY_Stage1_Submission.docx` as delivered. If Document 1 changes, update this chapter in the same commit so the two never drift.

**Title.** SAHAY — a confirm-before-act spatial assistant for independent living.

**Problem Statement.** Older and low-vision adults living alone cannot reliably use screen-and-app home technology, while fully autonomous alternatives act without their consent, leaving no interface that lets them manage everyday household hazards safely and on their own terms.

Supported by the four verified statistics in Chapter 4.2 (references 1-4 in the submission).

**Solution Proposed.** Fixed, retrofit sensing head; runs entirely on the device in the room; detects a household hazard, locates it in the resident's own vocabulary, and decides how to involve the person by risk and reversibility. No app, no screen, no account. Severity-tiered autonomy table (Tier 1 routine / Tier 2 ambient / Tier 3 safety-adjacent). Multimodal interaction: speech + light out, voice OR gesture in. Spatial grounding via a one-time static LiDAR scan with installer-named zones. Prototype feature list and roadmap list. Technology table by component class (sensing, perception incl. spatial mapping, policy engine, interaction, actuation). Figure 1 system pipeline.

**Implementation Plan.** Beneficiaries (resident) and payer (adult child/caregiver), plus the facility channel. Five numbered commissioning steps, ~30 minutes, no account, no cloud sign-in. Milestone table: Oct 2026 design specification; Dec 2026 prototype; Dec-Jan semi-final; Jan-Feb finals — each with a deliverable and an acceptance criterion. Deliverables paragraph. Prototype-scope paragraph stating what is demonstrated versus roadmap, and the explicit non-medical-device boundary.

**Safety and Efficiency Analysis.** Fail-safe principles: silence means no action; local-only operation through an outage; physical override; reset to idle after power loss. Six-row hazard and mitigation table. Privacy architecture paragraph: exclusion zones, no recording, on-device, consented enrolment, local audit log. Efficiency: five steps before versus two after; prompt-rate capping; compute duty-cycling; one sentence on the same logic on a factory floor.

**Scalability and Future Development.** More rooms via configuration; caregiver alert layer with audit view and no live video; industrial extension as architecture; appliance connectivity path; interaction enhancements ranked; commercial path — one-time purchase, installer and eldercare-provider channel, no mandatory subscription.

**Innovation Advantage.** Novelty stated as graded supervision policy + spatially grounded prompts + dual-channel confirmation, on-device and retrofit. Four-row comparison table by category (voice-assistant routines, cloud security cameras, scheduled robot vacuums, emergency pendants). Cost-position paragraph describing the cost structure qualitatively. Prior-work paragraph by category including ambient assisted living. IP statement: novelty in system and method; IP rests with team members.

**Visual Impact & User Journey.** Figure 2, labelled an illustrative scenario: four before panels (unnoticed, risk, friction, outcome) and four after panels (detect, ask, confirm, outcome). Two paragraphs on the measurable change in steps, time and control.

**References.** Four numbered sources, compact block at 9 pt.

**Gate results as delivered:** 6 pages (target was 4-5 — see 14.1 item 8); smallest font 9.0 pt; single font family (Calibri); no forbidden terms, status tags, brackets or brand names; both figures uncropped and legible; no split table rows.
