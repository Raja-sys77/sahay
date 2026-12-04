# SAHAY ESP32 Hub Firmware

PlatformIO project for the ESP32-WROOM-32 DevKit peripheral hub connected to the Jetson Orin Nano via USB serial (115200 baud, newline-delimited JSON).

## Pin Assignment (Spec §15.3)
- **GPIO 4**: IR LED TX via 1 kΩ base resistor + 2N2222 NPN + 47 Ω to +5 V
- **GPIO 34**: 38 kHz IR Receiver OUT (3.3 V, input-only)
- **GPIO 21 / 22**: BME280 I2C SDA / SCL (3.3 V, address `0x76` or `0x77`)
- **GPIO 18**: WS2812B 12-LED ring DIN via 330 Ω (+5 V supply with 1000 µF cap; brightness capped at 30%)
- **GPIO 26**: 12 V LED lamp low-side IRLZ44N MOSFET gate via 100 Ω + 10 kΩ pull-down to GND
- **GPIO 27**: Physical STOP override push button to GND (`INPUT_PULLUP`, 30 ms debounce)
- **GPIO 2**: Onboard status LED (blinks on each received serial command)

## Safety Invariants
- All outputs initialize OFF at boot (`{"evt":"boot","fw":"1.0.0"}`).
- Pressing the STOP override button cuts the 12 V lamp, cancels active IR learn, turns the ring solid red, emits `{"evt":"override","pressed":true}`, and rejects every actuation command with `ok:false,err:"override"` in firmware regardless of Jetson state.
- If no line is received from the Jetson for 5000 ms, the lamp turns OFF and the ring pulses red slowly (0.5 Hz); it recovers on the next `ping`.

## Third-Party Library Licenses
Libraries are fetched via PlatformIO `lib_deps` (never copied into this repository):
- `IRremoteESP8266`: LGPL-2.1
- `Adafruit BME280 Library` + `Adafruit Unified Sensor`: BSD-3-Clause
- `FastLED`: MIT
- `ArduinoJson`: MIT

## Build & Upload
```bash
cd firmware/esp32
pio run
pio run -t upload
pio device monitor -b 115200
```
