# ERC notes: `hardware/sahay.kicad_sch`

Result (`erc_report.rpt`, 2026-12-04): **0 errors, 0 warnings, 0 exclusions, 0 ignored checks.**

```bash
kicad-cli sch erc --severity-all -o hardware/erc_report.rpt hardware/sahay.kicad_sch
```

## Settings
- `sahay.kicad_pro` raises the four checks that KiCad ignores by default to *warning*: `single_global_label`, `four_way_junction`, `simulation_model_issue` and `footprint_filter`. The report therefore lists "Ignored checks: None". All four checks pass.
- No ERC exclusions and no `ERC exclusion` markers are used.

## How the clean result is reached (no checks are suppressed)
- **Unused pins** on the Jetson J12 header (U10 unit B), the ESP32-DevKitC (U20), the spare 74AHCT125 outputs and WS2812B DOUT carry explicit no-connect flags. A flag means "this design does not wire it". The flag does not mean the pin is unconnected on the board: J12 GND pins 9, 14, 20, 25, 30 and 34 are ground on the carrier but are not wired here. One header GND (pin 6 or pin 39) per side is enough.
- **Power nets:** `+3V3_ESP` and `+5V_ESP` are driven by the DevKit 3V3 and 5V pins, typed *power output*, because the board's LDO and its USB supply make these rails. `+3V3_JET` is driven by J12 pin 1, also *power output*. `VDC_IN` is driven by PS1 `+` (power output). `GND` has one PWR_FLAG (`#FLG`, in the floor pod), because no part drives ground.
- **J12 pin 17** (the second 3.3 V pin) is left open on purpose. Tying two *power output* pins together would be a real pin_to_pin conflict.
- **USB connections** are modelled as one passive pin per cable end (see schematic note 3). They are not differential pairs, so ERC has nothing to check on them beyond connectivity.

## Limits of this ERC
- ERC checks connectivity and pin types only. It does not check voltages, currents, or whether the Jetson pinout itself is right. The bench check in schematic note 1 is still required.
- The ERC was run with **kicad-cli 10.0.7**, the only KiCad installed on this PC (AppImage). **KiCad 9 itself was not run**, so "opens in KiCad 9" is checked only against KiCad's source code:
  - `sahay.kicad_sch` has `(version 20250114)` and `sahay.kicad_sym` has `(version 20241209)`. These equal `SEXPR_SCHEMATIC_FILE_VERSION` and `SEXPR_SYMBOL_LIB_FILE_VERSION` on KiCad's 9.0 branch (`eeschema/sch_file_versions.h`). KiCad master is at 20261130.
  - Every unquoted token in both files appears in the 9.0 branch's `eeschema/schematic.keywords`, apart from the stroke styles `dash` and `solid`, which KiCad 9 also knows. An earlier copy had `(power global)`, which is KiCad 10 syntax; it is now written as KiCad 9's `(power)`. KiCad 10-only symbol flags (`in_pos_files`) are stripped too.
  - `sahay.kicad_pro` is minimal JSON (`meta.version` 3, ERC severities, sheet list). KiCad fills in defaults for missing keys. Not tested in KiCad 9.
  - So the version headers and keywords match KiCad 9 and the files *should* open there, but that is unproven until someone opens them in KiCad 9.
- Footprints are assigned for every part that would sit on a breadboard or perfboard. Off-board modules (camera, microphone, speaker, LiDAR kit, Jetson, ESP32 DevKit, cables, adapter) have no footprint on purpose; their `Description` field says so.

## Pin check
`python3 hardware/pin_check.py [--fw-git-ref agy/c3-esp32-compile]` exports the netlist and checks it. It compares:
- the symbol pin tables against the Espressif DevKitC V4 header table and the NVIDIA jetson-gpio J12 names;
- every `PIN_*` constant in `firmware/esp32/src/main.cpp` against the schematic net and its partner pins;
- the `GPIO n` and `PIN_*` rows, component pins and resistor values in `WIRING.md`;
- the strapping and flash pins, which must stay open.

It exits 1 on any mismatch. Last run: 166 passed, 0 failed, both against the working-tree firmware and against `agy/c3-esp32-compile`. A negative test (firmware `PIN_IR_TX = 5`) gave 3 failures and exit 1.
