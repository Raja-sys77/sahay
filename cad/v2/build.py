#!/usr/bin/env python3
"""Regenerate everything in cad/v2/out from measurements.yaml.

    python3 cad/v2/build.py                 # STEP, STL, fit check, renders
    python3 cad/v2/build.py --no-render
    python3 cad/v2/build.py --set printer.bed_x=180 --set printer.bed_y=180

Rendering uses offscreen VTK and needs an X display (DISPLAY set).
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import cadquery as cq  # noqa: E402
import yaml  # noqa: E402

import fitcheck  # noqa: E402
from assembly import COLOURS, clip_item, head_group, pod_group, stop_group  # noqa: E402
from common import V, Params, box  # noqa: E402


def to_bed(item):
    """Rotate into print orientation and sit on z=0, centred in x/y."""
    s = item.shape
    if item.print_rot:
        axis, deg = item.print_rot
        end = {"X": V(1, 0, 0), "Y": V(0, 1, 0), "Z": V(0, 0, 1)}[axis]
        s = s.rotate(V(0, 0, 0), end, deg)
    bb = s.BoundingBox()
    return s.translate(V(-bb.center.x, -bb.center.y, -bb.zmin))


def split_for_bed(shape, limits):
    """Cut a part into pieces that fit limits=(x, y, z); returns a list."""
    bb = shape.BoundingBox()
    size = (bb.xlen, bb.ylen, bb.zlen)
    fits = size[2] <= limits[2] and (
        (size[0] <= limits[0] and size[1] <= limits[1])
        or (size[1] <= limits[0] and size[0] <= limits[1]))
    if fits:
        return [shape]
    over = [size[0] / limits[0], size[1] / limits[1], size[2] / limits[2]]
    ax = over.index(max(over))
    lo = [bb.xmin, bb.ymin, bb.zmin]
    hi = [bb.xmax, bb.ymax, bb.zmax]
    mid = (lo[ax] + hi[ax]) / 2
    pieces = []
    for a, b in ((lo[ax] - 1, mid), (mid, hi[ax] + 1)):
        l, h = [v - 1 for v in lo], [v + 1 for v in hi]
        l[ax], h[ax] = a, b
        part = shape.intersect(box(l[0], h[0], l[1], h[1], l[2], h[2]))
        for solid in part.Solids():
            sb = solid.BoundingBox()
            pieces += split_for_bed(
                solid.translate(V(-sb.center.x, -sb.center.y, -sb.zmin)), limits)
    return pieces


def printed_items(p):
    items = [i for g in (head_group(p, 0.0), pod_group(p), stop_group(p)) for i in g if i.printed]
    return items + [clip_item(p)]


def export_parts(p, out):
    step_dir, stl_dir = os.path.join(out, "step"), os.path.join(out, "stl")
    for d in (step_dir, stl_dir):
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
    pr = p.printer
    limits = (pr.bed_x - pr.bed_margin, pr.bed_y - pr.bed_margin, pr.bed_z - pr.bed_margin)
    info = []
    for item in printed_items(p):
        cq.exporters.export(item.shape, os.path.join(step_dir, item.name + ".step"))
        pieces = split_for_bed(to_bed(item), limits)
        for n, piece in enumerate(pieces, 1):
            name = item.name if len(pieces) == 1 else f"{item.name}_part{n}"
            path = os.path.join(stl_dir, name + ".stl")
            piece.exportStl(path, tolerance=0.03, angularTolerance=0.15)
            bb = piece.BoundingBox()
            tris, open_edges = fitcheck.stl_open_edges(path)
            info.append({"name": name, "solids": len(piece.Solids()), "valid": piece.isValid(),
                         "size": (bb.xlen, bb.ylen, bb.zlen), "tris": tris, "open": open_edges,
                         "fits": split_for_bed(piece, limits)[0] is piece})
    # component envelopes as STEP too, so the assembly can be opened part by part
    for group, items in (("head", head_group(p)), ("pod", pod_group(p)), ("stop", stop_group(p))):
        asm = cq.Assembly(name=f"sahay_{group}")
        for i in items:
            asm.add(cq.Workplane().add(i.shape), name=i.name, color=cq.Color(*COLOURS[i.colour]))
        asm.export(os.path.join(step_dir, f"assembly_{group}.step"))
    # one file with everything, laid out side by side
    full = cq.Assembly(name="sahay_cad_v2")
    for items, dx in ((head_group(p), -190), (pod_group(p), 0), (stop_group(p), 160)):
        dz = 100 if dx else 0
        for i in items:
            full.add(cq.Workplane().add(i.shape.translate(V(dx, 0, dz))), name=i.name,
                     color=cq.Color(*COLOURS[i.colour]))
    full.export(os.path.join(step_dir, "assembly_all.step"))
    return info


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--set", action="append", default=[], metavar="group.key=value")
    args = ap.parse_args(argv)
    over = {k: yaml.safe_load(v) for k, v in (s.split("=", 1) for s in args.set)}
    p = Params(overrides=over)
    os.makedirs(args.out, exist_ok=True)
    info = export_parts(p, args.out)
    ok, text = fitcheck.report(p, info)
    with open(os.path.join(args.out, "FIT_CHECK.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    print(text)
    if not args.no_render:
        import render
        for path in render.all_renders(p, os.path.join(args.out, "renders")):
            print("render:", path)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
