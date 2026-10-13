# SAHAY — References and External Sources List

**Document:** `docs/REFERENCES.md`  
**Phase:** Phase 8 Deliverable (Worker C)  
**Status:** Verified Sources, Citations & Software Licenses

---

## 1. Demographic & Clinical Literature

1. **UNFPA India Ageing Report 2023:**
   - *Citation:* United Nations Population Fund (UNFPA) India, *Caring for Our Elders: Institutional Responses: India Ageing Report 2023*, New Delhi.
   - *Claim supported:* India aged 60+ population ~138 million in 2021; projected to double to > 20% by 2050.
2. **Agewell Foundation Study on Solo Aging (2024):**
   - *Citation:* Agewell Foundation, *Study on Solo Aging: Survey of 10,000 Older Persons Across India*, September 2024 (Reported via PTI).
   - *Claim supported:* 14.3% of older adults live alone; 41.9% of those living alone have done so for 5+ years.
3. **Longitudinal Ageing Study in India (LASI) Wave 1 (Falls):**
   - *Citation:* LASI Wave 1 (2017-2019), International Institute for Population Sciences (IIPS), published in *BMC Geriatrics* 2022.
   - *Claim supported:* Overall fall prevalence among older adults (60+) in India is 12.5% (13.6% women, 11.4% men).
4. **LASI Wave 1 (Visual Impairment):**
   - *Citation:* LASI Wave 1 Visual Health Module, published in *BMC Public Health* 2022.
   - *Claim supported:* ~34% of older adults report visual impairment/low vision; 1.63% complete blindness; risk of falls correlates with worsening visual impairment.

---

## 2. Software Frameworks & Licensing Verification

Licenses verified directly from local package dist-info files on host:

| Component / Library | Purpose in SAHAY | Declared License | Verified Local License File & Quoted First Line | Verification Status |
|---|---|---|---|---|
| **pytest** | Deterministic unit & safety testing | MIT License | File: `/home/magiclab/.local/lib/python3.10/site-packages/pytest-9.1.1.dist-info/licenses/LICENSE`<br>First Line: `"The MIT License (MIT)"` | **VERIFIED** |
| **NumPy (`numpy`)** | Array manipulation & embeddings | BSD 3-Clause | File: `/home/magiclab/.local/lib/python3.10/site-packages/numpy-1.26.4.dist-info/LICENSE.txt`<br>First Line: `"Copyright (c) 2005-2023, NumPy Developers."` | **VERIFIED** |
| **PyYAML (`yaml`)** | Configuration loading (`policy.yaml`, `zones.yaml`) | MIT License | System debian package (`python3-yaml`). File: `/usr/share/doc/python3-yaml/copyright`<br>License section: `"MIT License"` | **VERIFIED** |
| **OpenCV (`cv2`)** | Camera capture & homography | Apache 2.0 / BSD | Host package metadata not installed in user site; targeted for board JetPack runtime. | **UNVERIFIED (Targeted for Board)** |
| **ZeroMQ (`pyzmq`)** | Multi-process IPC broker | BSD 3-Clause / LGPL | Host package metadata not installed in user site; targeted for board runtime. | **UNVERIFIED (Targeted for Board)** |

---

## 3. Hardware Reference Materials

1. **NVIDIA Jetson Linux Developer Guide:**
   - URL: `https://docs.nvidia.com/jetson/`
   - Scope: JetPack L4T kernel documentation, GPIO memory mapping, NVidia nvpmodel power modes.
2. **Vishay Semiconductors TSAL6200 High Speed Infrared Emitting Diode Datasheet:**
   - Document: Rev. 2.5, Vishay Intertechnology, Inc.
   - Scope: 940 nm peak wavelength, 30° half intensity angle, forward voltage 1.35V.
