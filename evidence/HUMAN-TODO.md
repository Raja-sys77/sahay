# SAHAY — Human Deliverables Checklist (Stage 2 Deck Preparation)

**Document:** `evidence/HUMAN-TODO.md`  
**Application ID:** **VK26-AU-HCI-0095**  
**Submission Deadline:** 25 October 2026, 11:59 PM IST (Internal Target: 23 October)

The organizers' Stage 2 evaluation requires authentic human and laboratory evidence that cannot be synthesized by an AI assistant. The human team must complete and capture the following items:

---

## 1. Physical & Lab Evidence (Mandatory for Stage 2 Maker Journey)
- [ ] **Lab Photos with Institutional ID Badges:**
  - Photographs of team members working in the college/institutional lab with ID cards/badges clearly visible.
  - Photo of hardware setup (Jetson board, stand-in test load, sensors) on the workbench.
- [ ] **Mentor Review / Interaction:**
  - Photo or screenshot of review meeting with faculty advisor or mentor (Ashoka University track / institutional mentor).
- [ ] **Physical Hardware Demonstration Video / Staged Hazards:**
  - Stage real test spills (water on tile floor) with safety towels ready.
  - Video or photos of LiDAR scanning stand positioned at 30–50 cm height.

---

## 2. Engineering Tool Screenshots (Native UI Session Captures)
- [ ] **KiCad EDA Session Screenshot:**
  - Open `hardware/sahay.kicad_sch` inside the desktop KiCad Schematic Editor.
  - Run the graphical Electrical Rules Check (ERC).
  - Take a screenshot of the schematic canvas with the ERC dialog box showing real execution.
- [ ] **CAD Modeling Session Screenshot & STEP Export:**
  - AI parametric model draft provided in `cad/sahay_sensor_head.scad` (labeled AI-GENERATED DRAFT).
  - Open `cad/sahay_sensor_head.scad` or `cad/ENCLOSURE_BRIEF.md` dimensions in FreeCAD / Fusion 360 / SolidWorks / OpenSCAD.
  - Model the sensor head enclosure shell and LiDAR floor stand.
  - Take a screenshot of the parametric CAD tree and 3D viewport.
  - Export the verified native `.STEP` model as `cad/sahay_head.step` (Note: STEP file generation requires a CAD CAD kernel like FreeCAD/Fusion/SolidWorks on host).

---

## 3. Repository & Presentation Deck Integration
- [ ] **Application ID Placement:**
  - Verify Application ID **VK26-AU-HCI-0095** appears prominently on Slide 1 of the Stage 2 presentation deck.
- [ ] **Private GitHub Repository URL:**
  - Ensure the repository remote is connected and pushed:
    ```bash
    git remote add origin https://github.com/Raja-sys77/sahay.git
    git push -u origin master
    ```
  - Include the repository URL in the presentation deck appendix/links slide.
- [ ] **Team Profile / Changes:**
  - Confirm all team member names and details match the Stage 1 submission portal.

---

## 4. Hardware Power-Up & Board Audit
- [ ] Power on the NVIDIA Jetson board.
- [ ] Connect board to local network / Wi-Fi.
- [ ] Provide board IP address, username, and SSH login credentials to AGY to execute the Phase 0 board audit tasks and Phase 1 board verification (`make test` on aarch64).
