"""Wall head and tilt bracket.

Head frame: x to the viewer's right, y into the wall (front face at y=0),
z up, origin at the middle of the front face.
"""

from __future__ import annotations

import math

from common import (arc_slot_x, box, cut, cyl, fuse, prism_x, rbox, tube, V)


def _dims(p):
    h, fab = p.head_design, p.fabrication
    W2, H2, D = h.width / 2, h.height / 2, h.depth
    t, c = fab.wall, fab.clearance
    return h, W2, H2, D, t, c


def _screws(p):
    sx, sz = p.head_design.screw_xz
    return [(x, z) for x in (-sx, sx) for z in (-sz, sz)]


def shell(p):
    h, W2, H2, D, t, c = _dims(p)
    hw, bd = p.hardware, p.bracket_design
    outer = rbox(-W2, W2, 0, D, -H2, H2, h.corner_r, "Y")
    outer = _fillet_back(outer, D, h.back_edge_r)
    cavity = rbox(-W2 + t, W2 - t, -1, D - t, -H2 + t, H2 - t, h.corner_r - t, "Y")
    cavity = _fillet_back(cavity, D - t, h.back_edge_r - t)
    body = outer.cut(cavity)

    # posts from the back wall to meet the faceplate posts
    y_meet = t + 11.6
    adds, subs = [], []
    for x, z in _screws(p):
        adds.append(cyl(8.0, D - t - y_meet + 0.6, (x, y_meet, z), "Y"))
        subs.append(cyl(hw.m3_clear_d, D, (x, y_meet - 1, z), "Y"))
        subs.append(cyl(hw.m3_head_d, D, (x, y_meet + 3.0, z), "Y"))

    # tilt tongue on the back
    py, pz = D + bd.pivot_behind_head, bd.pivot_z
    tw = bd.tongue_w / 2
    lock_z = pz - bd.lock_radius
    tongue = fuse(box(-tw, tw, D - t / 2, py, lock_z - 4.5, pz + 4.5),
                  cyl(9.0, bd.tongue_w, (-tw, py, pz), "X"),
                  cyl(9.0, bd.tongue_w, (-tw, py, lock_z), "X"))
    adds.append(tongue)
    body = fuse(body, *adds)
    for z in (pz, lock_z):
        subs.append(cyl(hw.m3_clear_d, bd.tongue_w + 2, (-tw - 1, py, z), "X"))

    # cable exit, low on the back
    cw, ch = h.cable_slot_wh
    cz = h.cable_slot_z
    subs.append(rbox(-cw / 2, cw / 2, D - 14, D + 5, cz - ch / 2, cz + ch / 2, 3.0, "Y"))

    # vent slots in the top and bottom walls
    n = h.vent_count
    for i in range(n):
        x = (i - (n - 1) / 2) * 6.0
        y0 = 17.0
        for z0, z1 in ((H2 - 8, H2 + 1), (-H2 - 1, -H2 + 8)):
            subs.append(rbox(x - h.vent_w / 2, x + h.vent_w / 2, y0, y0 + h.vent_len,
                             z0, z1, h.vent_w / 2 - 0.01, "Z"))
    return cut(body, *subs)


def _fillet_back(shape, y_back, r):
    import cadquery as cq
    wp = cq.Workplane().add(shape)
    return wp.faces(">Y").edges().fillet(r).val()


def faceplate(p):
    h, W2, H2, D, t, c = _dims(p)
    hw, cam, mic, spk, ring = p.hardware, p.camera, p.microphone, p.speaker, p.light_ring
    fw, fh = W2 - t - c, H2 - t - c
    plate = rbox(-fw, fw, 0, t, -fh, fh, h.corner_r - t - c, "Y")
    import cadquery as cq
    plate = cq.Workplane().add(plate).faces("<Y").edges().chamfer(0.6).val()
    adds, subs = [], []
    cz = h.camera_z

    # screw posts with heat-set inserts
    for x, z in _screws(p):
        adds.append(cyl(8.0, 11.6, (x, t, z), "Y"))
        subs.append(cyl(hw.m3_insert_hole_d, hw.m3_insert_depth,
                        (x, t + 11.6 - hw.m3_insert_depth, z), "Y"))

    # camera board posts
    pcb_front = h.lens_recess + cam.lens_protrusion
    half = cam.hole_pitch / 2
    for x in (-half, half):
        for z in (cz - half, cz + half):
            adds.append(cyl(5.0, pcb_front - t, (x, t, z), "Y"))
            subs.append(cyl(hw.m2_pilot_d, 8.0, (x, pcb_front - 8.0, z), "Y"))

    # LED ring locating collar
    adds.append(tube(ring.outer_d + c + 2.4, ring.outer_d + c, 2.0, (0, t, cz), "Y"))
    # speaker collar
    sd = spk.driver_d + c
    adds.append(tube(sd + 4.8, sd, 6.0, (0, t, h.speaker_z), "Y"))
    # microphone pocket (open at the top for the cable)
    mx, my, mz = mic.body_xyz
    mh = box(-mx / 2 - c - 1.6, mx / 2 + c + 1.6, t, t + 8,
             h.mic_z - mz / 2 - c - 1.6, h.mic_z + mz / 2)
    mh = mh.cut(box(-mx / 2 - c, mx / 2 + c, t, t + 9, h.mic_z - mz / 2 - c, h.mic_z + mz))
    adds.append(mh)
    plate = fuse(plate, *adds)

    # lens opening
    subs.append(cyl(cam.lens_barrel_d + 2 * c + 1.0, 30, (0, -5, cz), "Y"))
    # light-ring channel: front pocket plus three through arcs for a future ring
    ri, ro = h.channel_inner_r, h.channel_outer_r
    subs.append(tube(2 * ro, 2 * ri, h.channel_depth, (0, 0, cz), "Y"))
    arcs = tube(2 * (ro - 0.6), 2 * (ri + 0.6), t + 1, (0, -0.5, cz), "Y")
    bridges = []
    for a in (90, 210, 330):
        br = box(0, ro + 1, -1, t + 1, -h.channel_bridge_w / 2, h.channel_bridge_w / 2)
        bridges.append(br.rotate(V(0, 0, 0), V(0, 1, 0), -a).translate(V(0, 0, cz)))
    subs.append(arcs.cut(*bridges))
    # IR windows for the camera's own night-vision LEDs
    iw, ih = cam.ir_window_wh
    for x in (-cam.ir_window_x, cam.ir_window_x):
        subs.append(rbox(x - iw / 2, x + iw / 2, -2, t + 2, cz - ih / 2, cz + ih / 2,
                         iw / 2 - 0.5, "Y"))
    # microphone holes
    for i in range(mic.port_count):
        x = (i - (mic.port_count - 1) / 2) * 4.0
        subs.append(cyl(mic.port_d, t + 4, (x, -2, h.mic_z), "Y"))
    # speaker grille
    pitch, R = h.grille_pitch, h.grille_r
    rows = int(R / (pitch * math.sqrt(3) / 2)) + 1
    for j in range(-rows, rows + 1):
        z = j * pitch * math.sqrt(3) / 2
        for i in range(-int(R / pitch) - 1, int(R / pitch) + 2):
            x = i * pitch + (pitch / 2 if j % 2 else 0)
            if math.hypot(x, z) <= R - h.grille_hole_d / 2:
                subs.append(cyl(h.grille_hole_d, t + 4, (x, -2, h.speaker_z + z), "Y"))
    return cut(plate, *subs)


def diffuser(p):
    """Printed insert for the light-ring channel (translucent filament)."""
    h = p.head_design
    return tube(2 * (h.channel_outer_r - 0.2), 2 * (h.channel_inner_r + 0.2),
                h.channel_depth, (0, 0, h.camera_z), "Y")


def pivot(p):
    return (p.head_design.depth + p.bracket_design.pivot_behind_head,
            p.bracket_design.pivot_z)


def bracket(p):
    bd, hw = p.bracket_design, p.hardware
    py, pz = pivot(p)
    face = py + bd.pivot_to_plate
    pw = bd.plate_w / 2
    z0, z1 = (pz + z for z in bd.plate_z)
    plate = rbox(-pw, pw, face, face + bd.plate_t, z0, z1, 8.0, "Y")
    inner = bd.tongue_w / 2 + bd.ear_gap_clearance
    pts = [(py + dy, pz + dz) for dy, dz in
           [(16.5, 8), (-2, 6), (-6, 0), (-5, -6), (-5, -20), (-3, -25),
            (2, -27), (16.5, -29)]]
    ears = [prism_x(pts, inner, inner + bd.ear_t),
            prism_x(pts, -inner - bd.ear_t, -inner)]
    body = fuse(plate, *ears)
    x = inner + bd.ear_t + 1
    subs = [cyl(hw.m3_clear_d, 2 * x, (-x, py, pz), "X"),
            arc_slot_x((py, pz), bd.lock_radius, p.layout.tilt_min_deg,
                       p.layout.tilt_max_deg, hw.m3_clear_d, -x, x)]
    for dz in (-bd.wall_screw_pitch / 2, bd.wall_screw_pitch / 2):
        z = pz + bd.wall_screw_mid_z + dz
        subs.append(cyl(hw.m4_clear_d, bd.plate_t + 2, (0, face - 1, z), "Y"))
        subs.append(cyl(hw.m4_head_d, 2.4, (0, face - 0.01, z), "Y"))
    return cut(body, *subs)


def tilted(p, shape, deg):
    """Rotate a head-frame shape about the pivot; positive tilts the lens down."""
    py, pz = pivot(p)
    return shape.rotate(V(0, py, pz), V(1, py, pz), deg)


def components(p):
    """Envelopes of bought parts, in the head frame."""
    h, W2, H2, D, t, c = _dims(p)
    cam, mic, spk = p.camera, p.microphone, p.speaker
    cz = h.camera_z
    front = h.lens_recess + cam.lens_protrusion
    bw, bh = cam.board_w / 2, cam.board_h / 2
    pcb = box(-bw, bw, front, front + cam.pcb_t, cz - bh, cz + bh)
    half = cam.hole_pitch / 2
    pcb = pcb.cut(*[cyl(cam.screw_d, 6, (x, front - 2, z), "Y")
                    for x in (-half, half) for z in (cz - half, cz + half)])
    side = cam.ir_boards_width_total / 2
    ir = [box(x0, x1, front, front + cam.pcb_t, cz - cam.ir_board_h / 2, cz + cam.ir_board_h / 2)
          for x0, x1 in ((-side, -bw), (bw, side))]
    leds = [cyl(5.0, 6.0, (x, front - 6.0, cz + dz), "Y")
            for x in (-cam.ir_window_x, cam.ir_window_x) for dz in (-4.0, 4.0)]
    lens = cyl(cam.lens_barrel_d, cam.lens_protrusion, (0, h.lens_recess, cz), "Y")
    glass = cyl(cam.lens_barrel_d * 0.55, 0.4, (0, h.lens_recess - 0.3, cz), "Y")
    rear = box(-bw + 5, bw - 5, front + cam.pcb_t, front + cam.pcb_t + cam.rear_depth,
               cz - bh + 5, cz + bh - 5)
    mx, my, mz = mic.body_xyz
    m = box(-mx / 2, mx / 2, t, t + my, h.mic_z - mz / 2, h.mic_z + mz / 2)
    sp = fuse(cyl(spk.driver_d, 6.0, (0, t, h.speaker_z), "Y"),
              cyl(spk.driver_d * 0.6, spk.driver_depth - 6.0, (0, t + 6.0, h.speaker_z), "Y"))
    return [("camera_board", fuse(pcb, *ir), "pcb"),
            ("camera_rear", rear, "chip"),
            ("camera_ir_leds", leds[0].fuse(*leds[1:]), "chip"),
            ("camera_lens", lens, "black"),
            ("camera_glass", glass, "glass"),
            ("microphone", m, "chip"),
            ("speaker", sp, "metal")]
