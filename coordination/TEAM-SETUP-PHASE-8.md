# Team Setup Report — Phase 8 (Stage 2 Evidence Pack) [UPDATED]

**Date/time (real, from `date -u`):** Tue Oct 13 03:39:55 UTC 2026
**Phase:** Phase 8 — Stage 2 evidence pack (Host-side only; board currently unpowered)

## 1. Team Composition & Role Justification
We spawn **5 agents** (exactly at the 5-spawned-agent cap, excluding Orchestrator):

1. **Worker A (`worker_a_system_architecture`):**
   - *Role:* System architecture, block diagram, target specification table, and deck data mapping.
   - *Ownership:* System block diagram (`evidence/system_block_diagram.mmd`), Target Specifications table (`evidence/target_specifications.md`), Deck data JSON (`evidence/deck_data.json`).
   - *Rule:* Every hardware fact not yet measured in Phase 0 must be written `TBC`, never assumed.
2. **Worker B (`worker_b_hardware_eda`):**
   - *Role:* Electrical and enclosure design documentation.
   - *Ownership:* KiCad schematic (`hardware/sahay.kicad_sch`), ERC status report (`hardware/erc_report.rpt`), low-voltage wiring notes (`hardware/wiring_notes.md`), and Enclosure design brief (`cad/ENCLOSURE_BRIEF.md`).
   - *Rule:* Low-voltage only. Mains section explicitly labelled "installer-wired, not part of this schematic". `kicad-cli` not found on host; ERC marked "ERC not run (kicad-cli not installed)".
3. **Worker C (`worker_c_compliance_risk_bom`):**
   - *Role:* Bill of Materials, safety FMEA, standards analysis, references, and human deliverables.
   - *Ownership:* BOM (`hardware/BOM.csv`), FMEA table (`docs/FMEA.md`), Standards List (`docs/STANDARDS.md`), References List (`docs/REFERENCES.md`), and Human To-Do Checklist (`evidence/HUMAN-TODO.md`).
   - *Rule:* Any component price not read from a real listing in this session is marked `UNPRICED` with the cell left blank. Every FMEA fail-safe must link directly to an existing codebase file and passing test. Application ID `VK26-AU-HCI-0095` included on human to-do.
4. **Reviewer (`reviewer`):**
   - *Role:* Completeness and consistency auditor across all Phase 8 deliverables.
   - *Checks:* Ensures every required artifact exists, adheres to schemas/templates, links are valid, and formatting conforms to Stage 2 requirements.
5. **Critic (`critic`):**
   - *Role:* Adversarial verification and factual claim auditor.
   - *Checks:* Strictly fails any claim in any deliverable that lacks an empirical or verified source: prices, part numbers, standards, compliance statements, or unmeasured hardware facts (which must read `TBC`).

## 2. Filesystem & Merge Mechanism
- All agents operate strictly on the host PC in the `/home/magiclab/raja/Raja/vishy/sahay/` repository.
- Each worker owns non-overlapping files.
- The Orchestrator manages Git staging, commits, and report integration.

## 3. Board Access & Operator
- **No Board Operator.** The board is unpowered.
- Phase 8 is 100% host-side design documentation. No agent will attempt SSH or board commands.

## 4. Ownership Map
| Agent | Owned Files |
|---|---|
| Worker A | `evidence/system_block_diagram.mmd`, `evidence/target_specifications.md`, `evidence/deck_data.json` |
| Worker B | `hardware/sahay.kicad_sch`, `hardware/erc_report.rpt`, `hardware/wiring_notes.md`, `cad/ENCLOSURE_BRIEF.md` |
| Worker C | `hardware/BOM.csv`, `docs/FMEA.md`, `docs/STANDARDS.md`, `docs/REFERENCES.md`, `evidence/HUMAN-TODO.md` |
| Reviewer | Read-only audit across all Phase 8 artifacts for completeness |
| Critic | Adversarial fact-check; fails any unverified claim, price, or missing `TBC` tag |
| Orchestrator | `reports/PHASE-8-REPORT.md`, `coordination/*`, overall integration |

## 5. Conflict Resolution Protocol
- Each file has a single owner.
- Any shared design parameters (e.g., pinouts, dimensions, target gates) must be referenced from Master Brief Chapters 6, 8, 10, and 11.
- If a dependency exists between artifacts, the requesting agent documents the request in `coordination/REQUESTS.md`.

---
**Status:** Approved by human. Executing.
