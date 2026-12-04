"""Part catalogue: what is printed, how it is placed, and how it explodes."""

from __future__ import annotations

from dataclasses import dataclass

import accessories
import head
import pod
from common import V


@dataclass
class Item:
    name: str          # file name
    label: str         # text in exploded views
    shape: object      # in assembly (group) coordinates
    colour: str
    printed: bool
    explode: tuple = (0.0, 0.0, 0.0)
    print_rot: tuple = None   # (axis, degrees) that lays the part on the bed
    number: int = 0


COLOURS = {
    "white": (0.93, 0.93, 0.91), "dark": (0.13, 0.14, 0.16),
    "diffuser": (0.45, 0.78, 0.95), "pcb": (0.08, 0.38, 0.22),
    "chip": (0.30, 0.31, 0.33), "black": (0.07, 0.07, 0.08),
    "glass": (0.08, 0.14, 0.32), "metal": (0.70, 0.72, 0.74),
    "lidar_grey": (0.38, 0.39, 0.42), "lidar_black": (0.10, 0.10, 0.11),
    "red": (0.80, 0.07, 0.06),
}


def head_group(p, tilt=None):
    tilt = p.layout.tilt_default_deg if tilt is None else tilt
    moving = [
        Item("head_faceplate", "Dark faceplate", head.faceplate(p), "dark", True,
             (0, -62, 0), ("X", 90)),
        Item("head_light_diffuser", "Light-ring diffuser insert", head.diffuser(p),
             "diffuser", True, (0, -100, 0), ("X", 90)),
        Item("head_shell", "Rounded rear shell", head.shell(p), "white", True,
             (0, 62, 0), ("X", -90)),
    ]
    offsets = {"camera_board": (0, -14, 0), "camera_rear": (0, -14, 0),
               "camera_ir_leds": (0, -26, 0), "camera_lens": (0, -34, 0),
               "camera_glass": (0, -34, 0), "microphone": (0, 0, 26),
               "speaker": (0, 2, -34)}
    for name, shape, colour in head.components(p):
        moving.append(Item(name, name, shape, colour, False, offsets[name]))
    for it in moving:
        it.shape = head.tilted(p, it.shape, tilt)
    fixed = [Item("head_wall_bracket", "Tilt wall bracket (0-30 deg)", head.bracket(p),
                  "white", True, (0, 128, 0), ("X", -90))]
    return moving + fixed


def pod_group(p):
    items = [
        Item("pod_base_plate", "Base plate with Jetson standoffs", pod.base_plate(p),
             "dark", True, (0, 0, -75), None),
        Item("pod_shell", "Tapered pod shell", pod.shell(p), "white", True, (-215, 0, 0), None),
        Item("pod_lidar_deck", "LiDAR deck with guard rim", pod.deck(p), "dark", True,
             (0, 0, 70), None),
    ]
    for name, shape, colour in pod.components(p):
        if name.startswith("lidar_usb"):
            ex = (150, -25, 15)
        elif name.startswith("lidar"):
            ex = (0, 0, 150)
        elif name.startswith("jetson"):
            ex = (0, 0, -28)
        else:
            ex = (0, 0, -105)
        items.append(Item(name, name, shape, colour, False, ex))
    return items


def stop_group(p):
    items = [
        Item("stop_pad_front", "STOP pad front cup", accessories.stop_cup(p), "white", True,
             (0, -35, 0), ("X", 90)),
        Item("stop_pad_wall_plate", "STOP pad wall plate", accessories.stop_back(p), "dark",
             True, (0, 40, 0), ("X", -90)),
    ]
    ex = {"stop_button_body": (0, -80, 0), "stop_bezel": (0, -90, 0), "stop_cap": (0, -96, 0)}
    for name, shape, colour in accessories.stop_components(p):
        items.append(Item(name, name, shape, colour, False, ex[name]))
    return items


def clip_item(p):
    return Item("raceway_clip", "Raceway cable clip", accessories.clip(p), "white", True)


def moved(shape, offset):
    return shape.translate(V(*offset))
