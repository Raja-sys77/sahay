"""Floor pod: Jetson Orin Nano Developer Kit carrier plus a 2D LiDAR (model TBD; envelope sized from the RPLIDAR A1M8 datasheet until the real unit is measured).

Pod frame: x to the right seen from the front, y toward the rear (cables),
z up from the floor.
"""

from __future__ import annotations

import cadquery as cq

from common import V, box, cut, cyl, fuse, rbox, tube


class Layout:
    """Derived heights and placements."""

    def __init__(self, p):
        d, j, li = p.pod_design, p.jetson, p.lidar
        self.floor = p.hardware.rubber_foot_h
        self.plate_top = self.floor + d.base_plate_t
        self.pcb_bottom = self.plate_top + d.standoff_h
        self.pcb_top = self.pcb_bottom + j.board_t
        # PCB I/O edge sits just inside the rear wall
        self.io_y = d.rear_y - p.fabrication.wall - p.fabrication.clearance
        self.lidar_z0 = p.layout.lidar_scan_height - li.scan_plane_z
        self.deck_top = d.deck_z + d.deck_t
        flange = self.lidar_z0 + li.flange_bottom_z
        if abs(self.deck_top + d.lidar_standoff_h - flange) > 0.05:
            # keep the scan plane at the required height if anything changes
            self.deck_top = flange - d.lidar_standoff_h
        self.deck_z = self.deck_top - d.deck_t
        self.rim_top = (p.layout.lidar_scan_height - li.laser_band_h / 2
                        - d.rim_clear_below_band)

    def jet(self, p, cx, cy):
        """Carrier-frame (x, y) -> pod (x, y)."""
        return (p.jetson.board_x / 2 - cx, self.io_y - cy)

    def lid(self, p, lx, ly):
        """LiDAR-frame (x, y) -> pod (x, y); LiDAR +x points to the rear."""
        return (-ly, p.pod_design.lidar_axis_y + lx)


def _outline(half_w, front_y, rear_y, r, z):
    face = cq.Workplane("XY").center(0, (front_y + rear_y) / 2).rect(2 * half_w, rear_y - front_y)
    solid = face.extrude(1).edges("|Z").fillet(r).faces("<Z").wires().val()
    return solid.translate(V(0, 0, z))


def _section(p, z, inset):
    """Outline of the tapered pod at height z, inset from the outer face."""
    d, L = p.pod_design, Layout(p)
    k = (z - L.floor) / (L.deck_z - L.floor)
    hw = d.bottom_half_w + k * (d.top_half_w - d.bottom_half_w) - inset
    fy = d.bottom_front_y + k * (d.top_front_y - d.bottom_front_y) + inset
    return hw, fy, d.rear_y - inset, max(d.corner_r - inset, 1.0)


def _loft(p, z0, z1, inset):
    wires = [_outline(*_section(p, z, inset), z) for z in (z0, z1)]
    return cq.Solid.makeLoft(wires, True)


def shell(p):
    d, j, hw = p.pod_design, p.jetson, p.hardware
    t, c = p.fabrication.wall, p.fabrication.clearance
    L = Layout(p)
    outer = _loft(p, L.floor, L.deck_z, 0)
    inner = _loft(p, L.floor - 1, L.deck_z + 1, t)
    body = outer.cut(inner)

    adds, subs = [], []
    # lower bosses (screwed from under the base plate) and upper deck bosses
    for xy, z0, z1 in ([(q, L.plate_top, L.plate_top + 12) for q in d.base_screw_xy]
                       + [(q, L.deck_z - 12, L.deck_z) for q in d.deck_screw_xy]):
        x, y = xy
        sx = 1 if x > 0 else -1
        web = box(min(x, x + sx * 14), max(x, x + sx * 14), y - 3, y + 3, z0, z1)
        adds.append(fuse(cyl(9.0, z1 - z0, (x, y, z0)), web).intersect(outer))
        at = z0 if z0 < 50 else z1 - hw.m3_insert_depth
        subs.append(cyl(hw.m3_insert_hole_d, hw.m3_insert_depth, (x, y, at)))
    body = fuse(body, *adds)

    # rear I/O opening, open downward so the shell lowers over the board
    xs = [L.jet(p, cx, 0)[0] for span in j.ports.values() for cx in span]
    subs.append(box(min(xs) - 1.5, max(xs) + 1.5, d.rear_y - t - 3, d.rear_y + 2,
                    L.floor - 1, L.pcb_top + j.top_parts_max + 1.0))
    # loop-out hole for the LiDAR USB lead, with two tie holes under it
    cw, ch = d.cable_loop_wh
    x, z = d.cable_loop_xz
    subs.append(rbox(x - cw / 2, x + cw / 2, d.rear_y - t - 2, d.rear_y + 2,
                     z - ch / 2, z + ch / 2, ch / 2 - 0.5, "Y"))
    for dx in (-6, 6):
        subs.append(cyl(3.2, 8, (x + dx, d.rear_y - t - 3, z - ch), "Y"))

    # side vents: low = fan exhaust at heatsink height, high = fresh-air intake
    for z0, z1 in (d.low_vent_z, d.high_vent_z):
        for y in range(-30, 25, 9):
            subs.append(rbox(-90, 90, y, y + d.vent_w, z0, z1, d.vent_w / 2 - 0.01, "X"))
    # high intake on the rear face
    for i in range(-3, 4):
        x = i * 9.0
        subs.append(rbox(x - d.vent_w / 2, x + d.vent_w / 2, d.rear_y - t - 2, d.rear_y + 2,
                         d.high_vent_z[0], d.high_vent_z[1], d.vent_w / 2 - 0.01, "Y"))
    return cut(body, *subs)


def base_plate(p):
    d, j, hw = p.pod_design, p.jetson, p.hardware
    t, c = p.fabrication.wall, p.fabrication.clearance
    L = Layout(p)
    hww, fy, ry, r = _section(p, L.plate_top, t + c)
    plate = rbox(-hww, hww, fy, ry, L.floor, L.plate_top, r, "Z")
    adds, subs = [], []
    for cx, cy in j.hole_xy:
        x, y = L.jet(p, cx, cy)
        adds.append(cyl(6.0, d.standoff_h, (x, y, L.plate_top)))
        subs.append(cyl(j.screw_d - 0.4, d.standoff_h + 1, (x, y, L.plate_top - 0.5)))
    plate = fuse(plate, *adds)
    for x, y in d.base_screw_xy:
        subs.append(cyl(hw.m3_clear_d, d.base_plate_t + 2, (x, y, L.floor - 1)))
        subs.append(cyl(hw.m3_head_d, 1.8, (x, y, L.floor - 0.01)))
    # two tie-down slots beside the LiDAR USB adapter (cable ties)
    ax_, ay_, _ = p.lidar.usb_adapter_xyz
    for x in (-ax_ / 2 - 3.5, ax_ / 2 + 3.5):
        y = d.adapter_front_y + ay_ / 2
        subs.append(rbox(x - 1.5, x + 1.5, y - 5, y + 5, L.floor - 1, L.plate_top + 1, 1.4, "Z"))
    # floor vents under the carrier
    for i in range(-4, 5):
        x = i * 8.0
        subs.append(rbox(x - 1.5, x + 1.5, -20, 28, L.floor - 1, L.plate_top + 1, 1.49, "Z"))
    return cut(plate, *subs)


def deck(p):
    """Top deck carrying the LiDAR, with a protective rim below the scan band."""
    d, li, hw = p.pod_design, p.lidar, p.hardware
    t, c = p.fabrication.wall, p.fabrication.clearance
    L = Layout(p)
    hww, fy, ry, r = _section(p, p.pod_design.deck_z, 0)
    r = d.corner_r
    plate = rbox(-hww, hww, fy, ry, L.deck_z, L.deck_top, r, "Z")
    rim = rbox(-hww, hww, fy, ry, L.deck_top - 0.5, L.rim_top, r, "Z").cut(
        rbox(-hww + t, hww - t, fy + t, ry - t, L.deck_top - 1, L.rim_top + 1, r - t, "Z"))
    adds = [rim]
    holes = [L.lid(p, *q) for q in li.hole_xy]
    for x, y in holes:
        adds.append(cyl(7.0, d.lidar_standoff_h, (x, y, L.deck_top)))
    plate = fuse(plate, *adds)

    subs = []
    # opening for the core body and motor hanging under the LiDAR flange
    k = li.motor_hole_clearance
    ax, ay = L.lid(p, 0, 0)
    subs.append(cyl(66.0, 20, (ax, ay, L.deck_z - 5)))
    bx0, bx1 = li.under_body_x[0] - 0.6, li.under_body_x[1] + 1.0
    by = li.under_body_y + 0.6
    outline = [(bx0 + 10.3, by), (bx1, by), (bx1, -by), (bx0 + 10.3, -by),
               (bx0, -by + 12.3), (bx0, by - 12.3)]
    face = cq.Face.makeFromWires(cq.Wire.makePolygon(
        [V(*L.lid(p, x, y), L.deck_z - 5) for x, y in outline], close=True))
    subs.append(cq.Solid.extrudeLinear(face, V(0, 0, L.deck_top + 15 - L.deck_z)))
    mx, my = L.lid(p, li.motor_x, 0)
    subs.append(cyl(li.motor_d + 2 * k, 30, (mx, my, L.deck_z - 5)))
    for x, y in holes:
        subs.append(cyl(hw.m25_clear_d, 20, (x, y, L.deck_z - 5)))
        subs.append(cyl(hw.m25_head_d, 2.0, (x, y, L.deck_z - 0.01)))
    for x, y in d.deck_screw_xy:
        subs.append(cyl(hw.m3_clear_d, 20, (x, y, L.deck_z - 5)))
        subs.append(cyl(hw.m3_head_d, 20, (x, y, L.deck_top)))
    return cut(plate, *subs)


def lidar_model(p):
    """Envelope of the RPLIDAR A1M8 built from the datasheet dimensions."""
    li = p.lidar
    L = Layout(p)
    z0 = L.lidar_z0
    ax, ay = L.lid(p, 0, 0)
    mx, my = L.lid(p, li.motor_x, 0)

    def poly(pts, za, zb):
        v = [V(*L.lid(p, x, y), z0 + za) for x, y in pts]
        f = cq.Face.makeFromWires(cq.Wire.makePolygon(v, close=True))
        return cq.Solid.extrudeLinear(f, V(0, 0, zb - za))

    rear = -li.rear_x_from_axis
    front = li.footprint_x - li.rear_x_from_axis
    w = li.footprint_y / 2
    flange = poly([(rear + 3, -31), (rear, -14), (rear, 14), (rear + 3, 31), (-20, 33.5),
                   (15, w - 1), (45, 24), (58, 12), (front, 0), (58, -12), (45, -24),
                   (15, -w + 1), (-20, -33.5)], li.flange_bottom_z, li.flange_top_z)
    flange = flange.cut(*[cyl(li.screw_d, 20, (*L.lid(p, *q), z0 + li.flange_bottom_z - 5))
                          for q in li.hole_xy])
    bx0, bx1 = li.under_body_x
    by = li.under_body_y
    body = poly([(bx0 + 10, by), (bx1, by), (bx1, -by), (bx0 + 10, -by), (bx0, -by + 12),
                 (bx0, by - 12)], li.under_body_bottom_z, li.flange_bottom_z)
    motor = cyl(li.motor_d, li.flange_bottom_z, (mx, my, z0))
    conn = box(ax - 4, ax + 4, ay + 20, ay + 28, z0 + li.under_body_bottom_z - 4,
               z0 + li.under_body_bottom_z)
    belt = cyl(li.rotor_d + 1, li.pulley_top_z - li.flange_top_z,
               (ax, ay, z0 + li.flange_top_z))
    pulley = cyl(13.0, li.pulley_top_z - li.flange_top_z, (mx, my, z0 + li.flange_top_z))
    rotor = cyl(li.rotor_d, li.total_h - li.pulley_top_z, (ax, ay, z0 + li.pulley_top_z))
    sz = z0 + li.scan_plane_z
    holes = fuse(cyl(9.0, 12, (ax - 11, ay - li.rotor_d / 2 - 2, sz), "Y"),
                 cyl(6.0, 12, (ax + 12, ay - li.rotor_d / 2 - 2, sz), "Y"))
    skin = tube(li.rotor_d, li.rotor_d - 2.4, 20, (ax, ay, sz - 10))
    windows = holes.intersect(skin)
    cap = cyl(li.rotor_d * 0.43, 0.4, (ax, ay, z0 + li.total_h))
    return [("lidar_base", fuse(flange, body, motor, conn), "lidar_grey"),
            ("lidar_belt", fuse(belt, pulley), "black"),
            ("lidar_rotor", rotor.cut(windows), "lidar_black"),
            ("lidar_optics", windows.intersect(
                cyl(li.rotor_d - 0.8, 20, (ax, ay, sz - 10))), "glass"),
            ("lidar_cap", cap, "metal")]


def port_heights(j):
    """Connector heights above the PCB, read from NVIDIA Figure 4-1 side view."""
    h = dict(j.port_heights)
    h["usb_a_pair_1"] = h["usb_a_pair_2"] = j.top_parts_max
    return h


def jetson_model(p):
    """Carrier board with module heatsink, fan and I/O connectors."""
    j = p.jetson
    L = Layout(p)

    def jb(x0, x1, y0, y1, z0, z1):
        (xa, ya), (xb, yb) = L.jet(p, x0, y0), L.jet(p, x1, y1)
        return box(min(xa, xb), max(xa, xb), min(ya, yb), max(ya, yb), z0, z1)

    pcb = jb(0, j.board_x, 0, j.board_y, L.pcb_bottom, L.pcb_top)
    pcb = pcb.cut(*[cyl(j.hole_d, 8, (*L.jet(p, *q), L.pcb_bottom - 3)) for q in j.hole_xy])
    under = jb(12, 82, 24, 68, L.pcb_bottom - j.bottom_parts_max, L.pcb_bottom)
    hx0, hx1 = j.heatsink_x
    hy0, hy1 = j.heatsink_y
    top = L.pcb_top + j.heatsink_top_above_pcb
    sink = jb(hx0, hx1, hy0, hy1, L.pcb_top, top)
    fx, fy = L.jet(p, *j.fan_centre_xy)
    sink = sink.cut(cyl(j.fan_d, 9, (fx, fy, top - 8)))
    fan = cyl(j.fan_d * 0.55, 8, (fx, fy, top - 8))
    blades = [box(-0.6, 0.6, j.fan_d * 0.2, j.fan_d / 2 - 0.5, 0, 6)
              .rotate(V(0, 0, 0), V(0, 0, 1), a).translate(V(fx, fy, top - 7.5))
              for a in range(0, 360, 40)]
    fan = fuse(fan, *blades)
    heights = port_heights(j)
    ports = [jb(a, b, -j.port_overhang, 15, L.pcb_top, L.pcb_top + heights[n])
             for n, (a, b) in j.ports.items()]
    header = jb(j.board_x - 6, j.board_x - 1, 22, 73, L.pcb_top, L.pcb_top + 8.5)
    return [("jetson_pcb", pcb, "pcb"), ("jetson_underside", under, "chip"),
            ("jetson_heatsink", sink, "metal"), ("jetson_fan", fan, "black"),
            ("jetson_ports", ports[0].fuse(*ports[1:]), "metal"),
            ("jetson_header", header, "black")]


def components(p):
    d, hw, li = p.pod_design, p.hardware, p.lidar
    L = Layout(p)
    feet = [cyl(hw.rubber_foot_d, hw.rubber_foot_h, (x, y, 0))
            for x in (-45, 45) for y in (-48, 36)]
    ax, ay, az = li.usb_adapter_xyz
    y0 = p.pod_design.adapter_front_y
    adapter = box(-ax / 2, ax / 2, y0, y0 + ay, L.plate_top, L.plate_top + az)
    return jetson_model(p) + lidar_model(p) + [
        ("rubber_feet", feet[0].fuse(*feet[1:]), "black"),
        ("lidar_usb_adapter", adapter, "pcb")]
