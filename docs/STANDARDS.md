# SAHAY — Applicable Standards and Regulatory Reference List

**Document:** `docs/STANDARDS.md`  
**Phase:** Phase 8 Deliverable (Worker C)  
**Status:** Considered Design Frameworks (Compliance is NOT claimed or certified).

In accordance with competition rules and STANDING-RULES.md, SAHAY is an academic research prototype. The following industry standards were evaluated during the architecture and safety design phases:

| Standard ID | Title / Domain | Scope Description | Project Applicability & Claim Level |
|---|---|---|---|
| **IEC 62368-1:2018** | Audio/video, information and communication technology equipment - Part 1: Safety requirements | Safety of electronic equipment, energy source classification (ES1/ES2/ES3), and electrical shock prevention. | **Considered.** The internal system design restricts all exposed circuitry to Energy Source Class 1 (ES1: < 12V DC, low energy). Certified external power adapter used. *No formal compliance certification claimed.* |
| **ISO 13849-1:2023** | Safety of machinery — Safety-related parts of control systems — Part 1: General principles for design | Principles for designing safety-related control architectures, fault exclusion, and deterministic state transitions. | **Considered.** Informs the confirm-before-act FSM architecture (`confirm_fsm.py`) where safety-critical actuation cannot be triggered by perception directly. *No Performance Level (PL) certification claimed.* |
| **ISO 9241-210:2019** | Ergonomics of human-system interaction — Part 210: Human-centred design for interactive systems | Guidance on user-centered design principles for accessible interactive systems. | **Considered.** Informs the multi-modal interaction model (spoken located prompts, dual-modality voice OR gesture confirmation for low-vision older adults). |
| **IEC 60825-1:2014** | Safety of laser products — Part 1: Equipment classification and requirements | Radiation safety and optical exposure limits for laser-emitting devices including LiDAR sensors. | **Considered.** Informs selection of Class 1 eye-safe infrared LiDAR and IR LED emitters. *Component-level manufacturer rating relied upon; no independent system certification claimed.* |
| **IEEE 2089-2021** | Standard for an Age-Appropriate Digital Services Framework | Guidelines for privacy, autonomy, and accessible digital experiences for vulnerable age demographics. | **Considered.** Informs on-device processing architecture, exclusion zones, lack of persistent cloud video streaming, and local JSONL audit logging. |
