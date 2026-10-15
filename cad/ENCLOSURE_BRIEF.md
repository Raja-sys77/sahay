# SAHAY — Mechanical Enclosure Design Brief

**Document:** `cad/ENCLOSURE_BRIEF.md`  
**Phase:** Phase 8 Deliverable (Worker B)  
**Status:** Design Brief & Parametric Specifications (Draft for Human CAD modelling)

---

## 1. Overall Physical Configuration

SAHAY employs a two-enclosure architecture per Master Brief Chapter 10 and Kickoff Brief §4 (Assumption A1):
1. **Sensor Head (Compute & Vision):** Wall or high shelf mount (elevation ~1.8 m to 2.2 m), overlooking the monitored zone with an unobstructed angle of incidence.
2. **LiDAR Base Stand:** Floor stand mount (elevation 30 cm to 50 cm), scanning the horizontal floor plane for static obstacle and zone polygon mapping.

---

## 2. Sensor Head Enclosure Dimensions & Form Factor

- **Target Internal Envelope:**
  - Accommodates Jetson carrier board footprint (~100 mm × 79 mm × 29 mm for Nano/Orin Nano carrier with heatsink).
  - Accommodates front-facing camera module (PCB size ~38 mm × 38 mm or standard USB webcam barrel).
  - Accommodates audio microphone array (stereo or 4-mic linear array ~80 mm × 20 mm).
  - Accommodates carrier daughterboard (relay, IR LED, status LEDs).
> [!WARNING]
> **PROVISIONAL ENCLOSURE SPECIFICATION:**
> The 125 × 110 × 75 mm envelope is a **provisional design target, not derived from measured hardware**. Physical board dimensions, camera mount screw pitch, and heatsink clearance must be verified against physical hardware in Phase 0 before final 3D printing.

- **External Envelope (Bounding Box):**
  - **Width:** 125 mm (provisional design target)
  - **Depth:** 110 mm (provisional design target)
  - **Height:** 75 mm (provisional design target)
  - **Wall Thickness:** 2.5 mm (recommended for FDM 3D printing in PETG or ABS).

---

## 3. Thermal Management & Ventilation Design

- **Thermal Strategy:** Active fan-assisted cooling with forced convective ducting.
  - Phase 2 hardware measurements confirmed that the Jetson Orin Nano developer kit features an active fan controlled by `nvfancontrol` (PWM duty cycle 66–70).
  - **Intake:** Unobstructed fresh air intake grill positioned directly opposite the fan hub.
  - **Exhaust:** Dedicated exhaust vents aligned with the heatsink fin discharge to prevent heated air recirculation inside the enclosure.
  - **Ventilation Note:** PROVISIONAL specification. The fan requires unobstructed intake and exhaust paths. Exact fan cowl clearance must be verified against physical board measurements before final 3D printing.

---

## 4. Optical and Acoustic Apertures

1. **Camera Window:** 28 mm circular aperture with an interior retaining bezel for 90° FOV lens clearance without edge vignetting.
2. **Infrared Emitter:** 5 mm front-facing domed port for 940 nm IR LED (TSAL6200, half-intensity angle $\phi = \pm 17^\circ$ per Vishay Document Number 81010).
3. **Microphone Ports:** Two 2.5 mm acoustic guide holes aligned with the electret/MEMS microphone capsules, backed by dust-protective acoustic mesh (Saati Acoustex or equivalent).
4. **Visual Indicator Port:** Front-facing dual 3 mm light pipe channel for status LED visibility across the room.

---

## 5. Mounting and Assembly Features

- **Wall / Base Bracket:** Standard 1/4"-20 UNC brass threaded insert at the enclosure base for compatibility with standard CCTV articulated pan-tilt ball mounts.
- **Fasteners:** Four M3 × 12 mm socket head cap screws engaging brass heat-set threaded inserts (M3 × 4 mm) pressed into the bottom enclosure shell bosses.

---

## 6. LiDAR Stand Enclosure Brief (Low Stand: 30–50 cm)

- **Base Footprint:** 140 mm diameter tripod or weighted circular base.
- **Top Mount:** Generic mounting flange with 360° optical beam clearance. (Specific screw pitch and PCD mounting pattern: PROVISIONAL / TBC until physical LiDAR hardware model is detected and verified against its manufacturer datasheet).
- **Cable Egress:** Internal central conduit channel (diameter 12 mm) routing USB/UART data and 5V power cables cleanly down to the base.

---

## 7. STEP Generation Note
- A parametric CAD model should be modeled in FreeCAD / Fusion 360 by the human using these exact dimensions, and exported as `cad/sahay_head.step`. Native CAD UI screenshots must be captured during that session for the Stage 2 presentation deck.
