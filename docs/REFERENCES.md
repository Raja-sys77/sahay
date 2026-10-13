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

## 2. Software Frameworks & Licensing Check

All software components integrated or targeted for integration comply with the permissive license policy (no AGPL or GPL code permitted in the repository):

| Component / Library | Purpose in SAHAY | License | Verification Source |
|---|---|---|---|
| **Python Standard Library (dataclasses, hmac, json)** | Core schemas, tokens, audit logging | PSF License 2.0 (Permissive) | Python Software Foundation |
| **PyYAML** | Configuration loading (`policy.yaml`, `zones.yaml`) | MIT License | Official PyPI metadata & repo license |
| **pytest** | Deterministic unit & safety testing | MIT License | Official pytest source license |
| **OpenCV (`cv2`)** | Camera capture, homography calibration | Apache License 2.0 | OpenCV repository `LICENSE` |
| **NumPy** | Array manipulations & embedding operations | BSD 3-Clause | NumPy repository `LICENSE.txt` |
| **ZeroMQ (`pyzmq`)** | Inter-process message passing broker | BSD 3-Clause / LGPL (pyzmq is BSD-3-Clause) | PyZMQ source repo `LICENSE.BSD` |

---

## 3. Hardware Reference Materials

1. **NVIDIA Jetson Linux Developer Guide:**
   - URL: `https://docs.nvidia.com/jetson/`
   - Scope: JetPack L4T kernel documentation, GPIO memory mapping, NVidia nvpmodel power modes.
2. **Vishay Semiconductors TSAL6200 High Speed Infrared Emitting Diode Datasheet:**
   - Document: Rev. 2.5, Vishay Intertechnology, Inc.
   - Scope: 940 nm peak wavelength, 30° half intensity angle, forward voltage 1.35V.
