"""cad/generate_models.py - Parametric CadQuery PETG Models for SAHAY Stage 3.

Builds and exports STEP/STL assemblies and shaded engineering previews from
the measured/datasheet-nominal parameters in `cad/measurements.yaml`:
  1. Wall Head + 0-30 deg slotted tilt bracket (`sahay_head.step`, `sahay_head.stl`)
  2. Base Unit with Jetson top/bottom vents, top STOP button, front speaker grille,
     IR window, isolated opposite-end BME280 slotted vent, and rear cable slots
     (`sahay_base.step`, `sahay_base.stl`)
  3. Low-profile ~200 mm LiDAR AMR stand (`sahay_lidar_stand.step`)
  4. Annotated shaded CAD renders (`preview_head.png`, `preview_base.png`)
"""

from __future__ import annotations

import math
import os
import struct
from typing import Any, Dict, Tuple

import cadquery as cq
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
import numpy as np
import yaml


HERE = os.path.dirname(os.path.abspath(__file__))
MEASUREMENTS_PATH = os.path.join(HERE, "measurements.yaml")


def load_measurements(path: str = MEASUREMENTS_PATH) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Invalid measurements YAML at {path}")
    return data


def build_wall_head(cfg: Dict[str, Any]) -> Tuple[cq.Workplane, cq.Workplane]:
    """Build PETG wall head shell and 0-30 deg slotted downward-tilt bracket."""
    fab = cfg["fabrication"]
    wall = float(fab["wall_thickness_mm"])
    part_clr = float(fab["component_clearance_mm"])
    hole_clr = float(fab["screw_hole_clearance_mm"])

    wh = cfg["wall_head"]
    enc = wh["enclosure"]
    cam = wh["camera"]
    ring = wh["led_ring"]
    mic = wh["microphone"]
    brk = wh["mounting_bracket"]

    w = float(enc["outer_width_mm"])
    h = float(enc["outer_height_mm"])
    d = float(enc["outer_depth_mm"])

    # Main rounded PETG pod shell
    head = (
        cq.Workplane("XY")
        .box(w, d, h)
        .edges("|Z")
        .fillet(8.0)
        .edges("|X")
        .fillet(3.5)
    )
    cavity = (
        cq.Workplane("XY")
        .box(w - 2 * wall, d - 2 * wall, h - 2 * wall)
        .edges("|Z")
        .fillet(6.0)
    )
    head = head.cut(cavity)

    # Front face is -Y (y = -d / 2.0)
    front_y = -d / 2.0
    lens_z = 12.0

    # 1. Unobstructed camera aperture (28.0 mm + part clearance)
    cam_r = (float(cam["unobstructed_aperture_mm"]) + part_clr) / 2.0
    cam_cut = (
        cq.Workplane("XZ", origin=(0.0, front_y, lens_z))
        .circle(cam_r)
        .extrude(wall * 3.0, both=True)
    )
    head = head.cut(cam_cut)

    # Internal camera board mounting bosses (28.0 mm square pitch, M2.5 + hole clearance)
    cam_pitch = float(cam["mounting_hole_pitch_mm"]) / 2.0
    cam_hole_r = (float(cam["mounting_screw_nominal_mm"]) + hole_clr) / 2.0
    for dx in (-cam_pitch, cam_pitch):
        for dz in (-cam_pitch, cam_pitch):
            boss = (
                cq.Workplane("XZ", origin=(dx, front_y + wall, lens_z + dz))
                .circle(3.0)
                .extrude(-6.0)
            )
            hole = (
                cq.Workplane("XZ", origin=(dx, front_y + wall, lens_z + dz))
                .circle(cam_hole_r)
                .extrude(-6.5)
            )
            head = head.union(boss).cut(hole)

    # 2. Coaxial WS2812B 12-LED ring bezel recessed on front face, visible from room
    # Note: Workplane("XZ") normal points along -Y (outward from front face).
    # Positive extrude goes along -Y (outward), negative extrude goes along +Y (into wall).
    ring_od_r = (float(ring["outer_diameter_mm"]) + part_clr) / 2.0
    ring_id_r = max(cam_r + 1.0, (float(ring["inner_diameter_mm"]) - part_clr) / 2.0)
    recess_d = min(wall - 0.6, float(ring["recess_depth_mm"]))
    # Cut shallow annular groove into front wall (along +Y, i.e. -recess_d)
    ring_outer_cut = (
        cq.Workplane("XZ", origin=(0.0, front_y, lens_z))
        .circle(ring_od_r)
        .extrude(-recess_d)
    )
    ring_inner_keep = (
        cq.Workplane("XZ", origin=(0.0, front_y, lens_z))
        .circle(ring_id_r)
        .extrude(-recess_d)
    )
    # Raised outer bezel collar (1.6 mm proud outward along -Y, i.e. +1.6)
    bezel_collar = (
        cq.Workplane("XZ", origin=(0.0, front_y, lens_z))
        .circle(ring_od_r + 1.8)
        .circle(ring_od_r)
        .extrude(1.6)
    )
    head = head.cut(ring_outer_cut.cut(ring_inner_keep)).union(bezel_collar)

    # 3. Microphone acoustic opening below LED ring
    mic_r = (float(mic["acoustic_port_diameter_mm"]) + part_clr) / 2.0
    mic_cut = (
        cq.Workplane("XZ", origin=(0.0, front_y, -24.0))
        .circle(mic_r)
        .extrude(wall * 3.0, both=True)
    )
    head = head.cut(mic_cut)

    # 4. Rear cable exit slot on +Y wall
    cable_w = float(enc["rear_cable_exit_width_mm"]) + part_clr
    cable_h = float(enc["rear_cable_exit_height_mm"]) + part_clr
    rear_cut = (
        cq.Workplane("XZ", origin=(0.0, d / 2.0, -20.0))
        .rect(cable_w, cable_h)
        .extrude(wall * 3.0, both=True)
    )
    head = head.cut(rear_cut)

    # 5. Side pivot bosses (upper & lower) for 0-30 deg slotted tilt bracket
    pivot_r = (float(brk["pivot_screw_nominal_mm"]) + hole_clr) / 2.0
    for side_x in (-w / 2.0, w / 2.0):
        sign = 1.0 if side_x > 0 else -1.0
        for pz in (10.0, -10.0):
            lug = (
                cq.Workplane("YZ", origin=(side_x, 0.0, pz))
                .circle(4.5)
                .extrude(sign * 3.0)
            )
            lug_hole = (
                cq.Workplane("YZ", origin=(side_x - sign * 2.0, 0.0, pz))
                .circle(pivot_r)
                .extrude(sign * 7.0)
            )
            head = head.union(lug).cut(lug_hole)

    # 6. Slotted 0-30 deg downward tilt wall mounting bracket (U-yoke behind head)
    tilt_deg = float(enc["default_tilt_deg"])
    head_tilted = head.rotate((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), -tilt_deg)

    brk_clr = 3.5
    inner_span = w + 6.0 + brk_clr
    arm_t = 4.0
    back_y = d / 2.0 + 18.0
    back_plate = (
        cq.Workplane("XY", origin=(0.0, back_y, 0.0))
        .box(inner_span + 2 * arm_t, 5.0, h + 12.0)
        .edges("|Y")
        .fillet(4.0)
    )
    # Two wall mounting holes (50 mm pitch, M4 + clearance) + center cable clearance
    wall_pitch = float(brk["wall_screw_pitch_mm"]) / 2.0
    wall_hole_r = (float(brk["wall_screw_nominal_mm"]) + hole_clr) / 2.0
    for wz in (-wall_pitch, wall_pitch):
        wh_cut = (
            cq.Workplane("XZ", origin=(0.0, back_y, wz))
            .circle(wall_hole_r + 0.5)
            .extrude(12.0, both=True)
        )
        back_plate = back_plate.cut(wh_cut)
    rear_pass_cut = (
        cq.Workplane("XZ", origin=(0.0, back_y, -12.0))
        .rect(18.0, 14.0)
        .extrude(12.0, both=True)
    )
    back_plate = back_plate.cut(rear_pass_cut)

    # Side yoke arms reaching forward past head pivot & arc slot
    arm_len = back_y + 18.0
    arc_r = float(brk["pivot_arc_radius_mm"])
    for side_sign in (-1.0, 1.0):
        arm_x = side_sign * (inner_span / 2.0 + arm_t / 2.0)
        arm = (
            cq.Workplane("XY", origin=(arm_x, back_y / 2.0 - 9.0, 0.0))
            .box(arm_t, arm_len, 52.0)
            .edges("|X")
            .fillet(4.0)
        )
        # Pivot center hole at z=+10, y=0
        piv_hole = (
            cq.Workplane("YZ", origin=(arm_x, 0.0, 10.0))
            .circle(pivot_r)
            .extrude(arm_t * 3.0, both=True)
        )
        arm = arm.cut(piv_hole)
        # Slotted 0-30 deg arc below pivot at radius 20 mm (discrete arc holes swept into slot)
        slot_steps = 11
        for k in range(slot_steps):
            ang = math.radians(-90.0 - (30.0 * k / (slot_steps - 1)))
            sy = arc_r * math.cos(ang)
            sz = 10.0 + arc_r * math.sin(ang)
            s_cut = (
                cq.Workplane("YZ", origin=(arm_x, sy, sz))
                .circle(pivot_r + 0.2)
                .extrude(arm_t * 3.0, both=True)
            )
            arm = arm.cut(s_cut)
        back_plate = back_plate.union(arm)

    return head_tilted, back_plate


def build_base_unit(cfg: Dict[str, Any]) -> cq.Workplane:
    """Build PETG Base Unit housing Jetson Orin Nano, ESP32, BME280, STOP button, speaker & IR."""
    fab = cfg["fabrication"]
    wall = float(fab["wall_thickness_mm"])
    part_clr = float(fab["component_clearance_mm"])
    hole_clr = float(fab["screw_hole_clearance_mm"])

    bu = cfg["base_unit"]
    enc = bu["enclosure"]
    jetson = bu["jetson_board"]
    spk = bu["speaker"]
    btn = bu["override_button"]
    bme = bu["bme280"]
    ir = bu["ir_emitter"]

    w = float(enc["outer_width_mm"])
    d = float(enc["outer_depth_mm"])
    h = float(enc["outer_height_mm"])
    foot_h = float(enc["foot_height_mm"])

    # Outer shell
    base = (
        cq.Workplane("XY")
        .box(w, d, h)
        .edges("|Z")
        .fillet(8.0)
        .edges("|X")
        .fillet(2.5)
    )
    cavity = (
        cq.Workplane("XY")
        .box(w - 2 * wall, d - 2 * wall, h - 2 * wall)
        .edges("|Z")
        .fillet(6.0)
    )
    base = base.cut(cavity)

    # 4 corner feet on underside (-Z) for bottom airflow intake clearance
    for fx in (-w / 2.0 + 16.0, w / 2.0 - 16.0):
        for fy in (-d / 2.0 + 16.0, d / 2.0 - 16.0):
            foot = (
                cq.Workplane("XY", origin=(fx, fy, -h / 2.0))
                .circle(8.0)
                .extrude(-foot_h)
            )
            base = base.union(foot)

    # 1. Internal thermal baffle isolating BME280 chamber at +X end from Jetson exhaust
    baffle_x = 58.0
    baffle = (
        cq.Workplane("XY", origin=(baffle_x, 0.0, 0.0))
        .box(float(bme["chamber_baffle_wall_mm"]), d - 2 * wall - 1.0, h - 2 * wall - 1.0)
    )
    base = base.union(baffle)

    # 2. Opposite-end BME280 slotted ambient vents on +X end wall (away from Jetson)
    n_slots = int(bme["vent_slot_count"])
    slot_w = float(bme["vent_slot_width_mm"])
    slot_h = float(bme["vent_slot_height_mm"])
    for i in range(n_slots):
        sy = (i - (n_slots - 1) / 2.0) * 6.5
        vent = (
            cq.Workplane("YZ", origin=(w / 2.0, sy, 0.0))
            .rect(slot_w, slot_h)
            .extrude(wall * 3.0, both=True)
        )
        base = base.cut(vent)

    # 3. Top & bottom vents directly over Jetson fan (x = -26 mm, y = 0)
    jx = -26.0
    for i in range(-3, 4):
        slot_len = 52.0 - abs(i) * 5.0
        top_slot = (
            cq.Workplane("XY", origin=(jx + i * 7.5, 0.0, h / 2.0))
            .rect(3.2, slot_len)
            .extrude(wall * 3.0, both=True)
        )
        bot_slot = (
            cq.Workplane("XY", origin=(jx + i * 7.5, 0.0, -h / 2.0))
            .rect(3.2, slot_len)
            .extrude(wall * 3.0, both=True)
        )
        base = base.cut(top_slot).cut(bot_slot)

    # 4. Jetson Orin Nano mounting standoffs (86.0 x 58.0 mm pitch, M2.5 + hole clearance)
    j_px = float(jetson["mounting_hole_pitch_x_mm"]) / 2.0
    j_py = float(jetson["mounting_hole_pitch_y_mm"]) / 2.0
    j_hole_r = (float(jetson["mounting_screw_nominal_mm"]) + hole_clr) / 2.0
    for dx in (-j_px, j_px):
        for dy in (-j_py, j_py):
            standoff = (
                cq.Workplane("XY", origin=(jx + dx, dy, -h / 2.0 + wall))
                .circle(3.8)
                .extrude(6.0)
            )
            shole = (
                cq.Workplane("XY", origin=(jx + dx, dy, -h / 2.0 + wall))
                .circle(j_hole_r)
                .extrude(6.5)
            )
            base = base.union(standoff).cut(shole)

    # 5. Top-face Red STOP Override Pushbutton cutout (28.0 mm + part clearance)
    btn_x = 34.0
    btn_y = 0.0
    btn_r = (float(btn["cutout_diameter_mm"]) + part_clr) / 2.0
    btn_bezel_r = float(btn["bezel_outer_diameter_mm"]) / 2.0
    btn_collar = (
        cq.Workplane("XY", origin=(btn_x, btn_y, h / 2.0))
        .circle(btn_bezel_r + 2.0)
        .circle(btn_r)
        .extrude(2.0)
    )
    btn_cut = (
        cq.Workplane("XY", origin=(btn_x, btn_y, h / 2.0))
        .circle(btn_r)
        .extrude(wall * 4.0, both=True)
    )
    base = base.union(btn_collar).cut(btn_cut)

    # 6. Front Speaker Grille (-Y wall, centered at x = -40 mm)
    spk_x = -40.0
    for row in range(-3, 4):
        for col in range(-3, 4):
            if row * row + col * col <= 11:
                shole = (
                    cq.Workplane("XZ", origin=(spk_x + col * 5.2, -d / 2.0, row * 5.2))
                    .circle(1.6)
                    .extrude(wall * 3.0, both=True)
                )
                base = base.cut(shole)

    # 7. Front IR LED window facing room/AC (-Y wall, x = +24 mm)
    ir_r = (float(ir["window_diameter_mm"]) + part_clr) / 2.0
    ir_cut = (
        cq.Workplane("XZ", origin=(24.0, -d / 2.0, 6.0))
        .circle(ir_r)
        .extrude(wall * 3.0, both=True)
    )
    base = base.cut(ir_cut)

    # 8. Rear cable slots (+Y wall)
    dc_r = (float(enc["dc_jack_diameter_mm"]) + part_clr) / 2.0
    dc_cut = (
        cq.Workplane("XZ", origin=(-62.0, d / 2.0, -8.0))
        .circle(dc_r)
        .extrude(wall * 3.0, both=True)
    )
    usb_w = float(enc["rear_usb_slot_width_mm"]) + part_clr
    usb_h = float(enc["rear_usb_slot_height_mm"]) + part_clr
    usb_cut = (
        cq.Workplane("XZ", origin=(-22.0, d / 2.0, -8.0))
        .rect(usb_w, usb_h)
        .extrude(wall * 3.0, both=True)
    )
    lamp_w = float(enc["rear_lamp_slot_width_mm"]) + part_clr
    lamp_h = float(enc["rear_lamp_slot_height_mm"]) + part_clr
    lamp_cut = (
        cq.Workplane("XZ", origin=(20.0, d / 2.0, -8.0))
        .rect(lamp_w, lamp_h)
        .extrude(wall * 3.0, both=True)
    )
    base = base.cut(dc_cut).cut(usb_cut).cut(lamp_cut)

    return base


def build_lidar_stand(cfg: Dict[str, Any]) -> cq.Workplane:
    """Build low-profile ~200 mm AMR deck LiDAR stand with clear 360-deg scan band."""
    hole_clr = float(cfg["fabrication"]["screw_hole_clearance_mm"])
    ls = cfg["lidar_stand"]

    base_d = float(ls["base_flange_diameter_mm"])
    base_t = float(ls["base_thickness_mm"])
    pcd = float(ls["base_bolt_pcd_mm"])
    base_hole_r = (float(ls["base_bolt_nominal_mm"]) + hole_clr) / 2.0

    mast_h = float(ls["mast_height_mm"])
    mast_od = float(ls["mast_outer_diameter_mm"])
    mast_id = float(ls["mast_inner_bore_mm"])

    top_sz = float(ls["top_plate_size_mm"])
    top_t = float(ls["top_plate_thickness_mm"])
    lidar_pitch = float(ls["lidar_mount_pitch_mm"]) / 2.0
    lidar_hole_r = (float(ls["lidar_mount_screw_nominal_mm"]) + hole_clr) / 2.0

    stand = cq.Workplane("XY").circle(base_d / 2.0).extrude(base_t)
    # 4 base mounting holes
    for ang_deg in (45.0, 135.0, 225.0, 315.0):
        rad = math.radians(ang_deg)
        bx = (pcd / 2.0) * math.cos(rad)
        by = (pcd / 2.0) * math.sin(rad)
        b_hole = (
            cq.Workplane("XY", origin=(bx, by, 0.0))
            .circle(base_hole_r)
            .extrude(base_t * 3.0, both=True)
        )
        stand = stand.cut(b_hole)

    # Hollow vertical column (nothing above top plate so 360 deg scan band is unobstructed)
    mast = (
        cq.Workplane("XY", origin=(0.0, 0.0, base_t))
        .circle(mast_od / 2.0)
        .extrude(mast_h)
    )
    stand = stand.union(mast)

    top_plate = (
        cq.Workplane("XY", origin=(0.0, 0.0, base_t + mast_h))
        .box(top_sz, top_sz, top_t)
        .translate((0.0, 0.0, top_t / 2.0))
        .edges("|Z")
        .fillet(6.0)
    )
    stand = stand.union(top_plate)

    # Central cable bore through stand + top plate
    bore = (
        cq.Workplane("XY", origin=(0.0, 0.0, -1.0))
        .circle(mast_id / 2.0)
        .extrude(base_t + mast_h + top_t + 2.0)
    )
    stand = stand.cut(bore)

    # 4 LiDAR top mounting holes
    for dx in (-lidar_pitch, lidar_pitch):
        for dy in (-lidar_pitch, lidar_pitch):
            lh = (
                cq.Workplane("XY", origin=(dx, dy, base_t + mast_h))
                .circle(lidar_hole_r)
                .extrude(top_t * 3.0, both=True)
            )
            stand = stand.cut(lh)

    return stand


def _read_stl_triangles(stl_path: str) -> np.ndarray:
    """Read binary or ASCII STL into shape (N, 3, 3) float32 triangles."""
    with open(stl_path, "rb") as fh:
        data = fh.read()
    if len(data) >= 84:
        tri_count = struct.unpack("<I", data[80:84])[0]
        if 84 + tri_count * 50 == len(data):
            tris = np.empty((tri_count, 3, 3), dtype=np.float32)
            offset = 84
            for i in range(tri_count):
                floats = struct.unpack_from("<12f", data, offset)
                tris[i, 0] = floats[3:6]
                tris[i, 1] = floats[6:9]
                tris[i, 2] = floats[9:12]
                offset += 50
            return tris

    # Fallback ASCII STL
    verts = []
    for line in data.decode("utf-8", errors="ignore").splitlines():
        parts = line.strip().split()
        if len(parts) == 4 and parts[0] == "vertex":
            verts.append([float(parts[1]), float(parts[2]), float(parts[3])])
    arr = np.asarray(verts, dtype=np.float32)
    return arr.reshape((-1, 3, 3))


def _rasterize_view(
    tris: np.ndarray,
    normals: np.ndarray,
    elev_deg: float,
    azim_deg: float,
    base_rgb: Tuple[float, float, float],
    img_w: int = 760,
    img_h: int = 620,
) -> np.ndarray:
    """Orthographic software z-buffer rasterizer for crisp, occlusion-exact CAD views."""
    el = math.radians(elev_deg)
    az = math.radians(azim_deg)
    # Camera view basis: view_dir points from object toward camera
    view_dir = np.array(
        [math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)],
        dtype=np.float32,
    )
    right = np.array([-math.sin(az), math.cos(az), 0.0], dtype=np.float32)
    up = np.cross(view_dir, right)
    up /= np.linalg.norm(up)

    # Backface cull
    facing = (normals @ view_dir) > 0.0
    vis_tris = tris[facing]
    vis_normals = normals[facing]

    # Project all vertices into camera space (x=right, y=up, z=depth toward camera)
    flat = vis_tris.reshape(-1, 3)
    cx = flat @ right
    cy = flat @ up
    cz = flat @ view_dir

    # Compute tight 2D framing from full STL bounding box so both views share scale
    all_pts = tris.reshape(-1, 3)
    all_x = all_pts @ right
    all_y = all_pts @ up
    x_min, x_max = float(all_x.min()), float(all_x.max())
    y_min, y_max = float(all_y.min()), float(all_y.max())
    span = max(x_max - x_min, y_max - y_min) * 1.18
    mid_x = 0.5 * (x_min + x_max)
    mid_y = 0.5 * (y_min + y_max)
    scale = min(img_w, img_h) / max(span, 1e-6)

    px = ((cx - mid_x) * scale + img_w * 0.5).reshape(-1, 3)
    py = ((mid_y - cy) * scale + img_h * 0.5).reshape(-1, 3)
    pz = cz.reshape(-1, 3)

    # Key + fill lighting in world space anchored to camera
    key_dir = view_dir * 0.68 + right * 0.35 + up * 0.64
    key_dir /= np.linalg.norm(key_dir)
    fill_dir = view_dir * 0.5 - right * 0.5 + up * 0.3
    fill_dir /= np.linalg.norm(fill_dir)
    diff = np.maximum(vis_normals @ key_dir, 0.0) * 0.68 + np.maximum(vis_normals @ fill_dir, 0.0) * 0.22
    intensity = np.clip(0.28 + diff, 0.22, 1.0)
    tri_rgb = np.stack(
        [
            np.clip(base_rgb[0] * intensity, 0.0, 1.0),
            np.clip(base_rgb[1] * intensity, 0.0, 1.0),
            np.clip(base_rgb[2] * intensity, 0.0, 1.0),
        ],
        axis=1,
    ).astype(np.float32)

    bg = np.array([248 / 255.0, 250 / 255.0, 252 / 255.0], dtype=np.float32)
    img = np.broadcast_to(bg, (img_h, img_w, 3)).copy()
    zbuf = np.full((img_h, img_w), -1e9, dtype=np.float32)

    # Triangle bounding boxes
    x0 = np.clip(np.floor(px.min(axis=1)).astype(np.int32), 0, img_w - 1)
    x1 = np.clip(np.ceil(px.max(axis=1)).astype(np.int32), 0, img_w - 1)
    y0 = np.clip(np.floor(py.min(axis=1)).astype(np.int32), 0, img_h - 1)
    y1 = np.clip(np.ceil(py.max(axis=1)).astype(np.int32), 0, img_h - 1)

    ax_, bx_, cx_ = px[:, 0], px[:, 1], px[:, 2]
    ay_, by_, cy_ = py[:, 0], py[:, 1], py[:, 2]
    az_, bz_, cz_ = pz[:, 0], pz[:, 1], pz[:, 2]
    area = (bx_ - ax_) * (cy_ - ay_) - (by_ - ay_) * (cx_ - ax_)

    for i in range(len(vis_tris)):
        ar = area[i]
        if abs(ar) < 1e-4:
            continue
        ix0, ix1 = int(x0[i]), int(x1[i])
        iy0, iy1 = int(y0[i]), int(y1[i])
        if ix1 < ix0 or iy1 < iy0:
            continue
        xs = np.arange(ix0, ix1 + 1, dtype=np.float32) + 0.5
        ys = np.arange(iy0, iy1 + 1, dtype=np.float32) + 0.5
        gx, gy = np.meshgrid(xs, ys)
        w0 = ((bx_[i] - gx) * (cy_[i] - gy) - (by_[i] - gy) * (cx_[i] - gx)) / ar
        w1 = ((cx_[i] - gx) * (ay_[i] - gy) - (cy_[i] - gy) * (ax_[i] - gx)) / ar
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if not np.any(inside):
            continue
        zz = w0 * az_[i] + w1 * bz_[i] + w2 * cz_[i]
        sub_z = zbuf[iy0 : iy1 + 1, ix0 : ix1 + 1]
        hit = inside & (zz > sub_z)
        if np.any(hit):
            sub_z[hit] = zz[hit]
            img[iy0 : iy1 + 1, ix0 : ix1 + 1][hit] = tri_rgb[i]

    # Subtle edge darkening from z-buffer depth discontinuities for CAD crispness
    fg = zbuf > -1e8
    dz = np.zeros_like(zbuf)
    dz[1:-1, 1:-1] = np.maximum(
        np.abs(zbuf[1:-1, 1:-1] - zbuf[:-2, 1:-1]),
        np.abs(zbuf[1:-1, 1:-1] - zbuf[1:-1, :-2]),
    )
    edge = fg & (dz > 2.2)
    img[edge] *= 0.65
    return img


def render_stl_preview(
    stl_path: str,
    out_png: str,
    title: str,
    subtitle: str,
    callouts: list[str],
    base_rgb: Tuple[float, float, float] = (0.24, 0.54, 0.78),
    views: Tuple[Tuple[float, float, str], Tuple[float, float, str]] = (
        (22.0, -58.0, "Front / Isometric View"),
        (18.0, 125.0, "Rear / Mounting View"),
    ),
) -> None:
    """Render dual-angle z-buffered STL preview PNG with dimensions & callouts."""
    tris = _read_stl_triangles(stl_path)
    v0, v1, v2 = tris[:, 0], tris[:, 1], tris[:, 2]
    normals = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, np.maximum(norms, 1e-8))

    mins = tris.reshape(-1, 3).min(axis=0)
    maxs = tris.reshape(-1, 3).max(axis=0)
    dims = maxs - mins

    fig, axes = plt.subplots(1, 2, figsize=(12.0, 6.4), dpi=160, facecolor="#F8FAFC")
    fig.suptitle(title, fontsize=14.5, fontweight="bold", color="#0F172A", y=0.965)
    fig.text(0.5, 0.905, subtitle, ha="center", fontsize=10.0, color="#334155")

    for ax, (elev, azim, view_label) in zip(axes, views):
        img = _rasterize_view(tris, normals, elev, azim, base_rgb=base_rgb)
        ax.imshow(img, interpolation="bilinear")
        ax.set_title(view_label, fontsize=11.0, fontweight="bold", color="#1E293B", pad=6)
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_edgecolor("#CBD5E1")
            spine.set_linewidth(1.0)
        ax.set_xlabel(
            f"Bounding envelope: {dims[0]:.1f} x {dims[1]:.1f} x {dims[2]:.1f} mm",
            fontsize=8.8,
            color="#475569",
            labelpad=5,
        )

    callout_text = "  |  ".join(callouts)
    fig.text(
        0.5,
        0.032,
        callout_text,
        ha="center",
        fontsize=9.5,
        color="#0F172A",
        bbox=dict(boxstyle="round,pad=0.45", facecolor="#E2E8F0", edgecolor="#94A3B8"),
    )
    plt.subplots_adjust(left=0.03, right=0.97, top=0.83, bottom=0.12, wspace=0.06)
    fig.savefig(out_png, dpi=160, facecolor="#F8FAFC")
    plt.close(fig)


def main() -> None:
    cfg = load_measurements()
    fab = cfg["fabrication"]
    wh_enc = cfg["wall_head"]["enclosure"]
    bu_enc = cfg["base_unit"]["enclosure"]
    ls = cfg["lidar_stand"]

    print("Building SAHAY Stage 3 PETG CadQuery models...")
    head_solid, bracket_solid = build_wall_head(cfg)
    head_assy = head_solid.union(bracket_solid)
    base_solid = build_base_unit(cfg)
    lidar_solid = build_lidar_stand(cfg)

    head_step = os.path.join(HERE, "sahay_head.step")
    base_step = os.path.join(HERE, "sahay_base.step")
    lidar_step = os.path.join(HERE, "sahay_lidar_stand.step")
    head_stl = os.path.join(HERE, "sahay_head.stl")
    base_stl = os.path.join(HERE, "sahay_base.stl")

    cq.exporters.export(head_assy, head_step)
    cq.exporters.export(base_solid, base_step)
    cq.exporters.export(lidar_solid, lidar_step)
    cq.exporters.export(head_assy, head_stl)
    cq.exporters.export(base_solid, base_stl)

    head_png = os.path.join(HERE, "preview_head.png")
    base_png = os.path.join(HERE, "preview_base.png")

    render_stl_preview(
        head_stl,
        head_png,
        title="SAHAY Wall Sensor Head — Measured PETG CAD (VK26-AU-HCI-0095)",
        subtitle=(
            f"PETG {fab['wall_thickness_mm']} mm wall | +{fab['component_clearance_mm']} mm part clr | "
            f"+{fab['screw_hole_clearance_mm']} mm hole clr | {wh_enc['outer_width_mm']}x"
            f"{wh_enc['outer_height_mm']}x{wh_enc['outer_depth_mm']} mm pod"
        ),
        callouts=[
            f"28.4 mm Unobstructed Cam Aperture",
            f"37.4 mm OD WS2812B Ring Bezel",
            f"4.4 mm Mic Port",
            f"0-30 deg Slotted Wall Bracket",
            f"Rear Cable Exit",
        ],
        base_rgb=(0.24, 0.56, 0.80),
        views=(
            (18.0, -55.0, "Front-Right View (Lens + LED Ring + Mic)"),
            (16.0, 128.0, "Rear-Left View (0-30 deg Slotted Bracket)"),
        ),
    )

    render_stl_preview(
        base_stl,
        base_png,
        title="SAHAY Base Unit Console — Measured PETG CAD (VK26-AU-HCI-0095)",
        subtitle=(
            f"PETG {fab['wall_thickness_mm']} mm wall | {bu_enc['outer_width_mm']}x"
            f"{bu_enc['outer_depth_mm']}x{bu_enc['outer_height_mm']} mm | "
            f"Jetson 100x79 mm + ESP32 54.4x27.9 mm"
        ),
        callouts=[
            "Top/Bottom Jetson Fan Vents",
            "28.4 mm Top STOP Button",
            "40 mm Front Speaker Grille",
            "6.4 mm IR Window",
            "Isolated Opposite-End BME280 Vent",
        ],
        base_rgb=(0.30, 0.54, 0.76),
        views=(
            (28.0, -52.0, "Front-Top View (Speaker, IR, Top STOP & Jetson Vents)"),
            (24.0, 132.0, "Rear-End View (Cable Slots & Isolated BME280 Vent)"),
        ),
    )

    print(
        f"Exported STEP/STL/PNG in {HERE} | LiDAR stand target scan height: "
        f"{ls['target_scan_height_mm']} mm"
    )


if __name__ == "__main__":
    main()
