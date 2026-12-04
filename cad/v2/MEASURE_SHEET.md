# SAHAY CAD v2 - measure sheet

Use a vernier caliper, millimetres, one decimal. Write each result into
[measurements.yaml](measurements.yaml) under the key shown and change its
`src` to `measured`. **Do not print any part until sections 1 to 6 are done.**

## 1. Printer (decides how parts are split)

| What | Key | Your value |
|---|---|---|
| Bed X, Y (usable) | `printer.bed_x`, `printer.bed_y` | |
| Maximum print height | `printer.bed_z` | |
| Printer model | note it here | |

## 2. LiDAR

| What | Key | Current value (source) | Your value |
|---|---|---|---|
| Full model text on the label (A1M8-R?) | `lidar.model` | RPLIDAR A1M8 (project) | |
| Total height, motor board face to rotor top | `lidar.total_h` | 51.0 (2016 datasheet) | |
| Laser window centre above that same lowest face | `lidar.scan_plane_z` | 42.0 (datasheet) | |
| Hole spacing: pair near rotor / pair near motor / distance between pairs | `lidar.hole_xy` | 56 / 40 / 70 (datasheet) | |
| Screw that fits those holes | `lidar.screw_d` | 2.5 (assumed) | |
| USB adapter board length, width, height with plug | `lidar.usb_adapter_xyz` | 55 x 30 x 15 (assumed) | |

## 3. Camera

| What | Key | Current value | Your value |
|---|---|---|---|
| Exact model printed on board or box | `camera.model` | B0205? (inferred) | |
| Main board width, height | `camera.board_w/h` | 38 x 38 (shop listing) | |
| Mounting hole centre spacing and hole diameter | `camera.hole_pitch`, `screw_d` | 34, M2 (assumed) | |
| Lens barrel diameter | `camera.lens_barrel_d` | 17 (assumed) | |
| Board front face to lens front | `camera.lens_protrusion` | 20 (assumed) | |
| Depth behind board including plug | `camera.rear_depth` | 8 (assumed) | |
| Total width including side IR LED boards (photo please) | `camera.ir_boards_width_total` | 62 (assumed) | |

## 4. Microphone and speaker

| What | Key | Current value | Your value |
|---|---|---|---|
| Mic model; body W x D x H once off its stand | `microphone.body_xyz` | 30 x 12 x 20 (assumed) | |
| Which speaker you will really use (the S150 listing was out of stock) | note it | | |
| Speaker driver diameter and depth | `speaker.driver_d`, `driver_depth` | 40, 20 (assumed) | |

## 5. Jetson Orin Nano Developer Kit

| What | Key | Current value | Your value |
|---|---|---|---|
| Hole centres on the carrier: long way, short way | `jetson.hole_xy` | 86 x 58 (scaled from NVIDIA drawing) | |
| Can you remove the stock plastic base (antennas are attached to it)? | note it | design assumes board on standoffs | |
| Screw that fits | `jetson.screw_d` | M2.5 (assumed) | |
| Space needed behind the ports with your plugs and cable bend | `jetson.plug_depth_behind_ports` | 45 (assumed) | |

## 6. Cables

| What | Key | Current value | Your value |
|---|---|---|---|
| Thickest USB cable diameter | `cables.usb_cable_d` | 4.5 (assumed) | |
| Widest moulded plug, width x height | `cables.usb_plug_wh` | 16 x 8 (assumed) | |
| Do camera / mic / speaker cables reach about 1.8 m, or need extensions? | note it | | |

## 7. STOP pad (optional) and light ring (future)

| What | Key | Current value | Your value |
|---|---|---|---|
| Button panel hole, bezel diameter, depth behind panel | `stop_button.*` | 30, 36, 40 (assumed) | |
| LED ring outer, inner diameter, thickness (if owned) | `light_ring.*` | 37, 23, 3.2 (assumed) | |

## 8. Small hardware

| What | Key | Current value | Your value |
|---|---|---|---|
| Insert hole that holds your M3 x 4 brass insert (print a test coupon) | `hardware.m3_insert_hole_d` | 4.0 (assumed) | |
| Stick-on rubber foot diameter and height (the pod's air gap) | `hardware.rubber_foot_d/h` | 12, 4 (assumed) | |

## 9. Room

| What | Your value |
|---|---|
| Wall type at the head position (brick, board, tile) and screws or tape | |
| Head mounting height you want (1.8 to 2.2 m) | |
| Distance and route from head to floor pod | |

After filling in values, run `python3 cad/v2/build.py` and check
`cad/v2/out/FIT_CHECK.md`.
