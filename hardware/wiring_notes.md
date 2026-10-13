# SAHAY — Low-Voltage Electrical Wiring Notes

**Document:** `hardware/wiring_notes.md`  
**Phase:** Phase 8 Deliverable (Worker B)  
**Safety Status:** STRICTLY LOW-VOLTAGE ONLY. No mains voltage is routed, switched, or connected in this design.

---

## 1. System Power Architecture

1. **Power Input:**
   - 12V DC ± 5% via 2.1mm / 5.5mm center-positive DC barrel jack from an external commercial AC-DC adapter (IEC 62368-1 approved).
   - Input protection: 3A PPTC resettable fuse + unidirectional TVS diode (SMBJ12A) for overvoltage and transient suppression + P-channel MOSFET (AO3401A) reverse-polarity protection.

2. **Step-Down Regulation:**
   - **Main 5V Rail (VCC_5V):** Step-down buck regulator (e.g., MP1584 / LM2596 module) supplying up to 3A to the compute carrier board and USB peripherals.
   - **Auxiliary 3.3V Rail (VCC_3V3):** Low-dropout (LDO) regulator (AMS1117-3.3) for GPIO logic reference, I2C pull-ups, and optical sensors.

---

> [!WARNING]
> **PROVISIONAL HARDWARE SPECIFICATION:**
> The following 40-pin header assignments, pin numbers, and peripheral interface wiring are provisional design assumptions. They are not derived from verified physical measurements of the currently unpowered Jetson carrier board. Pin assignments must be verified against the official NVIDIA Jetson carrier board pinmux datasheet and physically measured in Phase 0/3 before hardware assembly.

All GPIO signals operate at **3.3V LVTTL**. Any Jetson 1.8V GPIOs must pass through a bi-directional level shifter (TXS0108E) before connecting to external 3.3V modules.

| Jetson 40-Pin Header Pin | Signal Name | Type | Direction | Connected Subsystem / Component | Function Description |
|---|---|---|---|---|---|
| Pin 1, 17 | 3V3_PWR | Power | Out | System 3.3V Rail | Reference voltage for level shifters & pull-ups |
| Pin 2, 4 | 5V_PWR | Power | In/Out | Main 5V Rail | Regulated 5V compute board power input |
| Pin 6, 9, 14, 20 | GND | Power | — | Common Ground | Unified system ground plane |
| Pin 3 (I2C1_SDA) | I2C_SDA | Data (OD) | Bidirectional | Temp Sensor (TMP117 / BME280) | I2C serial data line (4.7kΩ pull-up to 3.3V) |
| Pin 5 (I2C1_SCL) | I2C_SCL | Clock (OD) | Out | Temp Sensor (TMP117 / BME280) | I2C serial clock line (4.7kΩ pull-up to 3.3V) |
| Pin 8 (UART1_TX) | UART_TX | Signal | Out | 2D LiDAR (A1-class / RPLiDAR) | LiDAR command / motor PWM control |
| Pin 10 (UART1_RX)| UART_RX | Signal | In | 2D LiDAR (A1-class / RPLiDAR) | LiDAR point stream data packet reception |
| Pin 12 (GPIO 18) | LED_AMBER | Signal | Out | Status LED Driver (Amber) | High = Active (Turned ON during `PROMPTING`) |
| Pin 16 (GPIO 23) | LED_GREEN | Signal | Out | Status LED Driver (Green) | High = Active (Turned ON during `CONFIRMED`) |
| Pin 18 (GPIO 24) | IR_MOD_OUT | Signal | Out | IR LED Driver (Q1 NPN) | 38 kHz modulated IR blast for AC temp step |
| Pin 22 (GPIO 25) | RELAY_TRIG | Signal | Out | Stand-in Actuator Relay Driver | Low-voltage test load trigger (LED / buzzer) |

---

## 3. Peripheral Driver Circuits

### 3.1 Infrared Transmitter (IR Driver)
- **Modulation:** 38 kHz carrier frequency generated via hardware PWM or timer daemon.
- **Circuit:** 
  - GPIO 24 drives the base of a 2N2222 NPN transistor through a 1 kΩ base resistor.
  - Collector connects to the cathode of a high-output 940 nm infrared LED (e.g., TSAL6200).
  - Anode connected to +5V through a 33 Ω current-limiting resistor (yielding ~100 mA pulsed current).
  - Reverse 1N4148 diode across IR LED for inductive spike suppression.

### 3.2 Stand-in Actuator Driver (Low-Voltage Test Load Only)
- **Circuit:**
  - GPIO 25 drives the gate of a 2N7002 N-channel MOSFET through a 100 Ω gate resistor, with a 100 kΩ pull-down to GND.
  - Drain switches a 5V SPDT mini-relay coil (or labelled test LED + buzzer indicator).
  - Flyback diode (1N4007) placed across relay coil terminals.
- **SAFETY MANDATE:**
  - Relay contacts are wired ONLY to low-voltage indicator loads (5V/12V LED indicator).
  - **MAINS ELECTRICITY CLAUSE:** Mains-voltage circuits (230V AC) are strictly prohibited from this PCB/wiring harness. Any household appliance relay is installer-wired externally and is not part of this schematic.

### 3.3 Visual Status Cue (Dual Amber / Green LED)
- 3.3V GPIO pins directly drive two independent LEDs through 220 Ω current-limiting resistors:
  - Amber LED: Driven by GPIO 18 (Current ~ 6 mA).
  - Green LED: Driven by GPIO 23 (Current ~ 6 mA).

---

## 4. Grounding and Noise Isolation
- A star-ground topology connects the high-current relay/motor ground return directly to the power input barrel jack filter capacitor, isolating compute and audio grounds from inductive transients.
