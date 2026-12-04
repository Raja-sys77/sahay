"""Shared parameter loading and CadQuery shape helpers for SAHAY CAD v2."""

from __future__ import annotations

import math
import os

import cadquery as cq
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE_TAGS = {"datasheet", "datasheet_scaled", "vendor_listing", "spec",
               "design", "assumed", "measured"}


class Group:
    def __init__(self, name, entries):
        self._name, self._e = name, entries

    def __getattr__(self, key):
        try:
            return self._e[key]["v"]
        except KeyError:
            raise AttributeError(f"{self._name}.{key} missing from measurements.yaml")


class Params:
    def __init__(self, path=os.path.join(HERE, "measurements.yaml"), overrides=None):
        with open(path, encoding="utf-8") as fh:
            self.raw = yaml.safe_load(fh)
        for key, value in (overrides or {}).items():
            g, k = key.split(".")
            self.raw[g][k]["v"] = value
        for g, entries in self.raw.items():
            if g == "sources":
                continue
            for k, e in entries.items():
                if e.get("src") not in SOURCE_TAGS:
                    raise ValueError(f"{g}.{k}: bad or missing src tag")
            setattr(self, g, Group(g, entries))

    def tagged(self, tag):
        return [f"{g}.{k}" for g, es in self.raw.items() if g != "sources"
                for k, e in es.items() if e["src"] == tag]


V = cq.Vector


def box(x0, x1, y0, y1, z0, z1):
    return cq.Solid.makeBox(x1 - x0, y1 - y0, z1 - z0, V(x0, y0, z0))


def rbox(x0, x1, y0, y1, z0, z1, r, axis="Z"):
    """Box with the four edges parallel to `axis` rounded."""
    s = box(x0, x1, y0, y1, z0, z1)
    if r <= 0:
        return s
    return cq.Workplane().add(s).edges(f"|{axis}").fillet(r).val()


_DIRS = {"X": V(1, 0, 0), "Y": V(0, 1, 0), "Z": V(0, 0, 1)}


def cyl(d, length, at, axis="Z"):
    return cq.Solid.makeCylinder(d / 2.0, length, V(*at), _DIRS[axis])


def tube(od, idia, length, at, axis="Z"):
    return cyl(od, length, at, axis).cut(cyl(idia, length, at, axis))


def fuse(first, *rest):
    out = first.fuse(*rest) if rest else first
    return out.clean()


def cut(shape, *tools):
    return shape.cut(*tools) if tools else shape


def prism_x(points_yz, x0, x1):
    """Polygon given in (y, z), extruded from x0 to x1."""
    pts = [V(x0, y, z) for y, z in points_yz]
    wire = cq.Wire.makePolygon(pts, close=True)
    return cq.Solid.extrudeLinear(cq.Face.makeFromWires(wire), V(x1 - x0, 0, 0))


def arc_slot_x(centre_yz, radius, a0, a1, width, x0, x1, steps=12):
    """Arc slot (axis X). Angle a is measured so that point = centre +
    (radius*sin a, -radius*cos a) in (y, z): a=0 straight below the centre."""
    cy, cz = centre_yz
    holes = []
    for i in range(steps + 1):
        a = math.radians(a0 + (a1 - a0) * i / steps)
        holes.append(cyl(width, x1 - x0,
                         (x0, cy + radius * math.sin(a), cz - radius * math.cos(a)), "X"))
    return fuse(*holes)


def volume(shape):
    return sum(s.Volume() for s in shape.Solids())
