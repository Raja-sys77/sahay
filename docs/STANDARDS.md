# SAHAY — Applicable Standards and Regulatory Reference List

**Document:** `docs/STANDARDS.md`  
**Phase:** Phase 8 Deliverable  
**Status:** Considered Design Frameworks (Compliance is NOT claimed or certified).

In accordance with competition rules and STANDING-RULES.md, SAHAY is an academic research prototype. IEEE 2089-2021 was removed as it specifically targets children (5Rights Principles for Children) and does not apply to an older-adult room assistant.

The following industry standards were evaluated during architecture and design:

| Standard ID | Exact Official Title | Relevance to SAHAY | Verified Source / URL | Project Claim Level |
|---|---|---|---|---|
| **IEC 62368-1:2018** | Audio/video, information and communication technology equipment - Part 1: Safety requirements | Governs electrical energy classification (ES1/ES2/ES3) and touch temperature limits for consumer information and communication electronics. All exposed and internal operational circuitry is kept below 12 V DC, well within Energy Source Class 1 (ES1 DC limit is 60 V DC). | `https://webstore.iec.ch/publication/27412`<br>*(Page title fetched: "IEC 62368-1:2018 \| IEC")* | **Considered.** Informs electrical safety design; certified external commercial power adapter used. No formal laboratory certification claimed. |
| **ISO 9241-210:2019** | Ergonomics of human-system interaction — Part 210: Human-centred design for interactive systems | Provides requirements and recommendations for human-centred design principles throughout the life cycle of interactive systems. Informs multi-modal interaction (located spoken audio prompts paired with visual status cues and dual-modality voice OR gesture confirmation for low-vision older adults). | `https://www.iso.org/standard/77520.html`<br>*(URL UNVERIFIED — automated HTTP request returned 403 Forbidden)* | **Considered.** Informs interaction design principles. No formal conformity assessment claimed. |
| **IEC 60825-1:2014** | Safety of laser products - Part 1: Equipment classification and requirements | Establishes optical safety exposure limits and classification for laser-emitting devices. Applies strictly to the scanning LiDAR laser subsystem (Class 1 eye-safe rating). LEDs have been outside the scope of IEC 60825-1 since the 2007 edition. | `https://webstore.iec.ch/publication/3587`<br>*(Page title fetched: "IEC 60825-1:2014 \| IEC")* | **Considered.** Component-level manufacturer Class 1 eye-safety rating relied upon. No independent whole-system certification claimed. |
| **IEC 62471:2006** | Photobiological safety of lamps and lamp systems | Governs optical radiation safety for lamps and lamp systems including LEDs across 200 nm to 3000 nm. Informs the optical emission safety of the 940 nm infrared LED emitter array (TSAL6200 falls under Exempt Group per manufacturer photobiological safety evaluations). | `https://webstore.iec.ch/publication/7066`<br>*(URL UNVERIFIED)* | **Considered.** Informs safe drive current and pulse duty-cycle for the 940 nm IR illumination LED. No lab certification claimed. |
