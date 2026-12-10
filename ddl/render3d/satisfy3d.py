"""Original 3D 'satisfying' / brainrot loops for the bottom half of Shorts, rendered with Blender.

Every clip is keyframed procedurally (no physics cache) and built to loop seamlessly over
LOOP seconds, so the compositor can tile it under a video of any length.

    python -m ddl.render3d.satisfy3d --clip marble_spiral --out assets/satisfying3d
"""
from __future__ import annotations

import argparse
import colorsys
import math
import random
import subprocess
from pathlib import Path

import bpy

from . import kit
from .kit import assign, emission, link, material, sphere, tube

FPS = 30
LOOP = 8.0
RES = (1080, 960)
N = int(FPS * LOOP)


def _palette(n, s=0.75, v=0.95, off=0.0):
    out = []
    for i in range(n):
        r, g, b = colorsys.hsv_to_rgb((off + i / n) % 1, s, v)
        out.append((int(r * 255), int(g * 255), int(b * 255)))
    return out


def _stage(bg=(14, 14, 18), floor=(28, 28, 34), key=3000):
    sc = bpy.context.scene
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.node_tree.nodes["Background"].inputs[0].default_value = (*kit.srgb(bg), 1)
    fl = kit.plane("floor", 200, 200, rot=(math.radians(-90), 0, 0))
    assign(fl, material("floor", floor, rough=0.35, coat=0.3))
    kit.area_light("key", (-6, -8, 10), (0, 0, 0), key, 8, (255, 244, 230))
    kit.area_light("fill", (8, -6, 5), (0, 0, 0), key * 0.4, 8, (210, 225, 255))
    kit.area_light("rim", (0, 9, 8), (0, 0, 0), key * 0.6, 6, (255, 214, 10))
    return fl


def _key(obj, frame, loc=None, rot=None, scale=None):
    if loc is not None:
        obj.location = loc
        obj.keyframe_insert("location", frame=frame)
    if rot is not None:
        obj.rotation_euler = rot
        obj.keyframe_insert("rotation_euler", frame=frame)
    if scale is not None:
        obj.scale = scale
        obj.keyframe_insert("scale", frame=frame)


def _glossy(name, c):
    return material(name, c, rough=0.12, coat=1.0)


# ------------------------------------------------------------------ clips

def marble_spiral():
    _stage()
    turns, R, H = 3.0, 2.2, 5.0
    pts = [(R * math.cos(2 * math.pi * turns * u), R * math.sin(2 * math.pi * turns * u), H * (1 - u) + 0.4)
           for u in [i / 120 for i in range(121)]]
    rail = material("rail", (220, 224, 232), metal=1.0, rough=0.15)
    for dr in (-0.22, 0.22):
        link(tube("rail", [(x * (1 + dr / R), y * (1 + dr / R), z) for x, y, z in pts], 0.05))
        bpy.context.scene.objects[-1].data.materials.append(rail) if False else None
    for o in bpy.context.scene.objects:
        if o.name.startswith("rail"):
            assign(o, rail)
    post = kit.cylinder("post", 0.25, H + 1)
    post.location = (0, 0, (H + 1) / 2)
    link(post)
    assign(post, material("post", (255, 214, 10), rough=0.3, coat=0.5))
    k = 18
    cols = _palette(k)
    for j in range(k):
        m = sphere(f"marble{j}", 0.2)
        link(m)
        assign(m, material(f"marble{j}", cols[j], rough=0.02, transmission=0.6, coat=1.0))
        for f in range(0, N + 1, 2):
            u = ((j / k) + f / N) % 1.0
            a = 2 * math.pi * turns * u
            _key(m, f + 1, loc=(R * math.cos(a), R * math.sin(a), H * (1 - u) + 0.62))
    return (0, -11, 6.5), (0, 0, 2.6), 40


def press_crush():
    _stage()
    head = kit.box("press", (2.6, 2.6, 0.6), smooth=False)
    link(head)
    assign(head, material("press_m", (60, 62, 70), metal=0.9, rough=0.3))
    rod = kit.cylinder("rod", 0.35, 6)
    link(rod)
    assign(rod, material("rod_m", (200, 204, 212), metal=1.0, rough=0.15))
    belt = kit.box("belt", (14, 2.4, 0.3), smooth=False)
    belt.location = (0, 0, 0.15)
    link(belt)
    assign(belt, material("belt_m", (25, 25, 28), rough=0.6))
    cols = _palette(4, 0.7, 1.0, 0.05)
    cycle = N // 4
    for c in range(4):
        cube = kit.box(f"jelly{c}", (1.6, 1.6, 1.6))
        link(cube)
        kit.subsurf(cube, 2)
        assign(cube, material(f"jelly{c}", cols[c], rough=0.08, sss=0.6, sss_radius=(1, 1, 1), coat=1.0))
        t0 = c * cycle
        for f in range(0, N + 1, 2):
            local = (f - t0) % N
            x = -6 + 6 * min(1, local / (cycle * 0.4))                    # slide in
            if local > cycle * 1.4:
                x = 6 * min(1, (local - cycle * 1.4) / (cycle * 0.5)) + 0.0
            sq = 1.0
            ph = (local - cycle * 0.45) / (cycle * 0.5)
            if 0 <= ph <= 1:
                sq = 1 - 0.78 * math.sin(math.pi * min(1, ph * 1.3)) if ph < 0.77 else 0.22 + 0.78 * ((ph - 0.77) / 0.23) ** 0.5 * 0.0 + 0.22 * 0
            if 0.75 <= ph:
                sq = 0.22
            flat = sq if local > cycle * 0.45 else 1.0
            side = 1 / math.sqrt(max(flat, 0.05))
            vis = local < cycle * 2.0
            _key(cube, f + 1, loc=(x if vis else 30, 0, 0.3 + 0.8 * flat), scale=(side, side, flat))
    for f in range(0, N + 1, 2):
        ph = (f % cycle) / cycle
        down = math.sin(math.pi * min(1, max(0, (ph - 0.45) / 0.4))) if 0.45 <= ph <= 0.85 else 0
        z = 4.2 - down * (4.2 - 0.3 - 1.6 * 0.22 - 0.3)
        _key(head, f + 1, loc=(0, 0, z))
        _key(rod, f + 1, loc=(0, 0, z + 3.3))
    return (5.5, -9.5, 4.5), (0, 0, 1.6), 40


def sand_slice():
    _stage(bg=(246, 230, 210), floor=(240, 220, 200), key=2500)
    cols = _palette(6, 0.45, 1.0, 0.85)
    slices = 16
    knife = kit.box("knife", (0.05, 3.2, 1.6), smooth=False)
    link(knife)
    assign(knife, material("knife_m", (230, 232, 240), metal=1.0, rough=0.08))
    handle = kit.box("handle", (0.3, 1.2, 0.4))
    link(handle)
    assign(handle, material("handle_m", (30, 30, 34), rough=0.5))
    per = N // 8
    for i in range(slices):
        sl = kit.box(f"slice{i}", (0.3, 2.4, 1.8), smooth=False)
        link(sl)
        m = material(f"sand{i}", (0, 0, 0), rough=0.95)
        nt = m.node_tree
        wave = nt.nodes.new("ShaderNodeTexWave")
        wave.bands_direction = "Z"
        wave.inputs["Scale"].default_value = 1.4
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.interpolation = "CONSTANT"
        for k, c in enumerate(cols):
            e = ramp.color_ramp.elements[k] if k < 2 else ramp.color_ramp.elements.new(k / len(cols))
            e.position, e.color = k / len(cols), (*kit.srgb(c), 1)
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 180
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.3
        nt.links.new(wave.outputs["Fac"], ramp.inputs[0])
        nt.links.new(ramp.outputs[0], nt.nodes["Principled BSDF"].inputs["Base Color"])
        nt.links.new(noise.outputs[0], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], nt.nodes["Principled BSDF"].inputs["Normal"])
        assign(sl, m)
        for f in range(0, N + 1, 2):
            pos = (i * 0.3 - (f / N) * 8 * 0.3) % (slices * 0.3) - 1.0     # conveyor: one slice per cut
            fall = 0.0
            if pos < 0:
                fall = min(1, -pos / 0.3)
            _key(sl, f + 1, loc=(pos - 0.15 * fall, 0, 0.9 - 0.75 * fall * fall * 0 + (-0.0)), rot=(0, math.radians(-88 * fall), 0))
    for f in range(0, N + 1, 2):
        ph = (f % per) / per
        z = 2.7 - 1.9 * math.sin(math.pi * min(1, ph / 0.6)) if ph < 0.6 else 2.7
        _key(knife, f + 1, loc=(-1.0, 0, z))
        _key(handle, f + 1, loc=(-1.0, -1.9, z + 0.5))
    return (-6.5, -7.0, 4.2), (0.3, 0, 0.9), 45


def dominos_wave():
    _stage()
    n = 60
    cols = _palette(n, 0.8, 1.0)
    for i in range(n):
        a = i / n * 2 * math.pi * 1.0
        r = 3.6
        d = kit.box(f"dom{i}", (0.12, 0.6, 1.2), smooth=False)
        link(d)
        kit.mod(d, "BEVEL", width=0.03, segments=2)
        assign(d, _glossy(f"dom{i}", cols[i]))
        for f in range(0, N + 1, 2):
            ph = (f / N * 2 - i / n * 2) % 2.0                  # two waves per loop
            tilt = 70 * max(0, math.sin(math.pi * min(1, ph / 0.6))) if ph < 0.6 else 0
            _key(d, f + 1, loc=(r * math.cos(a), r * math.sin(a), 0.6), rot=(0, math.radians(tilt), a))
    return (0, -10.5, 7.5), (0, 0, 0.3), 40


def plinko():
    _stage(bg=(10, 10, 14))
    rnd = random.Random(5)
    peg_m = material("peg", (240, 240, 250), metal=1.0, rough=0.1)
    rows = 9
    for r in range(rows):
        for c in range(r + 3):
            p = kit.cylinder(f"peg{r}_{c}", 0.07, 0.6)
            p.location, p.rotation_euler = ((c - (r + 2) / 2) * 0.7, 0, 7 - r * 0.7), (math.radians(90), 0, 0)
            link(p)
            assign(p, peg_m)
    back = kit.plane("board", 10, 10, loc=(0, 0.35, 4.5))
    assign(back, material("board", (20, 22, 30), rough=0.5))
    cols = _palette(6, 0.8, 1.0, 0.1)
    for b in range(7):
        wall = kit.box(f"bin{b}", (0.06, 0.6, 1.2), smooth=False)
        wall.location = ((b - 3) * 1.0, 0, 0.6)
        link(wall)
        assign(wall, emission(f"binled{b}", (255, 214, 10), 4))
    balls = 24
    for j in range(balls):
        m = sphere(f"pball{j}", 0.17)
        link(m)
        assign(m, material(f"pball{j}", cols[j % 6], rough=0.05, coat=1.0))
        path = [0.0]
        for r in range(rows):
            path.append(path[-1] + rnd.choice((-0.35, 0.35)))
        start = j * N / balls
        for f in range(0, N + 1, 2):
            local = (f - start) % N
            u = local / (N * 0.45)
            if u > 1:
                z = 0.25
                x = path[-1]
            else:
                k = u * rows
                i0 = int(k)
                fr = k - i0
                x = path[min(i0, rows)] * (1 - fr) + path[min(i0 + 1, rows)] * fr
                z = 7.4 - u * 7.0 + 0.25 * math.sin(math.pi * fr)
            hide = local > N * 0.7
            _key(m, f + 1, loc=(x, -0.05, z if not hide else -5))
    return (0, -12, 4.2), (0, 0, 3.9), 40


def neon_runner():
    _stage(bg=(4, 4, 10), floor=(6, 6, 12))
    seg_len, segs = 4.0, 14
    speed = seg_len * 4 / LOOP
    track_m = material("track", (20, 20, 30), rough=0.2, coat=0.6)
    edge = emission("edge", (255, 214, 10), 8)
    edge2 = emission("edge2", (255, 64, 84), 8)
    ball = sphere("runner", 0.45)
    ball.location = (0, 0, 0.75)
    link(ball)
    assign(ball, material("runner_m", (60, 230, 255), rough=0.05, coat=1.0, emit=(60, 230, 255), emit_strength=1.5))
    rnd = random.Random(2)
    objs = []
    for s in range(segs):
        t = kit.box(f"tile{s}", (2.6, seg_len - 0.1, 0.3), smooth=False)
        t.location = (0, s * seg_len, 0.15)
        link(t)
        assign(t, track_m)
        objs.append(t)
        for side in (-1, 1):
            e = kit.box(f"edge{s}{side}", (0.08, seg_len - 0.1, 0.08), smooth=False)
            e.location = (side * 1.3, s * seg_len, 0.34)
            link(e)
            assign(e, edge if s % 2 else edge2)
            objs.append(e)
        if s % 2 == 1:
            ob = kit.box(f"obst{s}", (0.8, 0.5, 0.7), smooth=False)
            ob.location = (rnd.choice((-0.7, 0.7)), s * seg_len, 0.65)
            link(ob)
            assign(ob, emission(f"obst{s}", (255, 64, 84) if s % 4 == 1 else (92, 236, 150), 3))
            objs.append(ob)
    for o in objs:
        y0 = o.location.y
        for f in range(0, N + 1, 2):
            _key(o, f + 1, loc=(o.location.x, (y0 - speed * f / FPS) % (segs * seg_len) - seg_len * 2, o.location.z))
    lanes = {}
    for o in objs:
        if o.name.startswith("obst"):
            lanes[o.name] = o.location.x
    for f in range(0, N + 1, 2):
        x = 0.0
        for o in objs:
            if o.name.startswith("obst"):
                y = (o.location.y if False else 0)
        # dodge: weave with the obstacle pattern
        x = 0.7 * math.sin(2 * math.pi * f / N * 4 + 0.5)
        _key(ball, f + 1, loc=(x, 0, 0.75 + 0.25 * abs(math.sin(2 * math.pi * f / N * 8))), rot=(-f * 0.25, 0, 0))
    return (0, -6.5, 3.2), (0, 6, 0.4), 32


def ring_stack():
    _stage()
    peg = kit.cylinder("peg", 0.18, 3.4)
    peg.location = (0, 0, 1.7)
    link(peg)
    assign(peg, material("pegm", (240, 220, 180), rough=0.5))
    base = kit.cylinder("base", 1.6, 0.3)
    base.location = (0, 0, 0.15)
    link(base)
    assign(base, material("basem", (255, 214, 10), rough=0.4, coat=0.5))
    k = 8
    cols = _palette(k, 0.75, 1.0)
    import bmesh
    for i in range(k):
        bm = bmesh.new()
        bmesh.ops.create_circle(bm, cap_ends=False, segments=48, radius=1.3 - i * 0.1)
        me = bpy.data.meshes.new(f"ring{i}")
        bm.to_mesh(me)
        bm.free()
        ring = bpy.data.objects.new(f"ring{i}", me)
        link(ring)
        kit.mod(ring, "SKIN")
        ring.data.skin_vertices[0].data.foreach_set("radius", [0.16, 0.16] * len(ring.data.vertices))
        kit.subsurf(ring, 2)
        assign(ring, material(f"ringm{i}", cols[i], rough=0.1, coat=1.0, sss=0.3))
        land = 0.45 + i * 0.36
        drop_at = i * (N * 0.7 / k)
        for f in range(0, N + 1, 2):
            if f < drop_at:
                z = 8
            elif f < drop_at + 12:
                u = (f - drop_at) / 12
                z = 8 - (8 - land) * u * u
            elif f < N * 0.85:
                z = land + 0.12 * math.exp(-(f - drop_at - 12) / 3) * abs(math.sin((f - drop_at) * 0.8))
            else:
                u = (f - N * 0.85) / (N * 0.15)
                z = land - 9 * u * u
            _key(ring, f + 1, loc=(0, 0, z), rot=(0, 0, f * 0.02 * (1 if i % 2 else -1)))
    return (0, -8.5, 4.6), (0, 0, 1.9), 42


def pendulum_wave():
    _stage(bg=(8, 8, 12))
    n = 15
    cols = _palette(n, 0.7, 1.0)
    bar = kit.box("bar", (0.2, 9.5, 0.2), smooth=False)
    bar.location = (0, 0, 6)
    link(bar)
    assign(bar, material("barm", (200, 204, 212), metal=1.0, rough=0.2))
    for i in range(n):
        y = -4.2 + i * 0.6
        L = 3.0 + i * 0.12
        bob = sphere(f"bob{i}", 0.24)
        link(bob)
        assign(bob, material(f"bob{i}", cols[i], rough=0.05, coat=1.0, emit=cols[i], emit_strength=0.6))
        string = kit.cylinder(f"str{i}", 0.012, 1.0)
        link(string)
        assign(string, material("strm", (240, 240, 240), rough=0.3))
        cycles_ = 8 + i                                  # integer swings per loop: the pattern repeats exactly
        for f in range(0, N + 1, 2):
            th = math.radians(32) * math.cos(2 * math.pi * cycles_ * f / N)
            x, z = L * math.sin(th), 6 - L * math.cos(th)
            _key(bob, f + 1, loc=(x, y, z))
            _key(string, f + 1, loc=(x / 2, y, (6 + z) / 2), rot=(0, -th, 0), scale=(1, 1, L))
    return (9.5, -6.5, 4.2), (0, 0, 3.6), 38


CLIPS = {f.__name__: f for f in (marble_spiral, press_crush, sand_slice, dominos_wave, plinko, neon_runner, ring_stack, pendulum_wave)}


def render(name: str, out: Path, samples: int = 12, frames: int | None = None):
    kit.reset()
    sc = kit.cycles(samples, RES)
    sc.render.fps = FPS
    sc.frame_start, sc.frame_end = 1, frames or N
    cam_loc, target, lens = CLIPS[name]()
    for o in bpy.data.objects:                      # linear keys: constant speed, seamless loops
        if o.animation_data and o.animation_data.action:
            act = o.animation_data.action
            curves = getattr(act, "fcurves", None)
            if curves is None:
                curves = [fc for layer in act.layers for strip in layer.strips for bag in strip.channelbags for fc in bag.fcurves]
            for fc in curves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"
    sc.camera = kit.camera("cam", cam_loc, target, lens)
    sc.render.use_motion_blur = True
    sc.render.motion_blur_shutter = 0.4
    tmp = out / f"_{name}"
    tmp.mkdir(parents=True, exist_ok=True)
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.image_settings.quality = 92
    sc.render.filepath = str(tmp / "f_")
    bpy.ops.render.render(animation=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", str(tmp / "f_%04d.jpg"),
                    "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                    str(out / f"{name}.mp4")], check=True)
    for p in tmp.glob("*.jpg"):
        p.unlink()
    tmp.rmdir()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clip", required=True)
    ap.add_argument("--out", default="assets/satisfying3d")
    ap.add_argument("--samples", type=int, default=12)
    ap.add_argument("--frames", type=int, default=None)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    render(a.clip, out, a.samples, a.frames)


if __name__ == "__main__":
    main()
