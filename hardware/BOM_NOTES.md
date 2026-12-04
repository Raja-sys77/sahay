# SAHAY Stage 3: BOM notes

Files: `hardware/BOM.csv` (the BOM), `hardware/BOM_kicad.csv` (export from `sahay.kicad_sch`), `tools/bom_totals.py` (rules, totals, reconciliation).
Prices opened **2026-12-04**. This replaces the 2026-12-03 BOM and all its totals (₹55,700, ₹88,381.06, ₹88,534.16): do not quote them.

## 0. For the user to confirm

1. **LiDAR model.** Not assumed. The line has no price and no URL. Read it from the label or the device (bring-up Step 8). `config/io.yaml` (`lidar.model`) and `hardware/WIRING.md` still name `RPLIDAR_A1M8`; neither is evidence of what is on the bench.
2. **Camera model.** Not read from the device (the live boot self-test did not detect a camera). The Arducam listing is only a candidate.
3. **Microphone and speaker.** Listed under OWNED as instructed, but the 2026-12-03 BOM had both as "to buy". Confirm they are in hand and give the models. Their prices are reference listings, not bills.
4. **Bills.** No bill was available for any owned item. A bill reference should replace the replacement-value listing where one exists.

## 1. Sections

| Section | Meaning |
|---|---|
| PROTOTYPE | Jetson-only build, still to buy: USB extensions, raceway, PETG, screws, inserts |
| OPTIONAL | Jetson GPIO add-ons (schematic block 4): lamp MOSFET and 12 V lamp, STOP button, BME280, wiring aids |
| PHASE 2 | ESP32 hub (schematic block 5). **Not built; the board is not owned** |
| OWNED | Jetson, camera, LiDAR, microphone, speaker. Replacement values, not money to spend |

O1 (OPTIONAL lamp driver) and the Phase 2 lamp driver are alternatives: build only one. PHASE 2 lines marked `reuses optional = yes` are the same part as an OPTIONAL line, so do not add the two section totals together. Where OPTIONAL was bought first, use the "only lines not already in OPTIONAL" row.

## 2. Totals and reference check (generated)

Totals cover VERIFIED lines only, so every section with an UNVERIFIED line is **incomplete**, and OWNED is not a full system value. Shipping and COD fees are not included. Regenerate with `python3 tools/bom_totals.py --write`.

<!-- totals:begin -->
| Section | Lines | Priced | UNVERIFIED | Priced total (₹) |
|---|---:|---:|---:|---:|
| PROTOTYPE | 7 | 6 | 1 | 2,150.16 |
| OPTIONAL | 10 | 9 | 1 | 1,576.24 |
| PHASE 2 | 19 | 15 | 4 | 4,256.02 |
| OWNED | 5 | 3 | 2 | 64,474.32 |
| PHASE 2, only lines not already in OPTIONAL | 11 | 8 | 3 | 2,817.84 |
| PROTOTYPE + OPTIONAL | 17 | 15 | 2 | 3,726.40 |

KiCad references: 38. References listed in BOM.csv: 38.
Reference match: every KiCad part is on exactly one BOM.csv line.

BOM.csv lines with no schematic symbol:
- PROTOTYPE: Wall raceway (PVC casing-capping) for 3 USB leads
- PROTOTYPE: PETG filament 1.75 mm, 1 kg
- PROTOTYPE: M2.5 x 8 mm countersunk screws, SS304, pack of 10 (camera, Jetson)
- PROTOTYPE: M3 x 12 mm button-head Allen bolts, pack of 10 (enclosures)
- PROTOTYPE: M3 x 5 mm brass heat-set inserts
- PROTOTYPE: 8 x 38 mm wall screws with plugs, pack of 50 (wall head bracket, raceway)
- OPTIONAL: 12 V 2 A DC adapter, 2.1x5.5 mm
- OPTIONAL: Solderless breadboard, 830 points
- OPTIONAL: Jumper wires female-female 10 cm, 40 pcs (J12 to modules)
- OPTIONAL: Jumper wires male-female 20 cm, 40 pcs (J12 to breadboard)
- PHASE 2: Powered USB 2.0 hub, 4 port (all Jetson ports used in Phase 1)
- PHASE 2: 12 V 2 A DC adapter
- PHASE 2: Solderless breadboard, 830 points
- PHASE 2: Jumper wires male-male 10 cm, 40 pcs
<!-- totals:end -->

## 3. KiCad BOM compared with BOM.csv

Export: `kicad-cli` 10.0.7 (AppImage), command in the `tools/bom_totals.py` docstring. The script checks reference coverage only. Differences found by reading both files:

| Refs | Schematic says | BOM.csv says | Action |
|---|---|---|---|
| U11 | 2D LiDAR, model TBD | model unconfirmed | agree; user to supply |
| U3 | USB speaker (Logitech S150) | same, model to confirm | confirm |
| PS1 | Dev-kit adapter, 19 V | merged into the Jetson kit line | check the voltage on its label |
| U21 | TSOP38238 | TSOP1838 (listing that opened) | substitute: check pinout, or buy TSOP38238 |
| Q25 | PN2222A (2N2222A), TO-92 | 2N2222A TO-92, pack of 3 | check lead order |
| C27 | 1000u 6.3 V | 1000 uF 16 V, pack of 2 | higher rating is fine; check can size against the 10 mm footprint |
| C21, C28 | 100n | one pack of 5 | pack quantity |
| R30–R33, R24–R26, R28, R29 | individual values | one mixed resistor pack | pack contents not confirmed to hold 47, 100, 330, 1k, 10k |
| J22, J31 | KiCad PCB barrel-jack footprint | screw-terminal jack | footprint is symbolic for breadboard use |
| SW23, SW30 | STOP, but footprint `SW_PUSH_6mm` | 30 mm red momentary button | schematic footprint is wrong for the part |
| LED1 | footprint of a single 5050 LED | 12-LED ring module | footprint is symbolic |
| LA21, LA30 | 12 V lamp, 1 A | 1 m LED strip | measure strip current; the listing was not checked against 1 A |
| J23, J30 | BME280 breakout, 4-pin | GY-BME280-5V | wire by silkscreen names; feed 3.3 V per schematic note 10 and confirm the module works on it |
| W20 | USB lead (Phase 2) | micro-USB data cable | agree |
| (note only) | powered USB 2.0 hub, in schematic text | PHASE 2 line | no symbol |

The KiCad export carries no section, MPN or price fields, so sections come from `BOM.csv` and the schematic's block drawing. The DNP column is empty: OPTIONAL and PHASE 2 parts are not marked do-not-populate in the schematic.

## 4. How prices were taken

- A VERIFIED price was read from the page at the URL in the row on the date in the row. ElectronicsComp, Evelta and Shokitech show the selling price excluding 18 % GST; the CSV unit price is that figure × 1.18, and the note column keeps the listed figure. ElectronicsComp's separate "MRP" figure is not used.
- Golchha Computer, Moglix and Computech Store figures are as listed (Golchha and Moglix say including taxes; Computech's tax basis was not checked).
- Out of stock when opened: wall screws (Moglix), speaker (Computech).
- **UNVERIFIED**, price left blank: pages that answered with a bot check (Robocraze, Robu.in, Tanotis, DigiKey: STOP button, camera, TSAL6200, 74AHCT125, WS2812B ring) were not worked around. The raceway page opened, but its headline price does not tie to a width or a GST basis. The LiDAR has no listing because its model is unknown.
- Screw, insert and raceway sizes and counts are provisional until the wall-head and floor-pod CAD and the on-site cable run are fixed. `cad/` still describes an AMR LiDAR stand and a base unit, so it was not used as a final fastener list.

## 5. Left as it was

`hardware/WIRING.md`, `hardware/wiring_notes.md`, `config/io.yaml`, `cad/` and the older reports under `docs/` still describe earlier layouts or quote earlier totals.
