"""v2 cast: AI-generated cartoon models (FLUX concept -> Hunyuan3D GLB), staged in the v2 newsroom.

Each character is one textured mesh with a painted face, so the face is animated as 2.5D overlays:
eye/mouth landmarks are picked once on a canonical front render (LANDMARKS, pixel coords at 640x640),
ray-cast onto the mesh to get 3D points, then projected into every camera. The compositor draws
blinks (skin-coloured lids) and a talking mouth (dark opening sized by voice level) at those points,
plus a squash-and-bounce on the whole body driven by the voice.

    python -m ddl.render3d.glbcast --models DIR --out assets/3d/v2 [--keys a b] [--samples 64] [--plates] [--group]
"""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import bpy
from mathutils import Vector

from . import kit, studio_v2
from .bake import _bbox_px, _border, _project, _render, _vis

# canonical 640x640 front render (see _canon_cam): eyes (x, y, r) or None when hidden behind
# sunglasses; mouth (x, y, w) or None when the mouth is a beak/whistle (body bounce only).
LANDMARKS = {
    "gavelini": {"eyes": [(292, 279, 14), (349, 279, 14)], "mouth": (321, 347, 34)},
    "phishino": {"eyes": [(282, 226, 26), (359, 226, 26)], "mouth": (330, 264, 56)},
    "velvetto": {"eyes": [(279, 262, 12), (356, 262, 12)], "mouth": (325, 302, 34)},
    "tonno": {"eyes": [(285, 255, 15), (354, 255, 15)], "mouth": (325, 300, 64)},
    "perla": {"eyes": [(268, 288, 17), (369, 288, 17)], "mouth": (320, 322, 26)},
    "flamingotti": {"eyes": None, "mouth": None},
    "vaultazzo": {"eyes": [(295, 230, 14), (348, 230, 14)], "mouth": (320, 264, 30)},
    "firewallo": {"eyes": None, "mouth": (320, 350, 48)},
    "bitcoino": {"eyes": [(283, 283, 17), (354, 283, 17)], "mouth": (318, 316, 26)},
    "bananino": {"eyes": [(295, 278, 15), (355, 278, 15)], "mouth": (328, 345, 48)},
    "unicornio": {"eyes": None, "mouth": (319, 352, 30)},
    "patatino": {"eyes": [(275, 300, 20), (365, 300, 20)], "mouth": (320, 364, 48)},
    "kettlebello": {"eyes": [(293, 278, 14), (348, 278, 14)], "mouth": None},
}
ORDER = list(LANDMARKS)
HEIGHT = 4.3          # world units, top of head to feet
TOP_Z = 4.0           # head top; legs end up hidden behind the desk

CAMS = {
    "solo": ((1920, 1080), (1.2, -12.0, 3.6), (1.5, 0, 2.3), 46),
    "p_solo": ((1080, 1920), (0, -11.0, 2.4), (0, 0, 2.0), 40),
    "group": ((1920, 1080), (0, -19.5, 4.2), (0, 2.0, 1.6), 30),
    "p_group": ((1080, 1920), (0, -22.0, 5.0), (0, 2.0, 1.2), 30),
}


def _import(path: Path, key: str):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH"]
    root = kit.empty(f"{key}_root")
    for o in new:
        if o.parent is None:
            o.parent = root
    bpy.context.view_layer.update()
    return root, meshes


def _bounds(meshes):
    mn, mx = Vector((1e9,) * 3), Vector((-1e9,) * 3)
    for o in meshes:
        for c in o.bound_box:
            w = o.matrix_world @ Vector(c)
            mn, mx = Vector(map(min, mn, w)), Vector(map(max, mx, w))
    return mn, mx


def _canon_cam(mn, mx):
    """Same framing as the preview renders the landmarks were picked on."""
    ctr, size = (mn + mx) / 2, max(mx - mn)
    loc = ctr + Vector((0, -size * 2.6, size * 0.15))
    return loc, (ctr - loc).to_track_quat("-Z", "Y"), 50.0


def _landmarks_3d(meshes, key):
    """Ray-cast the 2D landmarks onto the mesh (in the raw import pose)."""
    lm = LANDMARKS[key]
    mn, mx = _bounds(meshes)
    loc, rot, lens = _canon_cam(mn, mx)
    sensor = 36.0
    fwd = rot @ Vector((0, 0, -1))
    right = rot @ Vector((1, 0, 0))
    up = rot @ Vector((0, 1, 0))
    dg = bpy.context.evaluated_depsgraph_get()
    sc = bpy.context.scene

    def cast(px, py):
        nx, ny = (px / 640 - 0.5) * sensor / lens, (0.5 - py / 640) * sensor / lens
        d = (fwd + right * nx + up * ny).normalized()
        hit, p, *_ = sc.ray_cast(dg, loc, d)
        if not hit:       # fall back to the bbox front plane
            t = (mn.y - loc.y) / d.y
            p = loc + d * t
        return p

    def span(px, py, half):   # world length of `half` pixels at that point
        a, b = cast(px - half, py), cast(px + half, py)
        return (a - b).length / 2

    out = {"eyes": None, "mouth": None}
    if lm["eyes"]:
        out["eyes"] = [(cast(x, y), span(x, y, r)) for x, y, r in lm["eyes"]]
    if lm["mouth"]:
        x, y, w = lm["mouth"]
        out["mouth"] = (cast(x, y), span(x, y, w / 2))
    return out


def place(path: Path, key: str, x=0.0, y=0.0, turn=0.0, height=HEIGHT, top=TOP_Z):
    root, meshes = _import(path, key)
    lm = _landmarks_3d(meshes, key)
    mn, mx = _bounds(meshes)
    s = height / (mx.z - mn.z)
    # world transform for raw points: p' = R(turn) * (s * (p - anchor)) + target
    anchor = Vector(((mn.x + mx.x) / 2, (mn.y + mx.y) / 2, mx.z))
    root.scale = (s, s, s)
    root.rotation_euler = (0, 0, math.radians(turn))
    rot = root.rotation_euler.to_matrix()
    root.location = Vector((x, y, top)) - rot @ (anchor * s)
    bpy.context.view_layer.update()
    tf = lambda p: rot @ (p * s) + root.location
    lm_w = {"eyes": [(tf(p), r * s) for p, r in lm["eyes"]] if lm["eyes"] else None,
            "mouth": (tf(lm["mouth"][0]), lm["mouth"][1] * s) if lm["mouth"] else None}
    for o in meshes:   # punchier toy look: a bit of clearcoat on the baked texture
        for slot in o.material_slots:
            m = slot.material
            if m and m.use_nodes and "Principled BSDF" in m.node_tree.nodes:
                b = m.node_tree.nodes["Principled BSDF"]
                b.inputs["Roughness"].default_value = 0.45
                if "Coat Weight" in b.inputs:
                    b.inputs["Coat Weight"].default_value = 0.25
    return root, meshes, lm_w


def _px_len(cam, p, r, res):
    a, b = _project(cam, [p, p + Vector((r, 0, 0))], res)
    return math.dist(a, b)


def _setup(samples):
    kit.reset()
    sc = kit.cycles(samples, (1920, 1080))
    sets = studio_v2.build(Path("/tmp/dd_tex"))
    set_objs = list(sc.objects)
    for o in set_objs:                  # standing cast: no chairs
        if o.name.startswith("chair"):
            o.hide_render = True
    return sc, sets, set_objs


def _camera(name, sc):
    res, loc, target, lens = CAMS[name]
    sc.render.resolution_x, sc.render.resolution_y = res
    cam = kit.camera(f"cam_{name}", loc, target, lens)
    sc.camera = cam
    return cam, res


SURFACES = ["screen_main_img", "screen_l_img", "screen_r_img"] + [f"desk_panel{i}" for i in range(9)]


def _quad(obj):
    """World corners TL, TR, BR, BL of a screen plane or a desk panel's front face (local -Y)."""
    bb = [Vector(c) for c in obj.bound_box]
    mn = Vector((min(v.x for v in bb), min(v.y for v in bb), min(v.z for v in bb)))
    mx = Vector((max(v.x for v in bb), max(v.y for v in bb), max(v.z for v in bb)))
    if mx.z - mn.z < 1e-4:          # kit.plane: lies in local XY, stood up by its rotation
        loc = [(mn.x, mx.y, 0), (mx.x, mx.y, 0), (mx.x, mn.y, 0), (mn.x, mn.y, 0)]
    elif mx.y - mn.y < 1e-4:
        loc = [(mn.x, 0, mx.z), (mx.x, 0, mx.z), (mx.x, 0, mn.z), (mn.x, 0, mn.z)]
    else:
        loc = [(mn.x, mn.y, mx.z), (mx.x, mn.y, mx.z), (mx.x, mn.y, mn.z), (mn.x, mn.y, mn.z)]
    return [obj.matrix_world @ Vector(c) for c in loc]


def surfaces(cam, res):
    """Every animatable surface (screens, desk front panels) as 4 pixel corners in this camera."""
    bpy.context.view_layer.update()
    out = {}
    for name in SURFACES:
        o = bpy.data.objects.get(name)
        if o is None:
            continue
        out[name.replace("_img", "")] = [[round(v, 1) for v in p] for p in _project(cam, _quad(o), res)]
    return out


def plates(out: Path, samples: int):
    sc, sets, set_objs = _setup(samples)
    for name in ("solo", "p_solo"):
        cam, res = _camera(name, sc)
        sc.render.film_transparent = False
        _border(None, res)
        (out / name).mkdir(parents=True, exist_ok=True)
        _render(out / name / "plate.jpg", "jpg")
        (out / name / "surfaces.json").write_text(json.dumps(surfaces(cam, res)))
        print("[glbcast] plate", name, flush=True)


def characters(models: Path, out: Path, keys, samples: int):
    sc, sets, set_objs = _setup(samples)
    for key in keys:
        t0 = time.time()
        root, meshes, lm = place(models / f"{key}.glb", key)
        for name in ("solo", "p_solo"):
            cam, res = _camera(name, sc)
            sc.render.film_transparent = True
            _vis(set_objs, camera=False)
            _vis(sets["desk"], camera=True, holdout=True)
            box = _bbox_px(cam, meshes, res, pad=30)
            _border(box, res)
            (out / name).mkdir(parents=True, exist_ok=True)
            _render(out / name / f"{key}.webp", "webp")
            info = {"size": list(res), "box": box, "eyes": None, "mouth": None}
            if lm["eyes"]:
                info["eyes"] = [[*map(lambda v: round(v, 1), _project(cam, [p], res)[0]), round(_px_len(cam, p, r, res), 1)]
                                for p, r in lm["eyes"]]
            if lm["mouth"]:
                p, w = lm["mouth"]
                info["mouth"] = [*map(lambda v: round(v, 1), _project(cam, [p], res)[0]), round(_px_len(cam, p, w, res) * 2, 1)]
            (out / name / f"{key}.json").write_text(json.dumps(info))
            _vis(set_objs, camera=True)
            _vis(sets["desk"], camera=True, holdout=False)
        for o in list(root.children_recursive) + [root]:
            bpy.data.objects.remove(o, do_unlink=True)
        print(f"[glbcast] {key}: {time.time() - t0:.0f}s", flush=True)


def group(models: Path, out: Path, samples: int):
    """All 13 around the desk: a front row of 5 flanking it, 8 on a riser behind."""
    sc, sets, set_objs = _setup(samples)
    back = ORDER[:8]
    front = ORDER[8:]
    spots = []
    for i, k in enumerate(back):
        x = (i - 3.5) * 3.1
        spots.append((k, x, 5.0 + 0.6 * abs(i - 3.5), 4.6, -x * 1.5))
    for i, k in enumerate(front):
        x = [-9.5, -6.2, 6.2, 9.5, 0.0][i]
        y = -1.0 if x else 1.6
        spots.append((k, x, y, 3.2 if x else 2.4, -x * 2.0))
    cast_objs = []
    for k, x, y, top, turn in spots:
        root, meshes, _ = place(models / f"{k}.glb", k, x=x, y=y, turn=turn, top=top, height=4.6)
        cast_objs += meshes
    for name in ("group", "p_group"):
        cam, res = _camera(name, sc)
        _border(None, res)
        (out / name).mkdir(parents=True, exist_ok=True)
        sc.render.film_transparent = False
        _render(out / name / "group.jpg", "jpg")
        # cast-only layer: its alpha masks the animated screens so they stay behind the cast
        sc.render.film_transparent = True
        _vis(set_objs, camera=False)
        _vis(sets["desk"], camera=True, holdout=True)
        _render(out / name / "cast.webp", "webp")
        _vis(set_objs, camera=True)
        _vis(sets["desk"], camera=True, holdout=False)
        (out / name / "surfaces.json").write_text(json.dumps(surfaces(cam, res)))
        print("[glbcast] group", name, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--keys", nargs="*", default=ORDER)
    ap.add_argument("--samples", type=int, default=64)
    ap.add_argument("--plates", action="store_true")
    ap.add_argument("--group", action="store_true")
    a = ap.parse_args()
    if a.plates:
        plates(a.out, a.samples)
    elif a.group:
        group(a.models, a.out, a.samples)
    else:
        characters(a.models, a.out, a.keys, a.samples)
