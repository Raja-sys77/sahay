# SAHAY — Small-Form-Factor Enclosure & Industrial Design Questionnaire

**Target File:** `cad/CAD_QUESTIONNAIRE.md`  
**Purpose:** Collect exact physical constraints, component specifications, and aesthetic requirements to redesign the SAHAY Sensor Head into an ultra-compact, sleek, non-intrusive ambient device (moving away from a bulky "PC box" form factor).

---

## 1. Electronics Layout & Split Architecture
1. **Compute Core Location:**
   - **Option A (All-in-One Compact Head):** The Jetson Orin Nano carrier board (~100 mm × 79 mm × 29 mm with heatsink/fan) remains inside the sensor head enclosure, but tightly packaged with streamlined curvature (like a modern smart home security cam / Nest Hub head).
   - **Option B (Split Architecture - Recommended for Ultra-Small Head):** The Jetson board sits in a discrete base unit / wall adapter box at floor or baseboard level (near power outlet), and the sensor head mounted high on the wall contains **only** the camera sensor, mic array, status LEDs, and IR diode (connecting via a single thin USB/CSI cable). This allows the sensor head to be roughly the size of a webcam or smart bulb ($\approx 45 \times 45 \times 35\text{ mm}$).
   - *Which architecture do you prefer: All-in-One or Split Unit?*

---

## 2. Mounting Style & Room Presence
2. **Mounting Method:**
   - Wall bracket with ball joint (CCTV articulated mount)?
   - Magnetic wall plate / snap-on mount?
   - High corner shelf stand / flat tabletop resting base?
   - Ceiling or drop-mount?

3. **Industrial Design Aesthetic:**
   - Cylindrical / puck / pod style (e.g. Amazon Echo Dot / Nest Cam)?
   - Rounded pill / wedge shape?
   - Modern architectural minimalist (matte white / soft gray, no visible external screw heads)?

---

## 3. Peripheral Dimensions & Exact Part References
4. **Camera Sensor Module:**
   - What is the exact camera board being used? (e.g., bare PCB module like Raspberry Pi Camera / IMX219 / Arducam USB module ~38×38 mm, or an enclosed off-the-shelf webcam like Logitech C920)?
   - Does it need an adjustable tilt angle mechanism inside the enclosure?

5. **Microphone & Speaker:**
   - Is the microphone a bare circular/linear MEMS USB array (e.g., ReSpeaker ~65 mm diameter) or two discrete electret/MEMS mics soldered to a carrier?
   - Is the speaker integrated into this head, or is audio playback handled separately (or through a base unit)?

6. **Status LED & Indicator Light Guide:**
   - Do you prefer a subtle diffused ring light / halo at the base, or front-facing discrete dual pinhole LEDs (Amber for prompting, Green for confirmed)?

---

## 4. Thermal Strategy & Material
7. **Cooling Clearance:**
   - If the Orin Nano is inside the head, do you prefer a bottom-intake / rear-exhaust convective cowl (hiding the fan completely from the front view)?
   - Manufacturing process: FDM 3D printing (PETG/PLA) or Resin/SLA for fine surface finish?

---

## Instructions
Please answer these points (or paste answers from your discussion), and we will immediately generate the redesigned compact 3D CAD model and exact STEP specifications.
