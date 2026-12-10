"""Pre-render the 3D studio into compositing layers (run offline or in Actions with the `bpy` package).

    python -m ddl.render3d.bake --out assets/3d --plates            # set plates for every camera
    python -m ddl.render3d.bake --out assets/3d --chars lockarella  # one character's layers

Layout (per camera):
  <cam>/plate.jpg                                   the set, chairs for that camera's seats
  <cam>/<char>@<seat>_body.webp                     body, desk cut out, cropped
  <cam>/<char>@<seat>_head_<eyes>_<mouth>.webp      every face pose, cropped
  <cam>/<char>@<seat>.json                          crop boxes + neck pivot in frame pixels
Seats: L and R for two-shots (any pair of characters can share the desk), C for solo shots.
The 2D compositor (ddl.render.set3d) stacks these per frame for lip-sync and blinks.
"""
from __future__ import annotations

import argparse
import itertools
import json
import time
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

from . import kit, studio3d
from .cast3d import CAST
from .hosts3d import EYES, MOUTHS

HX = studio3d.HOST_X
SEATS = {"L": (-HX, -8), "R": (HX, 8), "C": (0.0, 0)}

# name: (resolution, camera location, look-at, lens, seats)
CAMS = {
    "wide": ((1920, 1080), (0, -13.5, 4.4), (0, 0, 2.55), 40, ("L", "R")),
    "solo": ((1920, 1080), (1.2, -12.0, 4.3), (1.5, 0, 2.7), 50, ("C",)),
    "p_wide": ((1080, 960), (0, -11.0, 4.8), (0, 0, 2.6), 30, ("L", "R")),
    "p_solo": ((1080, 960), (0, -9.2, 4.1), (0, 0, 2.85), 58, ("C",)),
}


def _project(cam, pts, res):
    sc = bpy.context.scene
    out = []
    for p in pts:
        c = world_to_camera_view(sc, cam, Vector(p))
        out.append((c.x * res[0], (1 - c.y) * res[1]))
    return out


def _bbox_px(cam, objs, res, pad=24):
    dg = bpy.context.evaluated_depsgraph_get()
    pts = []
    for o in objs:
        if o.type not in ("MESH", "CURVE"):
            continue
        ev = o.evaluated_get(dg)
        pts += [ev.matrix_world @ Vector(c) for c in ev.bound_box]
    px = _project(cam, pts, res)
    xs, ys = [p[0] for p in px], [p[1] for p in px]
    return [max(0, int(min(xs)) - pad), max(0, int(min(ys)) - pad), min(res[0], int(max(xs)) + pad), min(res[1], int(max(ys)) + pad)]


def _border(box, res):
    r = bpy.context.scene.render
    if box is None:
        r.use_border = False
        return
    r.use_border, r.use_crop_to_border = True, True
    r.border_min_x, r.border_max_x = box[0] / res[0], box[2] / res[0]
    r.border_min_y, r.border_max_y = 1 - box[3] / res[1], 1 - box[1] / res[1]


def _vis(objs, camera=True, holdout=False):
    for o in objs:
        o.visible_camera = camera
        o.is_holdout = holdout


def _render(path, fmt):
    s = bpy.context.scene.render.image_settings
    if fmt == "jpg":
        s.file_format, s.color_mode, s.quality = "JPEG", "RGB", 92
    else:
        s.file_format, s.color_mode, s.quality = "WEBP", "RGBA", 90
    kit.render(path)


def _setup(samples):
    kit.reset()
    sc = kit.cycles(samples, (1920, 1080))
    sets = studio3d.build(Path("/tmp/dd_tex"))
    set_objs = list(sc.objects)
    chairs = {k: next(o for o in set_objs if o.name == f"chair{x:+.2f}") for k, (x, _) in SEATS.items()}
    return sc, sets, set_objs, chairs


def _camera(name, sc):
    res, loc, target, lens, seats = CAMS[name]
    sc.render.resolution_x, sc.render.resolution_y = res
    foc = kit.empty(f"focus_{name}", (target[0], -0.8, 3.0))
    cam = kit.camera(f"cam_{name}", loc, target, lens, dof_target=foc, fstop=0.4)
    sc.camera = cam
    return cam, res, seats


def plates(out: Path, samples: int):
    sc, sets, set_objs, chairs = _setup(samples)
    for name in CAMS:
        cam, res, seats = _camera(name, sc)
        for k, ch in chairs.items():
            ch.hide_render = k not in seats
        sc.render.film_transparent = False
        _border(None, res)
        (out / name).mkdir(parents=True, exist_ok=True)
        _render(out / name / "plate.jpg", "jpg")
        print(f"[bake] plate {name}", flush=True)


def character(out: Path, key: str, samples: int, quick: bool, cams: list[str]):
    sc, sets, set_objs, chairs = _setup(samples)
    eyes = ["open"] if quick else ["open", "half", "closed"]   # half = blinks and the SUS squint
    mouths = ["rest", "a_small"] if quick else list(MOUTHS)
    for name in cams:
        cam, res, seats = _camera(name, sc)
        for seat in seats:
            t0 = time.time()
            x, turn = SEATS[seat]
            ch = CAST[key]((x, 0, 0), turn=turn)
            for k, c in chairs.items():
                c.hide_render = k != seat
            sc.render.film_transparent = True
            _vis(set_objs, camera=False)               # the set lights and shadows them but is not seen
            _vis(sets["desk"], camera=True, holdout=True)  # the desk cuts them off
            stem = out / name / f"{key}@{seat}"
            stem.parent.mkdir(parents=True, exist_ok=True)
            ch.pose()
            _vis(ch.body_parts, camera=True)
            _vis(ch.head_parts + ch.mouth_objs, camera=False)
            body = _bbox_px(cam, ch.body_parts, res)
            _border(body, res)
            _render(Path(f"{stem}_body.webp"), "webp")
            _vis(ch.body_parts, camera=False)
            head = _bbox_px(cam, ch.head_parts, res, pad=40)
            neck = _project(cam, [ch.head.matrix_world @ Vector((0, 0, -0.95))], res)[0]
            _border(head, res)
            for e, m in itertools.product(eyes, mouths):
                ch.pose(eyes=e, mouth=m)
                _vis(ch.head_parts + ch.mouth_objs, camera=True)
                _render(Path(f"{stem}_head_{e}_{m}.webp"), "webp")
            Path(f"{stem}.json").write_text(json.dumps({"size": list(res), "body": body, "head": head,
                                                        "pivot": [round(neck[0], 1), round(neck[1], 1)]}))
            for o in ch.body_parts + ch.head_parts + ch.mouth_objs + [ch.root, ch.head]:
                bpy.data.objects.remove(o, do_unlink=True)
            print(f"[bake] {key}@{seat} {name}: {time.time() - t0:.0f}s", flush=True)


# The whole cast around one big round desk (a horseshoe open to camera), for "Meet the team" and thumbnails.
ROUND_VIEWS = {
    "round_wide": ((1920, 1080), (0, -16.0, 9.5), (0, 12.0, 0.8), 30),
    "round_low": ((1920, 1080), (0, -9.0, 4.5), (0, 18.0, 2.0), 30),
    "round_tall": ((1080, 1920), (0, -8.0, 13.0), (0, 13.0, 0.5), 22),
}


def roundtable(out: Path, samples: int):
    import math
    sc, sets, set_objs, chairs = _setup(samples)
    keep = {"floor", "floor_ring", "led_wall", "wall_header"}
    for o in set_objs:
        if o.type == "LIGHT" or o.name in keep:
            continue
        o.hide_render = True
    for o in set_objs:                      # push the video wall back behind the big table
        if o.name in ("led_wall", "wall_header"):
            o.location.y += 24
            o.scale = (1.5, 1.5, 1.0)
    cy, rad = 14.0, 13.0
    desk_m = kit.material("round_desk", (245, 245, 248), rough=0.2, coat=0.8)
    front_m = kit.material("round_desk_front", (24, 24, 30), rough=0.4)
    led = kit.emission("round_led", (255, 214, 10), 8)
    top = kit.cylinder("round_top", rad - 1.3, 0.16, seg=128)
    top.location = (0, cy, studio3d.DESK_TOP)
    kit.link(top); kit.assign(top, desk_m)
    hole = kit.cylinder("round_hole", rad - 4.3, 0.2, seg=128)
    hole.location = top.location
    kit.link(hole); kit.assign(hole, front_m)
    skirt = kit.cylinder("round_skirt", rad - 1.45, studio3d.DESK_TOP - studio3d.FLOOR_Z, seg=128)
    skirt.location = (0, cy, (studio3d.DESK_TOP + studio3d.FLOOR_Z) / 2)
    kit.link(skirt); kit.assign(skirt, front_m)
    ring = kit.tube("round_led_ring", [((rad - 1.32) * math.cos(a), cy + (rad - 1.32) * math.sin(a), studio3d.DESK_TOP - 0.12)
                                       for a in [2 * math.pi * i / 128 for i in range(128)]], 0.05, closed=True)
    kit.link(ring); kit.assign(ring, led)
    from .. import ROOT
    from PIL import Image as _I
    logo_p = ROOT / "assets" / "brand" / "logo-lockup.png"
    if logo_p.exists():
        lw, lh = _I.open(logo_p).size
        lg = kit.plane("round_logo", 12.0, 12.0 * lh / lw, loc=(0, cy, studio3d.DESK_TOP + 0.12), rot=(math.radians(-90), 0, 0))
        kit.assign(lg, kit.image_alpha_emission("round_logo", str(logo_p), 2.0))
    keys = list(CAST)
    n = len(keys)
    for i, key in enumerate(keys):
        a = math.radians(-130 + 260 * i / (n - 1))          # horseshoe: the gap faces the camera
        x, y = rad * math.sin(a), cy + rad * math.cos(a)
        tx, ty = 0.0, cy - 6.0                              # everyone turns toward the open side
        turn = math.degrees(math.atan2(tx - x, -(ty - y)))
        CAST[key]((x, y, 0), turn=turn).pose(mouth="rest")
    kit.area_light("round_key", (0, -6, 16), (0, cy, 0), 9000, 14, (255, 248, 240))
    kit.area_light("round_back", (0, cy + 16, 12), (0, cy, 2), 6000, 12, (150, 180, 255))
    kit.area_light("round_l", (-18, cy - 4, 9), (0, cy, 2), 3500, 8, (255, 214, 120))
    kit.area_light("round_r", (18, cy - 4, 9), (0, cy, 2), 3500, 8, (255, 120, 150))
    (out / "round").mkdir(parents=True, exist_ok=True)
    for name, (res, loc, target, lens) in ROUND_VIEWS.items():
        sc.render.resolution_x, sc.render.resolution_y = res
        sc.render.film_transparent = False
        _border(None, res)
        cam = kit.camera(f"cam_{name}", loc, target, lens, dof_target=None, fstop=8.0)
        sc.camera = cam
        _render(out / "round" / f"{name}.jpg", "jpg")
        print(f"[bake] {name}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="assets/3d")
    ap.add_argument("--plates", action="store_true")
    ap.add_argument("--roundtable", action="store_true")
    ap.add_argument("--chars", default="")
    ap.add_argument("--cams", default=",".join(CAMS))
    ap.add_argument("--samples", type=int, default=40)
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    if a.plates:
        plates(out, a.samples)
    if a.roundtable:
        roundtable(out, a.samples)
    for key in filter(None, a.chars.split(",")):
        character(out, key, a.samples, a.quick, a.cams.split(","))


if __name__ == "__main__":
    main()
