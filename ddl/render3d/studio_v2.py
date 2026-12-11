"""Scam or Nah newsroom, v2: a real 3D room instead of a flat LED backdrop.

Layout (camera looks toward +Y; hosts sit at y=0 behind the desk):
  * curved two-tone anchor desk with a quartz top, faceted glossy front, LED reveals and the logo
  * a big central video wall above and behind the hosts, two tall side screens angled in
  * a floor-to-ceiling window behind it all with a 3D night city outside (blurred by depth of field)
  * glossy dark floor with a lit ring inlay, neon accent columns, a ceiling light grid
  * lighting: large soft key, cool fill, warm and cool rims per seat, screen and neon practicals

Seat positions, desk height and chair names match studio3d so the existing camera/seat layout still works.
"""
from __future__ import annotations

import math
import random
from pathlib import Path

import bmesh
import bpy
from PIL import Image, ImageDraw, ImageFilter

from . import kit
from .kit import assign, emission, link, material
from ..render.brand import RED, YELLOW, logo
from ..render.style import font

FLOOR_Z = -2.4
DESK_TOP = 0.92
HOST_X = 2.35
NAVY = (8, 14, 30)


# ---------- textures ----------
def _screen_main(path, w=1920, h=1080):
    img = Image.new("RGB", (w, h), (10, 16, 34))
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=(int(14 + 30 * t), int(18 + 10 * t), int(46 + 30 * (1 - t))))
    # diagonal hazard band at the bottom
    for x0 in range(-80, w, 90):
        d.polygon([(x0, h), (x0 + 45, h), (x0 + 115, h - 70), (x0 + 70, h - 70)], fill=YELLOW)
    d.rectangle([0, h - 70, w, h - 66], fill=(10, 10, 12))
    lg = logo(int(w * 0.72)).convert("RGBA")
    img.paste(lg, ((w - lg.width) // 2, int(h * 0.2)), lg)
    f = font(64, "black")
    t = "IS IT A SCAM... OR NAH?"
    tw = d.textlength(t, font=f)
    d.text(((w - tw) / 2, int(h * 0.68)), t, font=f, fill=(240, 244, 250))
    # scanlines for a screen feel
    for y in range(0, h, 4):
        d.line([(0, y), (w, y)], fill=(0, 0, 0), width=1)
    img = Image.blend(img, img.filter(ImageFilter.GaussianBlur(1.2)), 0.35)
    img.save(path)
    return path


def _screen_side(path, flavor, w=720, h=1280, seed=1):
    rnd = random.Random(seed)
    img = Image.new("RGB", (w, h), (12, 14, 30))
    d = ImageDraw.Draw(img)
    if flavor == "alert":
        d.rectangle([0, 0, w, 180], fill=RED)
        f = font(96, "black")
        for i, word in enumerate(("SCAM", "ALERT")):
            tw = d.textlength(word, font=f)
            d.text(((w - tw) / 2, 230 + i * 120), word, font=f, fill=(255, 255, 255))
        f2 = font(44, "bold")
        for i, line in enumerate(("RED FLAGS", "• urgency", "• gift cards", "• weird links", "• 'act now'")):
            d.text((60, 560 + i * 80), line, font=f2, fill=YELLOW if i == 0 else (225, 230, 240))
    else:
        f = font(80, "black")
        for i, word in enumerate(("SUS", "METER")):
            tw = d.textlength(word, font=f)
            d.text(((w - tw) / 2, 90 + i * 100), word, font=f, fill=YELLOW)
        # bar meter
        for i in range(12):
            y = h - 140 - i * 80
            c = (60, 220, 120) if i < 4 else (YELLOW if i < 8 else RED)
            on = i < 10
            d.rounded_rectangle([140, y, w - 140, y + 56], 12, fill=c if on else (30, 34, 50))
    for y in range(0, h, 4):
        d.line([(0, y), (w, y)], fill=(0, 0, 0), width=1)
    img.save(path)
    return path


# ---------- materials ----------
def _city_material():
    """Building facade: dark glass with a brick-texture grid of lit windows."""
    m = bpy.data.materials.new("city_facade")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    dark = nt.nodes.new("ShaderNodeBsdfPrincipled")
    dark.inputs["Base Color"].default_value = (0.01, 0.012, 0.02, 1)
    dark.inputs["Roughness"].default_value = 0.3
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 3.0
    tc = nt.nodes.new("ShaderNodeTexCoord")
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.inputs["Scale"].default_value = 0.42
    brick.inputs["Mortar Size"].default_value = 0.22
    brick.inputs["Color1"].default_value = (1.0, 0.78, 0.45, 1)
    brick.inputs["Color2"].default_value = (0.0, 0.0, 0.0, 1)
    brick.inputs["Mortar"].default_value = (0, 0, 0, 1)
    brick.offset = 0.0
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 9.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.52
    ramp.color_ramp.elements[1].position = 0.56
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    nt.links.new(tc.outputs["Object"], brick.inputs["Vector"])
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(brick.outputs["Color"], mul.inputs[6])
    nt.links.new(ramp.outputs["Color"], mul.inputs[7])
    nt.links.new(mul.outputs[2], em.inputs["Color"])
    nt.links.new(brick.outputs["Fac"], mix.inputs["Fac"])
    nt.links.new(em.outputs[0], mix.inputs[1])
    nt.links.new(dark.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs[0])
    return m


def _box(name, size, loc, mat, smooth=False, bevel=0.0):
    b = kit.box(name, size, smooth=smooth)
    b.location = loc
    link(b)
    if bevel:
        kit.mod(b, "BEVEL", width=bevel, segments=3)
    assign(b, mat)
    return b


def _screen(name, w, h, loc, rot_z, tex, strength=1.6, bezel=0.18):
    frame_m = material("bezel", (18, 20, 26), rough=0.35, metal=0.7)
    fr = _box(f"{name}_bezel", (w + bezel * 2, 0.3, h + bezel * 2), (0, 0, 0), frame_m, bevel=0.05)
    sc = kit.plane(f"{name}_img", w, h, loc=(0, -0.16, 0))
    assign(sc, kit.image_emission(f"{name}_m", tex, strength))
    piv = kit.empty(f"{name}_piv", loc)
    piv.rotation_euler = (0, 0, math.radians(rot_z))
    fr.parent = piv
    sc.parent = piv
    return piv


def _arc_ring(name, r, z, span, cy, seg=64):
    pts = []
    for i in range(seg + 1):
        a = math.radians(-span / 2 + span * i / seg)
        pts.append((r * math.sin(a), cy - r * math.cos(a), z))
    return pts


# ---------- pieces ----------
def _desk(tex_dir: Path):
    top_m = material("desk_top_v2", (236, 238, 242), rough=0.12, coat=1.0)
    face_m = material("desk_face_v2", (16, 26, 58), rough=0.18, coat=0.8, metal=0.15)
    face2_m = material("desk_face2_v2", (26, 40, 86), rough=0.25, coat=0.6)
    kick_m = material("desk_kick_v2", (150, 154, 162), rough=0.25, metal=1.0)
    led_m = emission("desk_led_v2", (255, 210, 40), 18)
    R, cy, span = 11.0, 10.3, 54
    bm = bmesh.new()
    rings = []
    for i in range(73):
        a = math.radians(-span / 2 + span * i / 72)
        row = [bm.verts.new((r * math.sin(a), cy - r * math.cos(a), z))
               for r, z in ((R - 0.3, DESK_TOP), (R + 2.5, DESK_TOP), (R + 2.5, DESK_TOP - 0.22), (R - 0.3, DESK_TOP - 0.22))]
        rings.append(row)
    for r0, r1 in zip(rings, rings[1:]):
        for k in range(4):
            bm.faces.new((r0[k], r1[k], r1[(k + 1) % 4], r0[(k + 1) % 4]))
    bm.faces.new(rings[0][::-1]); bm.faces.new(rings[-1])
    me = bpy.data.meshes.new("desk_top"); bm.to_mesh(me); bm.free()
    top = link(bpy.data.objects.new("desk_top", me))
    kit.mod(top, "BEVEL", width=0.06, segments=4)
    for p in top.data.polygons:
        p.use_smooth = True
    assign(top, top_m)
    objs = [top]
    # faceted front: 9 slightly tilted panels alternating two blues, LED reveals between them
    n = 9
    fr = R + 2.25
    for i in range(n):
        a0 = math.radians(-span / 2 + span * i / n + 0.6)
        a1 = math.radians(-span / 2 + span * (i + 1) / n - 0.6)
        am = (a0 + a1) / 2
        wseg = 2 * fr * math.sin((a1 - a0) / 2)
        hz = DESK_TOP - 0.3 - (FLOOR_Z + 0.35)
        p = kit.box(f"desk_panel{i}", (wseg, 0.25, hz), smooth=False)
        p.location = (fr * math.sin(am), cy - fr * math.cos(am), FLOOR_Z + 0.35 + hz / 2)
        p.rotation_euler = (math.radians(-6), 0, am)
        link(p)
        kit.mod(p, "BEVEL", width=0.05, segments=3)
        assign(p, face_m if i % 2 == 0 else face2_m)
        objs.append(p)
        # vertical LED reveal at the panel edge
        ax = math.radians(-span / 2 + span * (i + 1) / n)
        if i < n - 1:
            s = _box(f"desk_reveal{i}", (0.06, 0.06, hz - 0.1),
                     ((fr - 0.05) * math.sin(ax), cy - (fr - 0.05) * math.cos(ax), FLOOR_Z + 0.35 + hz / 2), led_m)
            s.rotation_euler = (math.radians(-6), 0, ax)
    # LED line under the top lip and a brushed-metal kick plate
    lip = kit.tube("desk_lip_led", _arc_ring("lip", R + 2.42, DESK_TOP - 0.27, span - 1, cy), 0.04, res=6)
    link(lip); assign(lip, led_m)
    kick = kit.tube("desk_kick", _arc_ring("kick", R + 1.95, FLOOR_Z + 0.17, span - 1, cy), 0.17, res=12)
    link(kick); assign(kick, kick_m)
    # logo on the centre panel
    from . import textures
    logo_png = textures.desk_front(str(tex_dir / "desk_logo.png"))
    lg = kit.plane("desk_logo", 5.2, 5.2 * 400 / 2400, loc=(0, cy - (fr + 0.14), DESK_TOP - 1.15))
    lg.rotation_euler = (math.radians(90 - 6), 0, 0)
    assign(lg, kit.image_alpha_emission("desk_logo_m", logo_png, 2.6))
    objs += [lip, kick, lg]
    return objs


def _chairs():
    leather = material("chair_leather", (10, 12, 20), rough=0.5, coat=0.2, sheen=0.15)
    chrome = material("chair_chrome", (200, 204, 212), rough=0.12, metal=1.0)
    out = []
    for x in (-HOST_X, 0.0, HOST_X):
        back = kit.box(f"chair{x:+.2f}", (2.6, 0.55, 3.6),
                       deform=lambda a, b, c: (a * (1 - 0.14 * (c + 1.8) / 3.6), b + 0.05 * (c / 1.8) ** 2, c))
        back.location = (x, 1.4, 1.3)
        link(back)
        kit.subsurf(back, 2)
        assign(back, leather)
        post = kit.cylinder(f"chair_post{x:+.2f}", 0.12, 2.2)
        post.location = (x, 1.5, -1.2)
        link(post)
        assign(post, chrome)
        out.append(back)
    return out


def _city(rnd):
    m = _city_material()
    blds = []
    base = FLOOR_Z - 40          # we're up high: the street is far below the window
    for row, (y0, hmin, hmax) in enumerate(((34, 30, 50), (50, 36, 62), (70, 44, 76))):
        x = -70.0
        while x < 70:
            w = rnd.uniform(4, 9)
            hgt = rnd.uniform(hmin, hmax)
            b = _box(f"bld{row}_{x:.0f}", (w, rnd.uniform(4, 8), hgt), (x + w / 2, y0 + rnd.uniform(-2, 2), base + hgt / 2), m)
            blds.append(b)
            x += w + rnd.uniform(0.6, 2.5)
    # far sky glow plane
    sky = kit.plane("sky", 260, 90, loc=(0, 95, 30), rot=(math.radians(90), 0, 0))
    sm = bpy.data.materials.new("sky_m")
    sm.use_nodes = True
    nt = sm.node_tree
    nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    e = nt.nodes.new("ShaderNodeEmission")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.10, 0.03, 0.12, 1)   # purple dusk at the horizon
    ramp.color_ramp.elements[1].color = (0.004, 0.008, 0.03, 1)
    ramp.color_ramp.elements[0].position = 0.1
    ramp.color_ramp.elements[1].position = 0.6
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Y"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], e.inputs["Color"])
    e.inputs["Strength"].default_value = 1.0
    nt.links.new(e.outputs[0], o.inputs[0])
    assign(sky, sm)
    return blds + [sky]


def _window():
    frame_m = material("window_frame", (22, 26, 36), rough=0.35, metal=0.6)
    y = 22.0
    objs = []
    for x in range(-36, 37, 6):
        objs.append(_box(f"mullion{x}", (0.35, 0.5, 22), (x, y, FLOOR_Z + 11), frame_m))
    for z in (FLOOR_Z + 0.4, FLOOR_Z + 7.5, FLOOR_Z + 21.8):
        objs.append(_box(f"transom{z:.1f}", (74, 0.5, 0.4), (0, y, z), frame_m))
    # solid wall faces left/right of the glass so the room reads as a room
    wall_m = material("wall_v2", (14, 18, 34), rough=0.6)
    for sx in (-1, 1):
        w = _box(f"sidewall{sx}", (0.6, 40, 24), (sx * 37.5, 4, FLOOR_Z + 12), wall_m)
        objs.append(w)
    return objs


def _floor():
    floor_m = material("floor_v2", (12, 16, 28), rough=0.16, coat=0.7)
    fl = kit.plane("floor", 120, 120, loc=(0, 0, FLOOR_Z), rot=(math.radians(-90), 0, 0))
    assign(fl, floor_m)
    ring_m = emission("floor_ring_v2", (255, 210, 40), 5)
    objs = [fl]
    for r in (8.5, 9.1):
        ring = kit.tube(f"floor_ring{r}", [(r * math.cos(a), r * math.sin(a) + 1.0, FLOOR_Z + 0.01)
                                           for a in [2 * math.pi * i / 96 for i in range(96)]], 0.04, closed=True)
        link(ring); assign(ring, ring_m)
        objs.append(ring)
    inlay = kit.cylinder("floor_inlay", 8.4, 0.02)
    inlay.location = (0, 1.0, FLOOR_Z + 0.005)
    link(inlay)
    assign(inlay, material("floor_inlay_m", (20, 30, 64), rough=0.22, coat=0.8))
    objs.append(inlay)
    return objs


def _neon_columns():
    objs = []
    body_m = material("column_v2", (18, 22, 40), rough=0.3, metal=0.4)
    for x, y, c in ((-16, 12, (255, 60, 140)), (16, 12, (60, 200, 255)), (-24, 16, (60, 200, 255)), (24, 16, (255, 60, 140))):
        objs.append(_box(f"col{x}", (1.6, 1.6, 22), (x, y, FLOOR_Z + 11), body_m, bevel=0.06))
        s = _box(f"col_led{x}", (0.14, 0.14, 20), (x + (0.82 if x < 0 else -0.82), y - 0.5, FLOOR_Z + 10.5), emission(f"neon{x}", c, 16))
        objs.append(s)
    return objs


def _ceiling():
    objs = []
    grid_m = material("grid_v2", (30, 32, 40), rough=0.4, metal=0.8)
    panel_m = emission("ceiling_panel", (255, 246, 232), 6)
    for i in range(7):
        x = -18 + i * 6
        objs.append(_box(f"cpanel{i}", (3.6, 2.0, 0.12), (x, 6, 16.5), panel_m))
        objs.append(_box(f"cframe{i}", (4.0, 2.4, 0.3), (x, 6, 16.7), grid_m))
    return objs


def _lights():
    kit.area_light("key", (-5, -13, 8), (0, 0, 3), 6200, 9, (255, 240, 226))
    kit.area_light("fill", (9, -12, 4.5), (0, 0, 3), 2400, 10, (200, 218, 255))
    kit.area_light("rim_l", (-6, 6, 8.5), (-HOST_X, 0, 3), 3200, 3, (255, 205, 110))
    kit.area_light("rim_r", (6, 6, 8.5), (HOST_X, 0, 3), 3200, 3, (130, 175, 255))
    kit.area_light("top", (0, -1, 13), (0, 0, 0), 2600, 12, (255, 250, 245))
    kit.area_light("bg_wash_l", (-14, 8, 2), (-8, 16, 6), 1800, 6, (255, 70, 150))
    kit.area_light("bg_wash_r", (14, 8, 2), (8, 16, 6), 1800, 6, (70, 190, 255))


def build(tex_dir: Path):
    tex_dir.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(7)
    sc = bpy.context.scene
    w = bpy.data.worlds.new("studio_v2")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.006, 0.008, 0.02, 1)
    _floor()
    _city(rnd)
    _window()
    _neon_columns()
    _ceiling()
    main = _screen("screen_main", 10.4, 5.85, (0, 15.5, 6.6), 0, _screen_main(str(tex_dir / "screen_main.png")), 1.5)
    _screen("screen_l", 4.2, 7.4, (-11.5, 12.5, 6.0), -28, _screen_side(str(tex_dir / "screen_l.png"), "alert"), 1.5)
    _screen("screen_r", 4.2, 7.4, (11.5, 12.5, 6.0), 28, _screen_side(str(tex_dir / "screen_r.png"), "meter"), 1.5)
    _lights()
    _chairs()
    desk = _desk(tex_dir)
    return {"desk": desk, "wall": main}
