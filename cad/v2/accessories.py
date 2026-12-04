"""Wall raceway clip and the optional STOP pad.

STOP pad frame: front face at y=0, y into the wall, origin at the face centre.
"""

from __future__ import annotations

import cadquery as cq

from common import box, cut, cyl, fuse, rbox


def clip(p):
    """Snap-in cable clip. y=0 front lips, back plate against the wall, extruded along z."""
    cd, hw = p.clip_design, p.hardware
    t = p.fabrication.wall
    wi, dp, ln = cd.inner_w / 2, cd.inner_depth, cd.length
    wo = wi + t
    back_y = t + dp
    body = rbox(-wo, wo, 0, back_y + t, 0, ln, 2.0, "Z")
    body = body.cut(box(-wi, wi, t, back_y, -1, ln + 1),
                    box(-wi + cd.lip, wi - cd.lip, -1, t + 0.1, -1, ln + 1))
    return cut(body, cyl(hw.m3_clear_d, t + 2, (0, back_y - 1, ln / 2), "Y"),
               cyl(hw.m3_head_d, 1.4, (0, back_y - 0.01, ln / 2), "Y"))


def _stop_outline(p, inset, y0, y1):
    s = p.stop_design
    h = s.size / 2 - inset
    return rbox(-h, h, y0, y1, -h, h, s.corner_r - inset, "Y")


def stop_cup(p):
    s, b, hw = p.stop_design, p.stop_button, p.hardware
    t, c = p.fabrication.wall, p.fabrication.clearance
    h = s.size / 2
    outer = _stop_outline(p, 0, 0, s.depth)
    outer = cq.Workplane().add(outer).faces("<Y").edges().fillet(4.0).val()
    body = outer.cut(_stop_outline(p, t, t, s.depth + 1))
    # recessed ring around the button so it can be found by touch
    ring = cyl(b.bezel_d + 8, 1.2, (0, -0.01, 0), "Y").cut(
        cyl(b.bezel_d + 2, 1.3, (0, -0.02, 0), "Y"))
    subs = [ring,
            cyl(b.panel_hole_d + c, 10, (0, -3, 0), "Y"),
            box(-12 - c, 12 + c, s.depth - 6, s.depth - 3.6, h - t - 0.1, h - 1.0),  # hook slot
            cyl(hw.m3_clear_d, 8, (0, s.depth - 8, -h - 2), "Z"),
            cyl(hw.m3_head_d, 3.0, (0, s.depth - 8, -h - 1.8), "Z"),
            box(8, 16, s.depth - 12, s.depth + 1, -h - 1, -h + t + 1)]  # cable exit notch
    return cut(body, *subs)


def stop_back(p):
    s, hw = p.stop_design, p.hardware
    t, c = p.fabrication.wall, p.fabrication.clearance
    h = s.size / 2
    y0, y1 = s.depth - t, s.depth
    plate = _stop_outline(p, t + c, y0, y1)
    arm = box(-12, 12, s.depth - 6 + c, y0 + 0.1, h - t - c - 2.0, h - t - c)
    tooth = box(-12, 12, s.depth - 6 + c, s.depth - 3.6 - c, h - t - c - 0.1, h - 1.2)
    block = box(-6, 6, s.depth - 13, y0 + 0.1, -h + t + c, -h + t + c + 8)
    plate = fuse(plate, arm, tooth, block)
    subs = [cyl(hw.m3_insert_hole_d, hw.m3_insert_depth + 0.5, (0, s.depth - 8, -h + t), "Z"),
            rbox(-8, 8, y0 - 1, y1 + 1, -16, -4, 3.0, "Y")]
    for x in (-s.wall_screw_x, s.wall_screw_x):
        subs.append(cyl(hw.m4_clear_d, t + 4, (x, y0 - 2, 0), "Y"))
    return cut(plate, *subs)


def stop_components(p):
    b, s = p.stop_button, p.stop_design
    t = p.fabrication.wall
    bezel = cyl(b.bezel_d, 3.0, (0, -3.0, 0), "Y")
    cap = cyl(b.panel_hole_d * 0.82, 4.0, (0, -7.0, 0), "Y")
    body = cyl(b.panel_hole_d - 0.2, b.depth_behind_panel, (0, 0, 0), "Y")
    return [("stop_button_body", body, "chip"), ("stop_bezel", bezel, "metal"),
            ("stop_cap", cap, "red")]
