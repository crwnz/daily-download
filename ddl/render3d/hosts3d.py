"""Ava and Max as stylised 3D cartoon characters (original designs, built from primitives).

Units: the head has radius ~1. A host is built around an empty at its desk spot,
facing -Y (towards the cameras). Face parts that change (eyelids, brows, mouth)
are kept as separate objects so the renderer can swap poses without rebuilding.
"""
from __future__ import annotations

import math

from mathutils import Vector

from . import kit
from .kit import assign, link, material, mod, shrinkwrap, sphere, subsurf, tube

MINT = (124, 240, 190)
WHITE = (246, 246, 242)

LOOKS = {
    "ava": dict(skin=(236, 186, 152), hair=(70, 40, 30), blazer=(30, 128, 110), shirt=(246, 244, 238),
                tie=None, lips=(196, 92, 98), iris=(110, 70, 42), style="bob", brow=(70, 42, 32)),
    "max": dict(skin=(176, 118, 86), hair=(32, 26, 24), blazer=(34, 48, 88), shirt=(214, 230, 246),
                tie=MINT, lips=(150, 84, 72), iris=(64, 42, 28), style="short", brow=(30, 24, 22)),
}

HEAD_Z = 3.15
MOUTHS = {  # width, open height, smile
    "rest": (0.40, 0.035, 0.07),
    "closed": (0.36, 0.03, 0.02),
    "e": (0.46, 0.12, 0.06),
    "a_small": (0.38, 0.17, 0.03),
    "a_big": (0.42, 0.30, 0.02),
    "o": (0.24, 0.22, 0.0),
}
EYES = {"open": -42, "half": -5, "closed": 78}


def _head_shape(x, y, z):
    # wider cheeks, softer narrower jaw, slightly flatter face
    if z < 0:
        k = 1 - 0.22 * min(1.0, -z) ** 1.3
        x, y = x * k, y * (1 - 0.1 * min(1.0, -z))
    return x * 0.96, y * 0.9, z * 1.02


def _torso_shape(x, y, z):
    # sloped, rounded shoulders; slightly narrower waist; rounder chest
    t = (z + 1.15) / 2.3
    x = x * (0.86 + 0.14 * min(1.0, t * 1.6))
    if t > 0.7:
        z -= 0.55 * (x / 1.15) ** 2 * (t - 0.7) / 0.3
        x *= 1 - 0.12 * (t - 0.7) / 0.3
    y = y * (1 - 0.15 * (x / 1.15) ** 2)
    return x, y, z


def _iris_material(name, iris):
    m = material(name, WHITE, rough=0.15, spec=0.6)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    # distance from the forward (-Y) axis
    vx = nt.nodes.new("ShaderNodeMath"); vx.operation = "MULTIPLY"
    vz = nt.nodes.new("ShaderNodeMath"); vz.operation = "MULTIPLY"
    nt.links.new(sep.outputs["X"], vx.inputs[0]); nt.links.new(sep.outputs["X"], vx.inputs[1])
    nt.links.new(sep.outputs["Z"], vz.inputs[0]); nt.links.new(sep.outputs["Z"], vz.inputs[1])
    add = nt.nodes.new("ShaderNodeMath"); add.operation = "ADD"
    nt.links.new(vx.outputs[0], add.inputs[0]); nt.links.new(vz.outputs[0], add.inputs[1])
    sq = nt.nodes.new("ShaderNodeMath"); sq.operation = "SQRT"
    nt.links.new(add.outputs[0], sq.inputs[0])
    # back half of the eye is plain white: push the distance out when y > 0
    back = nt.nodes.new("ShaderNodeMath"); back.operation = "GREATER_THAN"
    back.inputs[1].default_value = -0.1
    nt.links.new(sep.outputs["Y"], back.inputs[0])
    d2 = nt.nodes.new("ShaderNodeMath"); d2.operation = "ADD"
    nt.links.new(sq.outputs[0], d2.inputs[0]); nt.links.new(back.outputs[0], d2.inputs[1])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.interpolation = "EASE"
    cr.elements[0].position = 0.0
    cr.elements[0].color = (0.005, 0.005, 0.008, 1)
    cr.elements[1].position = 0.62
    cr.elements[1].color = (*kit.srgb(WHITE), 1)
    def stop(p, c):
        e = cr.elements.new(p)
        e.color = (*c, 1)
    ir = kit.srgb(iris)
    stop(0.20, (0.005, 0.005, 0.008))
    stop(0.24, tuple(min(1, v * 1.6) for v in ir))
    stop(0.40, ir)
    stop(0.46, tuple(v * 0.35 for v in ir))
    stop(0.50, kit.srgb(WHITE))
    nt.links.new(d2.outputs[0], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], b.inputs["Base Color"])
    return m


def _mouth_outline(w, h, smile, n=28, grow=0.0):
    pts = []
    h = max(h, 0.028)
    for i in range(n + 1):  # top edge, left to right
        u = -1 + 2 * i / n
        pts.append((u * (w + grow), smile * u * u + h * 0.32 * (1 - u * u) + grow))
    for i in range(1, n):  # bottom edge, right to left
        u = 1 - 2 * i / n
        pts.append((u * (w + grow), smile * u * u - h * 0.68 * (1 - u * u) ** 0.8 - grow))
    return pts


def _d_outline(w, h, n=24):
    """A 'D': straight left side, round right side (centred)."""
    pts = [(-w / 2, -h / 2), (-w / 2, h / 2)]
    r = h / 2
    straight = w - r
    pts.append((-w / 2 + straight, h / 2))
    for i in range(1, n):
        a = math.pi / 2 - math.pi * i / n
        pts.append((-w / 2 + straight + r * math.cos(a), r * math.sin(a)))
    pts.append((-w / 2 + straight, -h / 2))
    return pts


class Host3D:
    def __init__(self, key: str, origin=(0, 0, 0), turn: float = 0.0):
        self.key = key
        L = self.look = LOOKS[key]
        self.root = kit.empty(f"{key}_root", origin)
        self.root.rotation_euler = (0, 0, math.radians(turn))
        self.body_parts = []
        self.head_parts = []
        self.m_skin = material(f"{key}_skin", L["skin"], rough=0.45, sss=0.25, spec=0.35)
        self.m_hair = material(f"{key}_hair", L["hair"], rough=0.35, coat=0.3, spec=0.6)
        self.m_blazer = material(f"{key}_blazer", L["blazer"], rough=0.75, sheen=0.4)
        self.m_shirt = material(f"{key}_shirt", L["shirt"], rough=0.6)
        self.m_mouth = material(f"{key}_mouth", (70, 16, 22), rough=0.6)
        self.m_teeth = material(f"{key}_teeth", (250, 248, 240), rough=0.3)
        self.m_tongue = material(f"{key}_tongue", (190, 80, 90), rough=0.5)
        self.m_lips = material(f"{key}_lips", L["lips"], rough=0.35, sss=0.2)
        self.m_brow = material(f"{key}_brow", L["brow"], rough=0.7)
        self.head = kit.empty(f"{key}_head", (0, 0, HEAD_Z), self.root)
        self._body()
        self._head()

    # ---------------------------------------------------------------- body
    def _add(self, obj, parent, group):
        link(obj, parent)
        group.append(obj)
        return obj

    def _body(self):
        L, r = self.look, self.root
        torso = kit.box(f"{self.key}_torso", (2.3, 1.25, 2.3), deform=_torso_shape)
        torso.location = (0, 0.15, 1.12)
        subsurf(torso, 2)
        assign(torso, self.m_blazer)
        self._add(torso, r, self.body_parts)
        # shirt V and collar, wrapped onto the chest
        shirt = kit.poly(f"{self.key}_shirt", [(-0.3, 2.12), (0.3, 2.12), (0.0, 1.12)], depth=-1.5)
        shrinkwrap(shirt, torso, 0.012)
        assign(shirt, self.m_shirt)
        self._add(shirt, r, self.body_parts)
        for s in (-1, 1):  # lapels
            lap = kit.poly(f"{self.key}_lapel{s}", [(s * 0.30, 2.1), (s * 0.48, 1.95), (s * 0.16, 1.1), (s * 0.03, 1.12)], depth=-1.5)
            shrinkwrap(lap, torso, 0.03)
            assign(lap, material(f"{self.key}_lapel", tuple(int(c * 0.8) for c in L["blazer"]), rough=0.5, sheen=0.3))
            self._add(lap, r, self.body_parts)
        if L["tie"]:
            tie = kit.poly(f"{self.key}_tie", [(-0.09, 2.06), (0.09, 2.06), (0.13, 1.2), (0, 1.08), (-0.13, 1.2)], depth=-1.5)
            shrinkwrap(tie, torso, 0.022)
            assign(tie, material(f"{self.key}_tiem", L["tie"], rough=0.4, sheen=0.2))
            self._add(tie, r, self.body_parts)
        else:
            neck_m = material(f"{self.key}_pendant", (230, 200, 120), metal=1.0, rough=0.25)
            pend = sphere(f"{self.key}_pendant", 0.06)
            pend.location = (0, -0.78, 1.85)
            assign(pend, neck_m)
            self._add(pend, r, self.body_parts)
        neck = kit.cylinder(f"{self.key}_neck", 0.36, 0.8, r2=0.32)
        neck.location = (0, 0.12, 2.4)
        assign(neck, self.m_skin)
        self._add(neck, r, self.body_parts)
        # arms resting forward on the desk
        for s in (-1, 1):
            arm = tube(f"{self.key}_arm{s}", [(s * 1.05, 0.15, 1.85), (s * 1.3, -0.1, 1.2), (s * 1.25, -0.6, 1.02), (s * 0.85, -1.35, 1.08)], 0.3)
            assign(arm, self.m_blazer)
            self._add(arm, r, self.body_parts)
            hand = sphere(f"{self.key}_hand{s}", 0.26, deform=lambda x, y, z: (x * 1.0, y * 1.25, z * 0.7))
            hand.location = (s * 0.72, -1.6, 1.08)
            assign(hand, self.m_skin)
            self._add(hand, r, self.body_parts)
            cuff = kit.cylinder(f"{self.key}_cuff{s}", 0.3, 0.12)
            cuff.location = (s * 0.8, -1.42, 1.08)
            cuff.rotation_euler = (math.radians(90), 0, math.radians(s * 30))
            assign(cuff, self.m_shirt)
            self._add(cuff, r, self.body_parts)

    # ---------------------------------------------------------------- head
    def _head(self):
        L, hd, key = self.look, self.head, self.key
        add = lambda o: self._add(o, hd, self.head_parts)
        skull = sphere(f"{key}_skull", 1.0, 64, 48, deform=_head_shape)
        assign(skull, self.m_skin)
        add(skull)
        self.skull = skull
        blush = material(f"{key}_blush", tuple(min(255, int(c * 1.0 + d)) for c, d in zip(L["skin"], (14, -18, -14))), rough=0.5, sss=0.25)
        for s in (-1, 1):
            ch = kit.poly(f"{key}_cheek{s}", [(s * 0.5 + 0.13 * math.cos(a), -0.2 + 0.08 * math.sin(a)) for a in [math.pi * i / 12 for i in range(24)]], depth=-1.4)
            shrinkwrap(ch, skull, 0.002)
            assign(ch, blush)
            add(ch)
        nose = sphere(f"{key}_nose", 0.13, deform=lambda x, y, z: (x * 1.1, y, z * 1.2))
        nose.location = (0, -0.9, -0.12)
        assign(nose, self.m_skin)
        add(nose)
        if L["style"] == "short":
            for s in (-1, 1):
                ear = sphere(f"{key}_ear{s}", 1.0, deform=lambda x, y, z: (x * 0.1, y * 0.18, z * 0.26))
                ear.location = (s * 0.94, 0.05, -0.02)
                assign(ear, self.m_skin)
                add(ear)
        # eyes
        self.eye_m = _iris_material(f"{key}_eye", L["iris"])
        self.lids = []
        for s in (-1, 1):
            eye = sphere(f"{key}_eye{s}", 1.0)
            eye.location = (s * 0.34, -0.64, 0.14)
            eye.scale = (0.25, 0.25, 0.25)
            assign(eye, self.eye_m)
            add(eye)
            lid = sphere(f"{key}_lid{s}", 1.0, keep=lambda x, y, z: z > -0.01)
            lid.location = eye.location
            lid.scale = (0.272, 0.272, 0.272)
            mod(lid, "SOLIDIFY", thickness=0.08)
            assign(lid, self.m_skin)
            add(lid)
            self.lids.append(lid)
            arc = [math.radians(v) for v in (-4, 35, 90, 145, 184)]
            lash = tube(f"{key}_lash{s}", [(math.cos(a) * 1.02, -math.sin(a) * 1.02, 0.02) for a in arc],
                        0.07 if L["style"] == "bob" else 0.045)
            assign(lash, material(f"{key}_lashm", (20, 14, 12), rough=0.7))
            link(lash, lid)
            self.head_parts.append(lash)
        self.brows = []
        for s in (-1, 1):
            br = tube(f"{key}_brow{s}", [(s * 0.16, 0, 0.0), (s * 0.34, 0, 0.06), (s * 0.52, 0, 0.0)], 0.05)
            br.location = (0, -0.86, 0.47)
            assign(br, self.m_brow)
            add(br)
            self.brows.append(br)
        self._glasses()
        self._hair()
        self.mouth_objs = []
        self.set_mouth("rest")

    def _glasses(self):
        key, hd = self.key, self.head
        frame_w = material("dd_frame_white", WHITE, rough=0.25, coat=0.6)
        frame_m = material("dd_frame_mint", MINT, rough=0.25, coat=0.6)
        lens = material("dd_lens", (200, 230, 255), rough=0.0, alpha=0.08)
        for s, fm in ((-1, frame_w), (1, frame_m)):
            pts = _d_outline(0.5, 0.44)
            cx, cz, y = s * 0.35, 0.14, -0.98
            ring = tube(f"{key}_lensring{s}", [(cx + a, y, cz + b) for a, b in pts], 0.032, closed=True, res=4)
            sp = ring.data.splines[0]
            sp.type = "POLY"
            assign(ring, fm)
            self._add(ring, hd, self.head_parts)
            glass = kit.poly(f"{key}_glass{s}", [(cx + a, cz + b) for a, b in pts], depth=y + 0.005)
            assign(glass, lens)
            self._add(glass, hd, self.head_parts)
            arm = tube(f"{key}_temple{s}", [(s * 0.62, y + 0.02, 0.24), (s * 0.95, -0.5, 0.2), (s * 0.98, 0.1, 0.1)], 0.026)
            assign(arm, fm)
            self._add(arm, hd, self.head_parts)
        bridge = tube(f"{key}_bridge", [(-0.1, -0.99, 0.24), (0.0, -1.01, 0.27), (0.1, -0.99, 0.24)], 0.026)
        assign(bridge, frame_w)
        self._add(bridge, hd, self.head_parts)

    def _hair(self):
        L, key = self.look, self.key
        if L["style"] == "bob":
            def deform(x, y, z):
                x, y, z = x * 1.12, y * 1.06, z * 1.1
                if z < -0.1:
                    f = 1 + 0.22 * min(1.0, (-z - 0.1))
                    x, y = x * f, y * f
                return x, y + 0.08, z + 0.1

            def keep(x, y, z):
                if z < -0.82:
                    return False
                fringe = 0.60 + 0.14 * x  # side-swept fringe line
                if y < -0.45 and z < fringe:
                    return False
                if y < -0.1 and abs(x) < 0.62 and z < fringe - 0.05:
                    return False
                return True
            hair = sphere(f"{key}_hair", 1.0, 64, 48, deform=deform, keep=keep)
            mod(hair, "SOLIDIFY", thickness=0.12, offset=-1)
        else:
            def deform(x, y, z):
                x, y, z = x * 1.03, y * 0.97, z * 1.06
                if y < -0.2 and z > 0.4:  # a little quiff
                    z += 0.1 * (z - 0.4)
                return x, y + 0.02, z + 0.05

            def keep(x, y, z):
                if z < -0.2 and y < 0.5:
                    return False
                if z < -0.6:
                    return False
                if y < -0.35 and z < 0.62 - 0.05 * abs(x):
                    return False
                if abs(x) < 0.85 and y < -0.2 and z < 0.5:
                    return False
                return True
            hair = sphere(f"{key}_hair", 1.0, 64, 48, deform=deform, keep=keep)
            mod(hair, "SOLIDIFY", thickness=0.1, offset=-1)
        subsurf(hair, 2)
        nt = self.m_hair.node_tree
        b = nt.nodes["Principled BSDF"]
        wave = nt.nodes.new("ShaderNodeTexWave")
        wave.wave_type = "BANDS"
        wave.bands_direction = "Z"
        wave.inputs["Scale"].default_value = 18
        wave.inputs["Distortion"].default_value = 6
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.15
        nt.links.new(wave.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
        assign(hair, self.m_hair)
        self._add(hair, self.head, self.head_parts)

    # ---------------------------------------------------------------- poses
    def set_eyes(self, state: str):
        for lid in self.lids:
            lid.rotation_euler = (math.radians(EYES[state]), 0, 0)

    def set_brow(self, level: int):
        for i, br in enumerate(self.brows):
            br.location = (0, -0.86, 0.47 + 0.07 * level)

    def set_mouth(self, kind: str):
        import bpy
        for o in self.mouth_objs:
            bpy.data.objects.remove(o, do_unlink=True)
        self.mouth_objs = []
        w, h, smile = MOUTHS[kind]
        w = w / 2
        cz = -0.46
        layers = [("lips", _mouth_outline(w, h, smile, grow=0.025), self.m_lips, 0.003)]
        layers.append(("mouth", _mouth_outline(w, h, smile), self.m_mouth, 0.006))
        if h >= 0.1:
            top = [(x, z) for x, z in _mouth_outline(w * 0.82, h, smile)[:29]]
            depth = min(0.07, h * 0.3)
            teeth = top + [(x, z - depth) for x, z in reversed(top)]
            layers.append(("teeth", teeth, self.m_teeth, 0.009))
        if h >= 0.17:
            tongue = [(w * 0.55 * math.cos(a), smile * 0.3 - h * 0.62 + h * 0.22 * math.sin(a))
                      for a in [math.pi * i / 16 for i in range(17)]]
            layers.append(("tongue", tongue, self.m_tongue, 0.009))
        for name, pts, mat, off in layers:
            o = kit.poly(f"{self.key}_{name}", [(x, z + cz) for x, z in pts], depth=-1.4)
            shrinkwrap(o, self.skull, off)
            assign(o, mat)
            link(o, self.head)
            self.mouth_objs.append(o)

    def pose(self, eyes="open", brow=0, mouth="rest", tilt=0.0, turn=0.0):
        self.set_eyes(eyes)
        self.set_brow(brow)
        self.set_mouth(mouth)
        self.head.rotation_euler = (math.radians(-tilt), 0, math.radians(turn))
