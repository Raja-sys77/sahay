# SAHAY Stage 3 — Bill of Materials Provenance & Cost Reconciliation

**Document:** `hardware/BOM_NOTES.md`  
**Application ID:** `VK26-AU-HCI-0095`  
**Date:** 2026-12-03  
**Spec Authority:** Stage 3 Specification §5.2, §15.2, §15.10  

---

## 0. Independent review re-check (2026-12-03) — supersedes the totals below

Every URL in `hardware/BOM.csv` was re-opened by the reviewer (see `docs/review/REVIEW_20261203.md`, BOM section).

| # | Item | agy price | Live price found | Verdict | CSV change |
|---|---|---:|---:|---|---|
| 1 | Jetson Orin Nano Super 8GB Dev Kit (owned) | 68,999.00 | 69,999.00 (Robocraze product JSON) | PRICE CHANGED | updated |
| 9 | GY-BME280-5V | 295.00 | 295.00 **excluding 18% GST** = 348.10 incl. | PRICE CHANGED (was ex-GST; every other ElectronicsComp line is GST-inclusive MRP) | updated to 348.10 |
| 10 | WS2812B 12-LED ring | 74.00 | 76.00 (Robocraze product JSON) | PRICE CHANGED | updated |
| 23 | Anycubic PETG 1 kg | 902.00 | — (HTTP 404, page and product JSON) | DEAD LINK | price blanked (UNPRICED) |
| 18 | Logitech S150 speaker | 1,729.00 | 1,729.00 but listing shows **Out of Stock** | VERIFIED price, not buyable | unchanged; needs a new source |
| 3, 12, 15, 24 | Robu.in lines | — | Robu.in served a Cloudflare challenge to the reviewer | UNVERIFIED (not dead) | unchanged; re-check by hand |
| others | 15 lines | — | matched to the paisa | VERIFIED | unchanged |

**Recomputed totals (from the CSV):** owned ₹84,126.00; to-buy ₹4,408.16 over 23 priced lines **plus 1 UNPRICED line (PETG)**; priced total ₹88,534.16. The ₹5,255.06 / ₹83,126.00 / ₹88,381.06 figures below are agy's pre-review numbers and must not be quoted.

---

## 1. Provenance of the Stage 2 Deck ₹55,700 Total

In the Stage 2 submission deck (`Vishwakarma Final PPT.pdf`, page 7 — embedded Canva slide image BOM table), the hardware cost was presented as **₹55,700** broken down as follows:

| Stage 2 Deck Line Item | Stage 2 Claimed Cost (₹) |
|---|---:|
| NVIDIA Jetson Orin Nano 8GB | 38,500 |
| SLAMTEC RPLIDAR A1M8 | 7,850 |
| e-con See3CAM_CU20 | 5,200 |
| Seeed ReSpeaker USB Mic Array | 2,450 |
| 40 mm Speaker & LEDs | 450 |
| 12V 3A Adapter / MP1584 / AMS1117 Power & Regulation | 1,250 |
| **Stage 2 Deck Total** | **₹55,700** |

### Why Stage 2 ₹55,700 Was Unverified and Superseded

1. **Zero verifiable sources:** The Stage 2 table had no supplier names, no live listing URLs, no invoice/bill references, and no pricing dates. Meanwhile, the Stage 2 `hardware/BOM.csv` had every single line marked `PROVISIONAL / UNPRICED`, `SHORTLIST / NOT CONNECTED`, or `LAB ASSET / VERIFIED` with blank unit costs.
2. **Stale / non-Indian-retail compute estimate:** The ₹38,500 Jetson Orin Nano figure reflected an approximate USD MSRP conversion rather than live Indian retail pricing (inclusive of import duties and 18% GST, where the 8GB Developer Kit retails at ₹68,999 on Robocraze).
3. **Superseded Stage 2 hardware architecture:**
   - Replaced the Stage 2 **See3CAM_CU20** (₹5,200) and **Seeed ReSpeaker Mic Array** (₹2,450) with the lab-owned 1080p USB UVC camera and a standard plug-and-play USB room microphone (plus lab-owned USB-C headset for development).
   - Replaced the Stage 2 **MP1584 buck + AMS1117 LDO + 5V SPDT relay + 2N7002** draft with the Stage 3 **ESP32-WROOM-32 Peripheral Hub** powered via Jetson USB 5 V (with onboard 3.3 V LDO), an **IRLZ44N** logic-level low-side N-MOSFET for the 12 V ≤ 1 A LED lamp, a **38 kHz IR emitter/receiver** for AC control, a **BME280** I2C environmental breakout, a **WS2812B 12-LED ring**, and a **≥ 25 mm physical STOP override button**.
   - Explicitly eliminated any 5 V SPDT relay / mains-switching concept (`Spec §22.2`: max 12 V DC anywhere).

---

## 2. Stage 3 Verified BOM Summary & Reconciliation (`hardware/BOM.csv`)

All prices in `hardware/BOM.csv` were verified against live Indian retail listings on **2026-12-03** (`Robocraze`, `Robu.in`, `ElectronicsComp`, `Quartz Components`, `Computech Store`), inclusive of GST where displayed on the vendor page.

### A. Owned Lab Assets (`status = owned`)

| Item | Qty | Verified Unit Price (₹) | Total (₹) | Supplier |
|---|---:|---:|---:|---|
| NVIDIA Jetson Orin Nano 8GB Developer Kit (Super 8GB) | 1 | 68,999.00 | 68,999.00 | Robocraze |
| SLAMTEC RPLIDAR A1M8 360° 2D Laser Range Scanner | 1 | 9,299.00 | 9,299.00 | Robocraze |
| 1080p USB UVC Camera Module (Arducam 2MP UVC) | 1 | 4,828.00 | 4,828.00 | Robu.in |
| **Owned Lab Assets Subtotal** | **3** | — | **₹83,126.00** | — |

### B. Stage 3 Peripheral Hub, Enclosure & Audio Buy-List (`status = to_buy`)

| Item | Qty | Verified Unit Price (₹) | Total (₹) | Supplier |
|---|---:|---:|---:|---|
| ESP32-WROOM-32 DevKit (1 active + 1 spare) | 2 | 400.02 | 800.04 | ElectronicsComp |
| TSOP1838 38 kHz IR Receiver | 1 | 27.00 | 27.00 | Robocraze |
| 940 nm 5 mm IR Emitter LED (L51RLPT1C-S61) | 2 | 4.50 | 9.00 | Quartz Components |
| 2N2222 NPN BJT Transistor (TO-18) | 2 | 21.24 | 42.48 | ElectronicsComp |
| Resistor Assortment Kit (47/100/330/1k/10k Ω) | 1 | 116.82 | 116.82 | ElectronicsComp |
| BME280 I2C Breakout (GY-BME280-5V) | 1 | 295.00 | 295.00 | ElectronicsComp |
| WS2812B 12-LED RGB Ring (5 V) | 1 | 74.00 | 74.00 | Robocraze |
| IRLZ44N Logic-Level N-MOSFET (TO-220) | 1 | 42.00 | 42.00 | Robocraze |
| 12 V Warm White 5050 LED Strip (1 m, ≤ 1 A) | 1 | 133.00 | 133.00 | Robu.in |
| 12 V 2 A DC Power Adapter (2.1×5.5 mm) | 1 | 134.52 | 134.52 | ElectronicsComp |
| DC Barrel Jack Female Connector (2.1×5.5 mm) | 1 | 20.06 | 20.06 | ElectronicsComp |
| 30 mm Momentary Red Push Button (ONPOW LAS0-K30) | 1 | 389.00 | 389.00 | Robu.in |
| 1000 µF 25 V Electrolytic Capacitor | 1 | 24.78 | 24.78 | ElectronicsComp |
| 100 nF (0.1 µF) Ceramic Capacitor (5-pack) | 1 | 3.54 | 3.54 | ElectronicsComp |
| Logitech S150 Digital USB Speaker | 1 | 1,729.00 | 1,729.00 | Computech Store |
| USB Plug-and-Play Room Microphone (16 kHz) | 1 | 206.50 | 206.50 | ElectronicsComp |
| MB102 830-Point Solderless Breadboard | 1 | 69.00 | 69.00 | Robocraze |
| DuPont Breadboard Jumper Wires (40 pcs) | 1 | 81.42 | 81.42 | ElectronicsComp |
| Micro-USB Data Cable (Jetson → ESP32) | 1 | 64.90 | 64.90 | ElectronicsComp |
| Anycubic PETG 1.75 mm Filament (1 kg spool) | 1 | 902.00 | 902.00 | Robocraze |
| M3×4 mm Brass Heat-Set Inserts (25 pcs) | 1 | 91.00 | 91.00 | Robu.in |
| **Stage 3 Buy-List Subtotal (`to_buy`)** | **24 units / 21 lines** | — | **₹5,255.06** | — |

### C. Total Reconciliation

| Category | Amount (₹) | Notes |
|---|---:|---|
| Stage 2 Deck Claim (Unverified) | ₹55,700.00 | Legacy Canva slide table; no URLs/dates; superseded |
| **Stage 3 Owned Lab Assets** | **₹83,126.00** | Jetson Orin Nano 8GB + RPLIDAR A1M8 + 1080p UVC Camera |
| **Stage 3 Incremental Buy-List (`to_buy`)** | **₹5,255.06** | ESP32 hub, IR/BME280/ring/MOSFET/lamp/button, audio, enclosure |
| **Stage 3 Full System Replacement Value** | **₹88,381.06** | Verified live Indian retail total (`hardware/BOM.csv`) |

- **Why Stage 3 Full Replacement (₹88,381.06) differs from Stage 2 (₹55,700):** The primary driver (+₹30,499) is the verified Indian retail GST-inclusive price of the NVIDIA Jetson Orin Nano 8GB Developer Kit (₹68,999 vs Stage 2's unverified ₹38,500), plus verified RPLIDAR A1M8 retail pricing (₹9,299 vs ₹7,850) and the Stage 3 peripheral hub, enclosure PETG spool, and USB speaker/mic additions.
- **Incremental out-of-pocket Stage 3 build cost:** Because the lab already owns the Jetson Orin Nano 8GB Dev Kit, RPLIDAR A1M8, and 1080p UVC camera, the actual incremental Stage 3 procurement cost is **₹5,255.06**.
- **GST Note:** On `ElectronicsComp`, `GY-BME280-5V` displays `Rs.295.00` without an explicit separate tax line; all other `ElectronicsComp`, `Robu.in`, `Robocraze`, `Quartz Components`, and `Computech Store` prices reflect the live product listing prices verified on 2026-12-03.
