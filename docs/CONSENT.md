# SAHAY — Participant Informed Consent Form (Printable Template)

**Project:** SAHAY (`VK26-AU-HCI-0095`) — Vishwakarma Awards 2026-27, Theme 9: HCI 2.0  
**Handling Rule (§22.3 / §16.3):** Print, sign physically, and store signed copies privately offline. **Never** commit signed forms to git, upload them publicly, or include photographs of signed forms in the submission deck.

---

## 1. Plain-Word Description of SAHAY
SAHAY is an assistive room device mounted on a wall and low shelf in a living space. It uses a camera, microphone, temperature sensor, and light/speaker feedback to notice everyday household situations—such as water on the floor, a warm room, or someone entering—and speaks clearly to ask before turning on a light or adjusting the air conditioner.

- **Runs only in the room:** Everything runs locally on the device. No video or audio is sent to the internet or saved to disk during operation.
- **What SAHAY does NOT do:** SAHAY is an assistive-convenience system. It does **not** detect falls, monitor health or vital signs, or call emergency services.

---

## 2. What Information Is Stored (Face Enrolment Only)
If you agree to be recognised by SAHAY (for example, so it can greet the resident or avoid announcing a regular domestic helper as an unknown visitor):

- **Stored:** Only a list of **128 numbers** (a mathematical face code / `.npy` embedding vector derived from the camera view), your **first name / label**, your **role** (`resident` or `helper`), the **date**, and your **consent reference ID** (for example `C-001`, recorded in `config/enrolled.yaml`).
- **Not stored:** **No photograph**, **no video recording**, and **no voice recording** of you is kept by SAHAY. Temporary calibration captures (if any) are deleted immediately upon generating the 128-number code.
- **Exclusion zones:** Private areas marked as exclusion zones are masked before any vision detector runs.

---

## 3. Right to Erasure (Same-Day Removal)
You may ask for your face code to be deleted at any time—no reason needed.
- Simply tell any SAHAY team member (in person or by phone/message).
- The team member will run **`python3 tools/delete_person.py`** on the **same day**, permanently deleting your 128-number `.npy` file and removing your entry from `config/enrolled.yaml`.

---

## 4. Competition Video & Presentation Agreement
Please tick the sections you agree to (you may agree to enrolment without filming, or filming without enrolment):

- [ ] **Face Enrolment:** I agree to let SAHAY compute and store a 128-number face code with my name and role so it can recognise me during trials and demonstration.
- [ ] **Competition Video & Deck:** I agree to appear in the SAHAY Stage 3 competition demonstration video (≤ 2 min 30 s) and presentation screenshots/photos submitted for Vishwakarma Awards 2026-27 (and Stage 4 if shortlisted).
- [ ] **Withdrawal Before Submission:** I understand I can ask for any clip or photo showing me to be removed before the competition submission deadline (Sun 6 Dec 2026).

---

## 5. Additional Safeguards for an Older Resident
Before signing, a team member MUST complete all three steps:
- [ ] **Verbal Explanation:** Every point above (what SAHAY does, 128-number code without photos, same-day erasure, filming scope) was read aloud and explained in plain language preferred by the resident.
- [ ] **Family Member / Witness Option:** The resident was offered the choice to have a family member or trusted person present during explanation and filming.
- [ ] **Stop at Any Time:** The resident was shown the physical red **STOP** button and told they can pause, stop, or withdraw from the session at any moment without any obligation.

---

## 6. Signatures & Consent Reference

| Field | Entry |
|---|---|
| **Consent Reference ID** | `C-001` *(or next sequential ID: `C-002`, `C-003`, ...)* |
| **Participant Full Name** | |
| **Role in Trials / Video** | `[ ] Resident`   `[ ] Domestic Helper`   `[ ] Family / Visitor`   `[ ] Team Stand-in` |
| **Participant Signature / Thumbprint** | |
| **Date & Time** | |
| **Family Member / Witness Name** *(optional / recommended for elderly resident)* | |
| **Family Member / Witness Signature** | |
| **Team Member Explaining Form (Name & Signature)** | |

*Cross-reference note: Record only the `Consent Reference ID` (e.g. `C-001`), `name`, `role`, and `date` in `config/enrolled.yaml`.*
