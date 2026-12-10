"""The Daily Download 3D news set: curved anchor desk, LED video wall, pillars, lighting rig."""
from __future__ import annotations

import math
from pathlib import Path

import bpy

from . import kit, textures
from .kit import arc_panel, assign, emission, link, material

FLOOR_Z = -2.4
DESK_TOP = 0.92
HOST_X = 2.35


def _desk(tex_dir: Path):
    top_m = material("desk_top", (236, 240, 244), rough=0.18, coat=0.8)
    front_m = material("desk_front", (14, 22, 40), rough=0.22, coat=0.6, metal=0.2)
    led_m = emission("led_yellow", (255, 214, 10), 14)
    R, cy, span = 11.0, 10.3, 52
    # top slab: a thick curved band
    import bmesh
    bm = bmesh.new()
    rings = []
    for i in range(65):
        a = math.radians(-span / 2 + span * i / 64)
        row = []
        for r, z in ((R - 0.2, DESK_TOP), (R + 2.3, DESK_TOP), (R + 2.3, DESK_TOP - 0.16), (R - 0.2, DESK_TOP - 0.16)):
            row.append(bm.verts.new((r * math.sin(a), cy - r * math.cos(a), z)))
        rings.append(row)
    for r0, r1 in zip(rings, rings[1:]):
        for k in range(4):
            bm.faces.new((r0[k], r1[k], r1[(k + 1) % 4], r0[(k + 1) % 4]))
    bm.faces.new(rings[0][::-1]); bm.faces.new(rings[-1])
    me = bpy.data.meshes.new("desk_top"); bm.to_mesh(me); bm.free()
    top = link(bpy.data.objects.new("desk_top", me))
    kit.mod(top, "BEVEL", width=0.04, segments=3)
    assign(top, top_m)
    # front panel (faces the camera): an arc of the outer radius
    front = arc_panel("desk_front", R + 2.15, DESK_TOP - 0.16 - FLOOR_Z, span - 1, center=(0, cy), z0=FLOOR_Z, facing_in=False)
    # arc_panel puts the arc around +Y; flip so it bulges toward the camera
    for v in front.data.vertices:
        v.co.y = cy - (v.co.y - cy)
    assign(front, front_m)
    # LED strips along the top edge and the base
    for z in (DESK_TOP - 0.2, FLOOR_Z + 0.25):
        pts = []
        for i in range(33):
            a = math.radians(-span / 2 + 1 + (span - 2) * i / 32)
            r = R + 2.18
            pts.append((r * math.sin(a), cy - r * math.cos(a), z))
        strip = kit.tube(f"led_{z}", pts, 0.035, res=4)
        link(strip)
        assign(strip, led_m)
    # logo and name on the desk front, as emissive decals just in front of the panel
    logo_png = textures.desk_front(str(tex_dir / "desk_logo.png"))
    lg = kit.plane("desk_logo", 6.0, 6.0 * 400 / 2400, loc=(0, cy - (R + 2.18) - 0.02, DESK_TOP - 1.1))
    assign(lg, kit.image_alpha_emission("desk_logo_m", logo_png, 2.2))
    return [top, front, lg]


def build(tex_dir: Path):
    tex_dir.mkdir(parents=True, exist_ok=True)
    sc = bpy.context.scene
    w = bpy.data.worlds.new("studio")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.004, 0.006, 0.012, 1)
    # floor: dark, glossy
    floor_m = material("floor", (10, 14, 24), rough=0.28, coat=0.4)
    fl = kit.plane("floor", 80, 80, loc=(0, 0, FLOOR_Z), rot=(math.radians(-90), 0, 0))
    assign(fl, floor_m)
    # mint ring inlay on the floor
    ring = kit.tube("floor_ring", [(9.0 * math.cos(a), 9.0 * math.sin(a) + 1.0, FLOOR_Z + 0.01)
                                   for a in [2 * math.pi * i / 64 for i in range(64)]], 0.05, closed=True)
    link(ring)
    assign(ring, emission("floor_ring_m", (255, 214, 10), 4))
    # curved LED video wall behind the desk
    wall_png = textures.wall(str(tex_dir / "wall.png"))
    wall = arc_panel("led_wall", 26.0, 14.0, 82, center=(0, -8.0), z0=FLOOR_Z, facing_in=True)
    assign(wall, kit.image_emission("wall_m", wall_png, 1.25))
    # wall frame / header bar
    header = arc_panel("wall_header", 25.9, 0.5, 82, center=(0, -8.0), z0=FLOOR_Z + 14.0, facing_in=True)
    assign(header, material("frame", (24, 30, 44), rough=0.4, metal=0.6))
    # pillars with vertical light strips, framing the set
    pil_m = material("pillar", (20, 28, 46), rough=0.35, metal=0.3)
    for x, y in ((-13.5, 9.5), (13.5, 9.5), (-17.5, 4.0), (17.5, 4.0)):
        p = kit.box(f"pillar{x}", (1.4, 1.4, 18), smooth=False)
        p.location = (x, y, FLOOR_Z + 9)
        link(p)
        assign(p, pil_m)
        s = kit.box(f"pillar_led{x}", (0.12, 0.12, 16), smooth=False)
        s.location = (x + (0.72 if x < 0 else -0.72), y - 0.6, FLOOR_Z + 8.5)
        link(s)
        assign(s, emission("pillar_led", (255, 214, 10) if abs(x) < 15 else (255, 64, 84), 10))
    # lighting rig: soft key/fill, cool rims, and visible practical spots above
    kit.area_light("key", (-6, -14, 9), (0, 0, 3), 5200, 7, (255, 238, 222))
    kit.area_light("fill", (8, -13, 5), (0, 0, 3), 2200, 8, (206, 222, 255))
    kit.area_light("rim_l", (-7, 6, 9), (-HOST_X, 0, 3), 2600, 3, (255, 220, 120))
    kit.area_light("rim_r", (7, 6, 9), (HOST_X, 0, 3), 2600, 3, (150, 180, 255))
    kit.area_light("top", (0, -2, 14), (0, 0, 0), 2400, 10, (255, 250, 245))
    can_m = material("can", (30, 32, 38), rough=0.5, metal=0.8)
    lens_m = emission("can_lens", (255, 244, 225), 30)
    for i in range(9):
        x = -16 + i * 4
        can = kit.cylinder(f"can{i}", 0.4, 0.9)
        can.location = (x, 3.0, 12.5)
        link(can)
        assign(can, can_m)
        ln = kit.cylinder(f"canlens{i}", 0.32, 0.05)
        ln.location = (x, 3.0, 12.04)
        link(ln)
        assign(ln, lens_m)
    truss = kit.box("truss", (40, 0.5, 0.5), smooth=False)
    truss.location = (0, 3.0, 13.2)
    link(truss)
    assign(truss, can_m)
    chair_m = material("chair", (22, 24, 30), rough=0.45, coat=0.3)
    for x in (-HOST_X, 0.0, HOST_X):
        back = kit.box(f"chair{x:+.2f}", (2.6, 0.5, 3.4), deform=lambda a, b, c: (a * (1 - 0.12 * (c + 1.7) / 3.4), b, c))
        back.location = (x, 1.35, 1.2)
        link(back)
        kit.subsurf(back, 2)
        assign(back, chair_m)
    desk = _desk(tex_dir)
    return {"desk": desk, "wall": wall}
