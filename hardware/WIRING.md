# SAHAY Stage 3 — Authoritative Hardware Wiring & Power Specification

**Document:** `hardware/WIRING.md`  
**Application ID:** `VK26-AU-HCI-0095`  
**Date:** 2026-12-03  
**Authoritative Firmware & Config Sources:** `firmware/esp32/src/main.cpp` (v1.0.0), `config/io.yaml`, Stage 3 Spec §15.1, §15.3, §15.9, §22.2  

> **Supersession Notice:** `hardware/wiring_notes.md` (Phase 8 draft referencing Jetson 40-pin header GPIO 24/25 and a 5 V SPDT relay) is **superseded Stage 2 material** and MUST NOT be used for assembly.

> **Lab Assembly Photo Status:** Overhead labelled breadboard photograph (`hardware/photos/`) is **Awaiting physical lab assembly (Jetson 10.11.58.25 offline)**.

---

## 1. USB & Serial Peripheral Topology (Jetson Orin Nano 8GB Host)

All host-to-peripheral connections are standard USB links (`config/io.yaml`):

| Jetson Port / Device Node | Connected Device | Protocol / Parameters | Config Key (`config/io.yaml`) |
|---|---|---|---|
| USB Port 1 → `/dev/ttyUSB0` | ESP32-WROOM-32 DevKit (`U1`) | USB-UART, 115200 baud, newline-terminated JSON, 1 s ping / 1 s ack timeout | `esp32.port: /dev/ttyUSB0`, `esp32.baud: 115200` |
| USB Port 2 → `/dev/ttyUSB1` | SLAMTEC RPLIDAR A1M8 (via CP2102 USB-UART adapter) | 115200 baud 360° 2D scan packets, mounted at ~20 cm height on parked AMR | `lidar.port: /dev/ttyUSB1`, `lidar.model: RPLIDAR_A1M8` |
| USB Port 3 → `/dev/video0` | 1080p USB UVC Camera | UVC MJPG 640×480 @ 30 FPS capture in wall-head enclosure | `camera.device: /dev/video0` |
| USB Port 4 → `default` ALSA | USB Room Microphone (USB-C headset during dev) | 16 kHz mono PCM, chunk 512 samples | `audio_in.device: default`, `audio_in.rate: 16000` |
| USB Port 4 / Hub → `default` ALSA | Logitech S150 USB Digital Speaker | ALSA / Piper TTS audio output (wall/base unit) | `audio_out.device: default` |

*Note: Use udev rules or stable `/dev/serial/by-id/...` symlinks during physical bring-up so `/dev/ttyUSB0` (ESP32) and `/dev/ttyUSB1` (RPLIDAR A1M8) do not swap across reboots.*

---

## 2. ESP32-WROOM-32 Peripheral Hub Wire Table

Every pin assignment below matches `firmware/esp32/src/main.cpp` (`PIN_*` constants) and `hardware/sahay.kicad_sch` (0 ERC errors / 0 warnings):

| From | To | Wire Colour | Voltage Rail | Notes |
|---|---|---|---|---|
| Jetson USB (`J1.1 VBUS_5V`) | ESP32 `5V / VIN` (`U1.2`) | Red | +5 V DC | USB-supplied 5 V rail (shared with IR TX LED + WS2812B ring) |
| Jetson USB (`J1.4 GND`) | Breadboard `GND` Bus (`U1.3`) | Black | GND (0 V) | Common system ground plane |
| ESP32 `3V3` (`U1.1`) | Breadboard `+3.3 V` Rail | Orange | +3.3 V DC | Onboard LDO output; powers BME280 and TSOP1838/38238 |
| ESP32 `GPIO 4` (`PIN_IR_TX`) | `R1` (1 kΩ) → `Q1` Base (2N2222 NPN) | Yellow | 3.3 V PWM (38 kHz) | Base drive for 38 kHz AC IR carrier |
| `Q1` Emitter (2N2222) | Breadboard `GND` Bus | Black | GND (0 V) | Low-side NPN emitter return |
| Breadboard `+5 V` Rail | `R2` (47 Ω) → `D1` Anode (940 nm IR LED) | Red | +5 V DC | Pulsed IR emitter current ~70 mA (`(5.0 - 1.4 - 0.2) / 47`) |
| `D1` Cathode (940 nm IR LED) | `Q1` Collector (2N2222) | Yellow | +5 V switched | Pulsed low-side collector sink |
| ESP32 `GPIO 34` (`PIN_IR_RX`) | `U2` `OUT` (TSOP1838 / TSOP38238 Pin 1) | Blue | 3.3 V Logic | Input-only GPIO; active-low 38 kHz demodulated IR |
| Breadboard `+3.3 V` Rail | `U2` `VS` (Pin 3) + `C2` (100 nF to GND) | Orange | +3.3 V DC | Decoupling cap `C2` close to TSOP power pins |
| `U2` `GND` (Pin 2) | Breadboard `GND` Bus | Black | GND (0 V) | Common ground |
| ESP32 `GPIO 21` (`PIN_I2C_SDA`) | `U3` `SDA` (BME280 Breakout Pin 3) | Green | 3.3 V I2C | 400 kHz / 100 kHz I2C data (breakout has onboard pull-ups) |
| ESP32 `GPIO 22` (`PIN_I2C_SCL`) | `U3` `SCL` (BME280 Breakout Pin 4) | White | 3.3 V I2C | I2C clock; `0x76` or `0x77` probed by `bme.begin()` |
| Breadboard `+3.3 V` Rail | `U3` `VCC` (BME280 Pin 1) | Orange | +3.3 V DC | Do NOT power GY-BME280-3.3V from 5 V; keep on 3.3 V rail |
| `U3` `GND` (BME280 Pin 2) | Breadboard `GND` Bus | Black | GND (0 V) | Mounted in baffled chamber away from Jetson exhaust (`cad/v2/measurements.yaml`) |
| ESP32 `GPIO 18` (`PIN_RING_DATA`) | `R3` (330 Ω) → `LED1` `DIN` (WS2812B Ring) | Purple | 3.3 V Data | 330 Ω series damping resistor; add 74AHCT125 if colours glitch |
| Breadboard `+5 V` Rail | `LED1` `VDD` (WS2812B) + `C1` (`+` 1000 µF) | Red | +5 V DC | 1000 µF ≥ 6.3 V electrolytic cap across `VDD`–`GND` at ring |
| `LED1` `GND` + `C1` (`-`) | Breadboard `GND` Bus | Black | GND (0 V) | Ring brightness capped at `30%` (`RING_MAX_BRIGHTNESS = 76/255`) |
| ESP32 `GPIO 26` (`PIN_LAMP_GATE`) | `R4` (100 Ω) → `Q2` Gate (IRLZ44N) | Brown | 3.3 V Logic | Logic-level MOSFET switches fully at 3.3 V; `R5` (10 kΩ) Gate→GND pull-down prevents floating turn-on at boot |
| `Q2` Source (IRLZ44N Pin 3) | Breadboard `GND` Bus & `J2` `-` (`GND`) | Black | GND (0 V) | **Common ground** between ESP32 USB 5 V and 12 V adapter negative |
| `12 V 2 A` Jack (`J2.1 V+`) | `D2` Anode (`+` 12 V LED Lamp/Strip) | Red (thick) | +12 V DC | **+12 V rail isolated strictly to `J2.1`, `D2` anode, and `Q2` drain** |
| `D2` Cathode (`-` 12 V LED Lamp) | `Q2` Drain (IRLZ44N Pin 2) | Grey / Black | +12 V switched | Low-side N-MOSFET switching on negative lamp lead only (≤ 1 A) |
| ESP32 `GPIO 27` (`PIN_OVERRIDE_BTN`) | `SW1` Pin 1 (30 mm Red Push Button) | White | 3.3 V (`INPUT_PULLUP`) | Firmware debounced 30 ms; active-LOW cuts lamp & IR < 100 ms |
| `SW1` Pin 2 | Breadboard `GND` Bus | Black | GND (0 V) | Direct hardware-independent firmware override |
| ESP32 `GPIO 2` (`PIN_STATUS_LED`) | Onboard Blue Status LED | — (PCB) | 3.3 V | Blinks 40 ms on each valid JSON serial command |

### Strapping & Flash Pin Avoidance (Spec §15.3)
- **Unconnected / `no_connect` in schematic:** `GPIO 0`, `GPIO 2` (external), `GPIO 12`, `GPIO 15` (ESP32 boot-strapping pins) and `GPIO 6–11` (internal SPI flash).

---

## 3. Power Budget (5 V & 12 V Rails)

| Rail & Source | Consumers | Max Current Draw | Power (W) | Budget / Limit |
|---|---|---:|---:|---|
| **Jetson Orin Nano DC Input** (dedicated NVIDIA adapter, Spec §22.2) | Jetson Orin Nano 8GB (25 W mode) + USB Camera + USB Mic + USB Speaker + RPLIDAR A1M8 + ESP32 USB | ~2.5 A @ 19 V (wall) / ~25 W compute + ~1.5 A @ 5 V USB | ~33 W | Powered **only** by its own NVIDIA power adapter |
| **USB +5 V Rail (`J1` from Jetson USB)** | ESP32-WROOM-32 (~240 mA peak Wi-Fi off ~80 mA) + WS2812B 12-LED ring @ 30% cap (12 × 60 mA × 0.30 ≈ 216 mA) + IR TX LED pulsed (~70 mA @ ~38 kHz 33% duty ≈ 23 mA avg) | **~320 mA avg** (~460 mA worst-case) | **~2.3 W** | **≤ 500 mA (`0.5 A`) limit** per Spec §15.3 (single USB 2.0/3.0 port safe) |
| **ESP32 +3.3 V LDO Rail (`U1.1`)** | BME280 (~1 mA) + TSOP1838 (~1 mA) + GPIO pull-up/drive (~3 mA) | **~5 mA** | **~0.02 W** | Well within ESP32 AMS1117-3.3 capacity (> 500 mA) |
| **External +12 V DC Rail (`J2` from 12 V 2 A SMPS)** | 12 V 5050 Warm White LED Strip (1 m, ≤ 1 A rated) switched via IRLZ44N | **≤ 1.0 A** | **≤ 12.0 W** | 12 V 2 A adapter provides 2× headroom; Spec §15.7/§22.2 cap is ≤ 1 A |

---

## 4. Electrical & Safety Rules (Spec §22.2 — No Exceptions)

1. **Maximum 12 V DC anywhere in the prototype.** Zero 230 V AC mains wiring, zero mains relays, zero opening of household appliances.
2. **Air-conditioner control is exclusively 38 kHz infrared** (`GPIO 4` → 2N2222 → 940 nm IR LED), emulating the AC's own IR remote.
3. **Strict +12 V isolation:** The +12 V DC rail connects **only** to `J2` (`V+`), the 12 V LED lamp anode, and `Q2` (`IRLZ44N` drain). It MUST NEVER touch `+5V`, `+3V3`, or any ESP32 GPIO pin.
4. **Common Ground (`GND`):** The 12 V adapter negative (`J2 GND`) and Jetson USB `GND` share a single common ground bus at the breadboard / IRLZ44N source (`Q2.S`) so `Vgs` is cleanly referenced to 3.3 V without floating.
5. **Fail-Safe Defaults:** `R5` (10 kΩ pull-down on `Q2` gate) holds the 12 V lamp OFF during ESP32 reset/boot; firmware `setup()` initializes `PIN_LAMP_GATE` LOW; physical STOP button (`GPIO 27`) and 5 s host-link timeout both cut lamp and IR in firmware (< 100 ms) independently of the Jetson.
6. **Pre-Power Verification:** Disconnect both USB and 12 V barrel jack before changing any wire. Every new circuit must be checked by a second person against this table and `hardware/sahay.kicad_sch` prior to applying power.
