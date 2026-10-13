# SAHAY — Applicable Standards and Regulatory Reference List

**Document:** `docs/STANDARDS.md`  
**Phase:** Phase 8 Deliverable (Worker C)  
**Status:** Considered Design Frameworks (Compliance is NOT claimed or certified).

In accordance with competition rules and STANDING-RULES.md, SAHAY is an academic research prototype. IEEE 2089-2021 has been removed as it specifically targets children (5Rights Principles for Children) and does not apply to an older-adult room assistant.

The following industry standards were evaluated during architecture and design:

| Standard ID | Exact Official Title | Relevance to SAHAY | Verified Source / URL | Project Claim Level |
|---|---|---|---|---|
| **IEC 62368-1:2018** | Audio/video, information and communication technology equipment - Part 1: Safety requirements | Governs electrical energy classification (ES1/ES2/ES3) and touch temperature limits for consumer information and communication electronics. Informs restriction of all exposed circuitry to Energy Source Class 1 (< 12V DC, low energy). | `https://webstore.iec.ch/publication/27412` | **Considered.** Informs electrical safety design; certified external commercial power adapter used. No formal laboratory certification claimed. |
| **ISO 9241-210:2019** | Ergonomics of human-system interaction — Part 210: Human-centred design for interactive systems | Provides requirements and recommendations for human-centred design principles throughout the life cycle of interactive systems. Informs multi-modal interaction (located spoken audio prompts paired with visual status cues and dual-modality voice OR gesture confirmation for low-vision older adults). | `https://www.iso.org/standard/77520.html` | **Considered.** Informs interaction design principles. No formal conformity assessment claimed. |
| **IEC 60825-1:2014** | Safety of laser products - Part 1: Equipment classification and requirements | Establishes optical safety exposure limits and classification for laser-emitting devices. Informs selection of Class 1 eye-safe infrared LiDAR scanners and 940 nm infrared emitters. | `https://webstore.iec.ch/publication/3587` | **Considered.** Component-level manufacturer Class 1 eye-safety rating relied upon. No independent whole-system certification claimed. |
