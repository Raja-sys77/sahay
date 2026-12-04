"""Offscreen VTK renders made directly from the CAD solids, labelled with PIL."""

from __future__ import annotations

import math
import os
import tempfile

import vtk
from PIL import Image, ImageDraw, ImageFont

from assembly import COLOURS, clip_item, head_group, moved, pod_group, stop_group
from common import V

W, H = 2400, 1600
CAPTION = "Rendered from SAHAY CAD v2"
SUB = "Draft styling (concept image not yet matched). Bought parts are dimensional envelopes."


def _font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for d in ("/usr/share/fonts/truetype/dejavu/", ""):
        try:
            return ImageFont.truetype(d + name, size)
        except OSError:
            continue
    raise RuntimeError("DejaVu font not found")


def _polydata(shape):
    verts, tris = shape.tessellate(0.04, 0.12)
    pts, cells = vtk.vtkPoints(), vtk.vtkCellArray()
    for v in verts:
        pts.InsertNextPoint(v.x, v.y, v.z)
    for t in tris:
        cells.InsertNextCell(3, t)
    pd = vtk.vtkPolyData()
    pd.SetPoints(pts)
    pd.SetPolys(cells)
    clean = vtk.vtkCleanPolyData()
    clean.SetInputData(pd)
    clean.Update()
    return clean.GetOutput()


def _add(ren, shape, colour):
    pd = _polydata(shape)
    normals = vtk.vtkPolyDataNormals()
    normals.SetInputData(pd)
    normals.SetFeatureAngle(35)
    normals.SplittingOn()
    m = vtk.vtkPolyDataMapper()
    m.SetInputConnection(normals.GetOutputPort())
    a = vtk.vtkActor()
    a.SetMapper(m)
    pr = a.GetProperty()
    pr.SetColor(*COLOURS[colour])
    pr.SetAmbient(0.24)
    pr.SetDiffuse(0.76)
    glossy = colour in ("glass", "metal")
    pr.SetSpecular(0.6 if glossy else 0.12)
    pr.SetSpecularPower(40 if glossy else 18)
    ren.AddActor(a)
    edges = vtk.vtkFeatureEdges()
    edges.SetInputData(pd)
    edges.SetFeatureAngle(38)
    edges.ColoringOff()
    edges.NonManifoldEdgesOff()
    em = vtk.vtkPolyDataMapper()
    em.SetInputConnection(edges.GetOutputPort())
    e = vtk.vtkActor()
    e.SetMapper(em)
    e.GetProperty().SetColor(*((0.42, 0.43, 0.45) if sum(COLOURS[colour]) > 1.2 else (0.3, 0.31, 0.34)))
    e.GetProperty().SetLineWidth(1.4)
    e.GetProperty().LightingOff()
    ren.AddActor(e)


def render(placed, view, path, title, labels=(), legend=(), zoom=1.0, shift=0.0):
    """placed: [(shape, colour)]; view: (azimuth, elevation) with azimuth 0 =
    looking from the front (-y); labels: [(number, shape)]."""
    ren = vtk.vtkRenderer()
    ren.SetBackground(0.80, 0.82, 0.85)
    ren.SetBackground2(0.97, 0.975, 0.985)
    ren.GradientBackgroundOn()
    for shape, colour in placed:
        _add(ren, shape, colour)
    win = vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.SetMultiSamples(8)
    win.SetSize(W, H)
    win.AddRenderer(ren)
    bb = ren.ComputeVisiblePropBounds()
    c = [(bb[0] + bb[1]) / 2, (bb[2] + bb[3]) / 2, (bb[4] + bb[5]) / 2]
    az, el = (math.radians(v) for v in view)
    d = (math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el))
    cam = ren.GetActiveCamera()
    cam.ParallelProjectionOn()
    cam.SetFocalPoint(*c)
    cam.SetPosition(*(c[i] + 2000 * d[i] for i in range(3)))
    cam.SetViewUp(0, 0, 1)
    cam.OrthogonalizeViewUp()
    # fit the bounding box into the area left of the legend
    up = cam.GetViewUp()
    right = (math.cos(az), math.sin(az), 0.0)
    corners = [(bb[i], bb[2 + j], bb[4 + k]) for i in (0, 1) for j in (0, 1) for k in (0, 1)]
    us = [sum((p[i] - c[i]) * right[i] for i in range(3)) for p in corners]
    vs = [sum((p[i] - c[i]) * up[i] for i in range(3)) for p in corners]
    area_w = W - (760 if legend else 100)
    area_h = H - 300
    scale = max((max(us) - min(us)) / area_w, (max(vs) - min(vs)) / area_h) / zoom
    cam.SetParallelScale(scale * H / 2)
    du = (max(us) + min(us)) / 2 + (scale * 380 if legend else 0) + shift
    dv = (max(vs) + min(vs)) / 2
    f = [c[i] + du * right[i] + dv * up[i] for i in range(3)]
    cam.SetFocalPoint(*f)
    cam.SetPosition(*(f[i] + 2000 * d[i] for i in range(3)))
    ren.ResetCameraClippingRange()
    ren.RemoveAllLights()
    # lights follow the camera: key upper left, fill right, soft top
    for (r_, u_, t_), k in (((-0.6, 0.8, 0.7), 0.85), ((0.9, 0.1, 0.6), 0.45),
                            ((0.1, 1.0, -0.2), 0.30), ((0.0, 0.0, 1.0), 0.18)):
        pos = [r_ * right[i] + u_ * up[i] + t_ * d[i] for i in range(3)]
        light = vtk.vtkLight()
        light.SetLightTypeToSceneLight()
        light.SetPosition(*(f[i] + 1500 * pos[i] for i in range(3)))
        light.SetFocalPoint(*f)
        light.SetIntensity(k)
        ren.AddLight(light)
    win.Render()
    grab = vtk.vtkWindowToImageFilter()
    grab.SetInput(win)
    grab.ReadFrontBufferOff()
    grab.Update()
    wr = vtk.vtkPNGWriter()
    tmp = os.path.join(tempfile.gettempdir(), f"sahay_render_{os.getpid()}.png")
    wr.SetFileName(tmp)
    wr.SetInputConnection(grab.GetOutputPort())
    wr.Write()
    img = Image.open(tmp).convert("RGB")
    os.remove(tmp)

    def screen(pt):
        ren.SetWorldPoint(pt.x, pt.y, pt.z, 1.0)
        ren.WorldToDisplay()
        x, y, _ = ren.GetDisplayPoint()
        return x, H - y

    dr = ImageDraw.Draw(img)
    balloons = []
    for number, shape, nudge, offset in labels:
        ax, ay = screen(shape.BoundingBox().center + V(*offset))
        bx, by = ax + nudge[0], ay + nudge[1]
        balloons.append((number, ax, ay, bx, by))
    for _, ax, ay, bx, by in balloons:
        dr.line([ax, ay, bx, by], fill=(190, 40, 30), width=4)
        dr.ellipse([ax - 7, ay - 7, ax + 7, ay + 7], fill=(190, 40, 30))
    for number, _, _, bx, by in balloons:
        dr.ellipse([bx - 34, by - 34, bx + 34, by + 34], fill=(255, 255, 255),
                   outline=(190, 40, 30), width=5)
        dr.text((bx, by), str(number), font=_font(36, True), fill=(20, 20, 20), anchor="mm")
    if legend:
        x0, y0 = W - 700, 170
        dr.rounded_rectangle([x0, y0, W - 40, y0 + 40 + 62 * len(legend)], 18,
                             fill=(255, 255, 255), outline=(150, 153, 158), width=2)
        for i, (number, text) in enumerate(legend):
            y = y0 + 50 + 62 * i
            dr.text((x0 + 30, y), f"{number}.", font=_font(30, True), fill=(190, 40, 30), anchor="lm")
            dr.text((x0 + 95, y), text, font=_font(27), fill=(25, 25, 28), anchor="lm")
    dr.text((60, 50), title, font=_font(54, True), fill=(22, 24, 28))
    dr.text((60, H - 112), CAPTION, font=_font(42, True), fill=(22, 24, 28))
    dr.text((60, H - 58), SUB, font=_font(28), fill=(70, 72, 78))
    img.save(path, optimize=True)


def _exploded(items, keys):
    """keys: [(item name, label, balloon offset px[, anchor offset mm])]."""
    placed, by_name = [], {}
    for it in items:
        s = moved(it.shape, it.explode)
        by_name[it.name] = s
        placed.append((s, it.colour))
    labels = [(i + 1, by_name[k[0]], k[2], k[3] if len(k) > 3 else (0, 0, 0))
              for i, k in enumerate(keys)]
    legend = [(i + 1, k[1]) for i, k in enumerate(keys)]
    return placed, labels, legend


def all_renders(p, out):
    os.makedirs(out, exist_ok=True)
    made = []

    def go(name, *a, **k):
        path = os.path.join(out, name)
        render(*a[:2], path, *a[2:], **k)
        made.append(path)

    hg = head_group(p)
    go("01_head_assembled.png", [(i.shape, i.colour) for i in hg], (-32, 14),
       f"Wall head, {p.layout.tilt_default_deg:g} deg tilt")
    flat = head_group(p, 0.0)
    placed, labels, legend = _exploded(flat, [
        ("head_light_diffuser", "Light-ring diffuser (printed)", (-20, -190), (0, 0, 15)),
        ("head_faceplate", "Dark faceplate (printed)", (60, 230), (0, -12, -4)),
        ("camera_lens", "USB camera lens", (-30, -260)),
        ("camera_board", "Camera board + IR boards", (40, 270)),
        ("microphone", "USB microphone", (-150, -110)),
        ("speaker", "Speaker", (-120, 150)),
        ("head_shell", "Rounded rear shell (printed)", (30, -330)),
        ("head_wall_bracket", "Tilt wall bracket (printed)", (110, 220)),
    ])
    go("02_head_exploded.png", placed, (-62, 14), "Wall head, exploded", labels=labels,
       legend=legend, zoom=0.92)
    pg = pod_group(p)
    go("03_pod_assembled.png", [(i.shape, i.colour) for i in pg], (-35, 20),
       f"Floor pod, scan plane {p.layout.lidar_scan_height:g} mm", zoom=0.95)
    go("04_pod_rear.png", [(i.shape, i.colour) for i in pg], (150, 18),
       "Floor pod, rear: power, USB and cable entry", zoom=0.95)
    placed, labels, legend = _exploded(pg, [
        ("lidar_rotor", "2D LiDAR (model TBD)", (-230, -30)),
        ("pod_lidar_deck", "LiDAR deck + guard rim (printed)", (-250, 10)),
        ("lidar_usb_adapter", "LiDAR USB adapter", (170, -130)),
        ("pod_shell", "Tapered pod shell (printed)", (-60, -420)),
        ("jetson_heatsink", "Jetson Orin Nano kit carrier", (270, -40)),
        ("pod_base_plate", "Base plate + standoffs (printed)", (280, 0)),
        ("rubber_feet", "Stick-on rubber feet", (200, 50), (45, -48, 0)),
    ])
    go("05_pod_exploded.png", placed, (-24, 17), "Floor pod, exploded", labels=labels,
       legend=legend, zoom=0.98)
    sg = stop_group(p)
    clip = clip_item(p).shape
    acc = [(moved(i.shape, (-70, 0, 0)), i.colour) for i in sg]
    acc.append((moved(clip, (45, 0, -6)), "white"))
    go("06_stop_pad_and_clip.png", acc, (-28, 18), "STOP pad (optional) and raceway clip",
       zoom=0.8)
    ex, shapes = [], {}
    for i in sg:
        s = moved(i.shape, tuple(a + b for a, b in zip(i.explode, (-60, 0, 0))))
        ex.append((s, i.colour))
        shapes[i.name] = s
    c = moved(clip, (95, 0, 30))
    ex.append((c, "white"))
    z0 = (0, 0, 0)
    labels = [(1, shapes["stop_cap"], (110, -230), z0),
              (2, shapes["stop_pad_front"], (-20, -330), (-15, -10, 22)),
              (3, shapes["stop_pad_wall_plate"], (40, 300), (0, 0, 10)),
              (4, c, (170, -100), z0)]
    legend = [(1, "Red STOP push button"), (2, "STOP pad front cup (printed)"),
              (3, "STOP pad wall plate (printed)"),
              (4, f"Raceway clip (printed x{p.clip_design.count})")]
    go("07_accessories_exploded.png", ex, (-55, 18), "Accessories, exploded", labels=labels,
       legend=legend, zoom=0.85)
    # all three devices together, spaced for viewing (not to room positions)
    fam = [(moved(i.shape, (-190, 0, 100)), i.colour) for i in hg]
    fam += [(i.shape, i.colour) for i in pg]
    fam += [(moved(i.shape, (160, 0, 100)), i.colour) for i in sg]
    go("00_overview.png", fam, (-22, 13), "SAHAY: wall head, floor pod, STOP pad", zoom=0.95)
    return made
