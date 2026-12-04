# SAHAY CAD v2

Wall head, wired floor pod (Jetson + 2D LiDAR, model TBD), raceway clips and an optional
STOP pad. The old models in `cad/` are unchanged.

**Status: draft styling.** The concept image has not been received, so the look
follows the written description only. **Do not print** until
[MEASURE_SHEET.md](MEASURE_SHEET.md) is filled in.

## Regenerate

```bash
python3 cad/v2/build.py
```

Needs CadQuery, VTK, Pillow, PyYAML and an X display for the renders
(`--no-render` skips them). `--set group.key=value` overrides one dimension, for
example `--set printer.bed_x=180`.

Everything is written to `out/`: `step/` (one per printed part plus assemblies),
`stl/` (printed parts, already laid on the bed), `renders/` and
[FIT_CHECK.md](out/FIT_CHECK.md).

Dimensions live in [measurements.yaml](measurements.yaml), each with a source tag.
Small modelling offsets (boss diameters, bracket outline, connector keep-outs) are
in the Python files. After changing sizes, rerun and read the fit check: the
layout is parametric, but not every combination of values will fit.

## Printing (PETG, 2.4 mm walls)

| STL | Colour | Qty | Notes |
|---|---|---|---|
| head_shell | white | 1 | back face down; supports under the tilt tongue |
| head_faceplate | dark | 1 | front face down |
| head_light_diffuser | translucent | 1 | |
| head_wall_bracket | white | 1 | plate down |
| pod_shell | white | 1 | upright |
| pod_base_plate | dark | 1 | |
| pod_lidar_deck | dark | 1 | |
| stop_pad_front, stop_pad_wall_plate | white, dark | 1 each | optional |
| raceway_clip | white | 6 | change `clip_design.count` to suit the route |

## Assembly hardware

M3 x 4 brass inserts and M3 screws (head faceplate 4, pod base 4, pod deck 4,
STOP pad 1), M3 screw and nut for the two bracket joints, M2.5 screws for the
Jetson carrier (4) and LiDAR (4), M2 self-tapping screws for the camera (4),
M4 wall screws, cable ties, four stick-on rubber feet. Screw lengths: choose
after the measurements.

## Assembly order

1. Pod: carrier (stock plastic base removed) onto the base plate; tie down the
   LiDAR USB adapter; lower the shell over it and screw up from below.
2. LiDAR onto the deck (screws from underneath), motor toward the rear; deck onto
   the shell. Route the LiDAR USB lead out of the rear opening and into a port.
3. Head: camera, speaker and microphone onto the faceplate; leads out of the rear
   slot; faceplate into the shell, four screws from the back.
4. Bracket to the wall first, then the head; set tilt and tighten.

## Known limits

- The STOP pad has no electronics path in this phase (ESP32 hub is Phase 2).
- The speaker and microphone have no screw fixing yet: collar and pocket only,
  to be glued or revised once the real parts are known.
- The guard rim protects the LiDAR flange and belt, not the rotating head.
- The scan-window check covers the pod only, not walls or furniture.
- LiDAR zero direction relative to `config/io.yaml` walkway sectors must be set
  at commissioning (the motor points to the rear of the pod).
