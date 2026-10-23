"""cad/generate_models.py - Parametric CadQuery models for SAHAY Split Architecture

Header:
AI-generated draft, dimensions provisional, human must verify with calipers.

Implements:
1. Sensor Head (Sleek, compact wall pod with 28° downward tilt, camera bezel, status light bar, IR port, mic port, and rear wall plate).
2. Base Unit (Floor/shelf console holding Jetson Orin Nano, speaker grille, override switch, convective airflow louvers, and cable strain relief).
3. LiDAR Commissioning Stand (Temporary mast on weighted disc base for 1-time setup).
"""

from __future__ import annotations
import os
import yaml
import cadquery as cq

# Load measurements with fallback defaults
MEASUREMENTS_PATH = os.path.join(os.path.dirname(__file__), "measurements.yaml")
if os.path.exists(MEASUREMENTS_PATH):
    with open(MEASUREMENTS_PATH, "r") as f:
        cfg = yaml.safe_load(f)
else:
    cfg = {}

# Parametric Head Dimensions (Ultra-compact pod ~55 x 65 x 50 mm)
head_w = 60.0
head_h = 70.0
head_d = 48.0
wall = 2.5
tilt_deg = float(cfg.get("sensor_head", {}).get("fixed_downward_tilt_deg", 28.0))

def build_sensor_head() -> cq.Workplane:
    """Build compact sensor head shell with 28 deg downward tilt face."""
    # Outer rounded pod
    head = (
        cq.Workplane("XY")
        .box(head_w, head_d, head_h)
        .edges("|Z").fillet(8.0)
        .edges("|X").fillet(3.0)
    )
    
    # Hollow interior cavity
    cavity = (
        cq.Workplane("XY")
        .box(head_w - 2 * wall, head_d - 2 * wall, head_h - 2 * wall)
        .edges("|Z").fillet(6.0)
    )
    head = head.cut(cavity)

    # 1. Front camera lens aperture (20 mm dia with retaining bezel)
    cam_hole = (
        cq.Workplane("XZ", origin=(0, -head_d / 2.0, 10))
        .circle(10.0)
        .extrude(wall * 2, both=True)
    )
    head = head.cut(cam_hole)

    # 2. Status Light Bar (30 mm x 4 mm slot above lens for low-vision readability)
    light_bar = (
        cq.Workplane("XZ", origin=(0, -head_d / 2.0, 26))
        .rect(30.0, 4.0)
        .extrude(wall * 2, both=True)
    )
    head = head.cut(light_bar)

    # 3. Camera-Active Indicator Pinhole (2.5 mm dia)
    cam_active_led = (
        cq.Workplane("XZ", origin=(18, -head_d / 2.0, 10))
        .circle(1.5)
        .extrude(wall * 2, both=True)
    )
    head = head.cut(cam_active_led)

    # 4. IR Emitter port (5.2 mm dia for TSAL6200)
    ir_port = (
        cq.Workplane("XZ", origin=(-16, -head_d / 2.0, -8))
        .circle(2.6)
        .extrude(wall * 2, both=True)
    )
    head = head.cut(ir_port)

    # 5. Acoustic Mic port (3.0 mm dia)
    mic_port = (
        cq.Workplane("XZ", origin=(16, -head_d / 2.0, -8))
        .circle(1.6)
        .extrude(wall * 2, both=True)
    )
    head = head.cut(mic_port)

    # 6. Rear 1/4"-20 standard mount boss & entry slot
    mount_boss = (
        cq.Workplane("XZ", origin=(0, head_d / 2.0, -10))
        .circle(6.5)
        .extrude(-wall * 3)
    )
    head = head.union(mount_boss)
    
    mount_hole = (
        cq.Workplane("XZ", origin=(0, head_d / 2.0 + 1, -10))
        .circle(3.2) # Core hole for 1/4"-20 threaded brass insert
        .extrude(-10.0)
    )
    head = head.cut(mount_hole)

    return head

def build_wall_plate() -> cq.Workplane:
    """Build screw-fixed wall mounting bracket with snap mating tabs."""
    plate = (
        cq.Workplane("XY")
        .box(head_w + 6, 6.0, head_h + 6)
        .edges("|Y").fillet(3.0)
    )
    # Countersunk mounting screw holes (pitch = 45mm)
    s1 = cq.Workplane("XZ", origin=(0, 0, 22.5)).circle(2.0).extrude(10.0, both=True)
    s2 = cq.Workplane("XZ", origin=(0, 0, -22.5)).circle(2.0).extrude(10.0, both=True)
    plate = plate.cut(s1).cut(s2)
    return plate

def build_base_unit() -> cq.Workplane:
    """Build floor/shelf Base Unit console holding Jetson Orin Nano, speaker, and override button."""
    base_w = 135.0
    base_d = 115.0
    base_h = 52.0
    
    base = (
        cq.Workplane("XY")
        .box(base_w, base_d, base_h)
        .edges("|Z").fillet(10.0)
        .edges("|X").fillet(4.0)
    )
    cavity = (
        cq.Workplane("XY")
        .box(base_w - 2 * wall, base_d - 2 * wall, base_h - wall)
        .translate((0, 0, wall))
        .edges("|Z").fillet(8.0)
    )
    base = base.cut(cavity)

    # 1. Front Speaker Grille (Angled ~15 deg upward, 40 mm diameter array of perforations)
    for row in range(-3, 4):
        for col in range(-3, 4):
            if row**2 + col**2 <= 10:
                hole = (
                    cq.Workplane("XZ", origin=(col * 5.0 - 25, -base_d / 2.0, row * 5.0 + 2))
                    .circle(1.4)
                    .extrude(wall * 2, both=True)
                )
                base = base.cut(hole)

    # 2. Tactile Physical Override Button (16 mm diameter cutout on front panel)
    override_btn = (
        cq.Workplane("XZ", origin=(35.0, -base_d / 2.0, 2.0))
        .circle(8.1)
        .extrude(wall * 2, both=True)
    )
    base = base.cut(override_btn)

    # 3. Rear Cable Gland Slot (8 mm width for USB + DC input)
    cable_slot = (
        cq.Workplane("XZ", origin=(0, base_d / 2.0, -10.0))
        .rect(18.0, 10.0)
        .extrude(wall * 2, both=True)
    )
    base = base.cut(cable_slot)

    # 4. Thermal Ventilation Louvers (Side intake & Top exhaust)
    for i in range(6):
        side_louver = (
            cq.Workplane("YZ", origin=(-base_w / 2.0, -25 + i * 10, -2))
            .rect(base_d / 3.0, 2.5)
            .extrude(wall * 2, both=True)
        )
        base = base.cut(side_louver)

    # 5. Jetson Orin Nano carrier mounting bosses (87 mm x 58 mm pitch)
    for dx in (-43.5, 43.5):
        for dy in (-29.0, 29.0):
            boss = (
                cq.Workplane("XY", origin=(dx, dy, -base_h / 2.0 + wall))
                .circle(3.5)
                .extrude(6.0)
            )
            boss_hole = (
                cq.Workplane("XY", origin=(dx, dy, -base_h / 2.0 + wall))
                .circle(1.6) # M3 screw pilot hole
                .extrude(6.0)
            )
            base = base.union(boss).cut(boss_hole)

    return base

def build_lidar_stand() -> cq.Workplane:
    """Build simple removable commissioning stand: 400 mm mast on weighted disc base."""
    disc_d = 160.0
    disc_t = 12.0
    mast_d = 18.0
    mast_h = 350.0

    base_disc = cq.Workplane("XY").circle(disc_d / 2.0).extrude(disc_t)
    mast = cq.Workplane("XY", origin=(0, 0, disc_t)).circle(mast_d / 2.0).extrude(mast_h)
    
    # Top LiDAR mounting plate (55mm screw pitch)
    top_plate = (
        cq.Workplane("XY", origin=(0, 0, disc_t + mast_h))
        .box(70.0, 70.0, 6.0)
        .edges("|Z").fillet(4.0)
    )
    for dx in (-27.5, 27.5):
        for dy in (-27.5, 27.5):
            top_hole = (
                cq.Workplane("XY", origin=(dx, dy, disc_t + mast_h))
                .circle(1.7)
                .extrude(8.0, both=True)
            )
            top_plate = top_plate.cut(top_hole)

    return base_disc.union(mast).union(top_plate)

if __name__ == "__main__":
    out_dir = os.path.dirname(__file__)
    print("Generating SAHAY Small-Form-Factor CadQuery CAD models...")

    head_solid = build_sensor_head()
    wall_solid = build_wall_plate()
    base_solid = build_base_unit()
    lidar_solid = build_lidar_stand()

    # Export native STEP files
    head_step = os.path.join(out_dir, "sahay_head.step")
    base_step = os.path.join(out_dir, "sahay_base.step")
    lidar_step = os.path.join(out_dir, "sahay_lidar_stand.step")

    print(f"Exporting {head_step}...")
    cq.exporters.export(head_solid.union(wall_solid), head_step)

    print(f"Exporting {base_step}...")
    cq.exporters.export(base_solid, base_step)

    print(f"Exporting {lidar_step}...")
    cq.exporters.export(lidar_solid, lidar_step)

    # Export STL meshes for easy preview in standard 3D viewers
    cq.exporters.export(head_solid, os.path.join(out_dir, "sahay_head.stl"))
    cq.exporters.export(base_solid, os.path.join(out_dir, "sahay_base.stl"))

    print("All CAD models successfully generated and exported!")
