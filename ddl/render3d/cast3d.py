"""Scam or Nah cast: original surreal 'brainrot'-style characters built from primitives.

  Giudice Gavelini   - the judge. His head IS a wooden gavel; curly mustache, half-moon glasses.
  Lockarella Sussi   - co-host. A gold padlock with lashes; her shackle springs open when something is sus.
  Phishino Hookarino - the recurring scammer on trial. A fish in a cheap suit with a hook through his lip.

All three are our own designs. Faces follow the same rig as the anchors: separate eyelids,
brows and a mouth that is rebuilt per viseme, so the lip-sync pipeline can drive them.
"""
from __future__ import annotations

import math

import bpy

from . import kit
from .hosts3d import EYES, MOUTHS, _iris_material, _mouth_outline, _torso_shape
from .kit import assign, link, material, mod, shrinkwrap, sphere, subsurf, tube

WOOD = (150, 92, 50)
BRASS = (214, 170, 80)


def _wood(name, color=WOOD):
    m = material(name, color, rough=0.45, coat=0.5)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "RINGS"
    wave.inputs["Scale"].default_value = 3.0
    wave.inputs["Distortion"].default_value = 8.0
    wave.inputs["Detail"].default_value = 4.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (*kit.srgb(tuple(int(c * 0.7) for c in color)), 1)
    ramp.color_ramp.elements[1].color = (*kit.srgb(color), 1)
    nt.links.new(wave.outputs["Fac"], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], b.inputs["Base Color"])
    return m


class Character:
    """Shared face rig: eyes with lids, brows, viseme mouth decal on a face mesh."""

    def __init__(self, key, origin=(0, 0, 0), turn=0.0):
        self.key = key
        self.root = kit.empty(f"{key}_root", origin)
        self.root.rotation_euler = (0, 0, math.radians(turn))
        self.body_parts, self.head_parts, self.mouth_objs, self.lids, self.brows = [], [], [], [], []
        self.m_mouth = material(f"{key}_mouth", (70, 16, 22), rough=0.6)
        self.m_teeth = material(f"{key}_teeth", (250, 248, 240), rough=0.3)
        self.m_tongue = material(f"{key}_tongue", (200, 84, 96), rough=0.5)

    def add(self, obj, group=None, parent=None):
        link(obj, parent if parent is not None else self.head)
        (self.head_parts if group is None else group).append(obj)
        return obj

    def eyes(self, positions, r, iris, lid_mat, lash=0.045, lash_col=(20, 14, 12)):
        em = _iris_material(f"{self.key}_eye", iris)
        lm = material(f"{self.key}_lashm", lash_col, rough=0.7)
        for (x, y, z) in positions:
            e = sphere(f"{self.key}_eye{x}", 1.0)
            e.location, e.scale = (x, y, z), (r, r, r)
            assign(e, em)
            self.add(e)
            lid = sphere(f"{self.key}_lid{x}", 1.0, keep=lambda a, b, c: c > -0.01)
            lid.location, lid.scale = (x, y, z), (r * 1.09,) * 3
            mod(lid, "SOLIDIFY", thickness=0.08)
            assign(lid, lid_mat)
            self.add(lid)
            self.lids.append(lid)
            if lash:
                arc = [math.radians(v) for v in (-4, 35, 90, 145, 184)]
                ls = tube(f"{self.key}_lash{x}", [(math.cos(a) * 1.02, -math.sin(a) * 1.02, 0.02) for a in arc], lash)
                assign(ls, lm)
                link(ls, lid)
                self.head_parts.append(ls)

    def brow_pair(self, xs, y, z, mat, thick=0.05, span=0.18):
        for x in xs:
            s = 1 if x > 0 else -1
            br = tube(f"{self.key}_brow{x}", [(x - s * span, 0, -0.01), (x, 0, 0.05), (x + s * span, 0, 0.0)], thick)
            br.location = (0, y, z)
            assign(br, mat)
            self.add(br)
            self.brows.append((br, z))

    eye_bias = 0  # degrees; deadpan characters keep their lids lower

    def set_eyes(self, state):
        a = EYES[state] + (self.eye_bias if state == "open" else 0)
        for lid in self.lids:
            lid.rotation_euler = (math.radians(a), 0, 0)

    def set_brow(self, level):
        for br, z in self.brows:
            br.location.z = z + 0.08 * level

    def set_mouth(self, kind):
        for o in self.mouth_objs:
            bpy.data.objects.remove(o, do_unlink=True)
        self.mouth_objs = []
        w, h, smile = MOUTHS[kind]
        w = w / 2 * self.mouth_scale
        h *= self.mouth_scale
        cx, cz = self.mouth_at
        layers = [("lips", _mouth_outline(w, h, smile, grow=0.022), self.m_lips, 0.003),
                  ("mouth", _mouth_outline(w, h, smile), self.m_mouth, 0.006)]
        if h >= 0.1:
            top = _mouth_outline(w * 0.82, h, smile)[:29]
            d = min(0.07, h * 0.3)
            layers.append(("teeth", top + [(x, z - d) for x, z in reversed(top)], self.m_teeth, 0.009))
        if h >= 0.17:
            layers.append(("tongue", [(w * 0.55 * math.cos(a), smile * 0.3 - h * 0.62 + h * 0.22 * math.sin(a))
                                      for a in [math.pi * i / 16 for i in range(17)]], self.m_tongue, 0.009))
        for name, pts, mat, off in layers:
            o = kit.poly(f"{self.key}_{name}", [(cx + x, cz + z) for x, z in pts], depth=-3.0)
            shrinkwrap(o, self.face, off)
            assign(o, mat)
            link(o, self.head)
            self.mouth_objs.append(o)

    def pose(self, eyes="open", brow=0, mouth="rest", tilt=0.0, turn=0.0):
        self.set_eyes(eyes)
        self.set_brow(brow)
        self.set_mouth(mouth)
        self.head.rotation_euler = (math.radians(-tilt), 0, math.radians(turn))

    def suit(self, color, shirt, tie=None, z=1.12, width=2.3, collar=None):
        """Seated torso in a jacket, arms resting on the desk (shared with the anchors)."""
        k = self.key
        jm = material(f"{k}_jacket", color, rough=0.7, sheen=0.4)
        sm = material(f"{k}_shirt", shirt, rough=0.6)
        torso = kit.box(f"{k}_torso", (width, 1.25, 2.3), deform=_torso_shape)
        torso.location = (0, 0.15, z)
        subsurf(torso, 2)
        assign(torso, jm)
        self.add(torso, self.body_parts, self.root)
        sh = kit.poly(f"{k}_shirtv", [(-0.3, 2.12), (0.3, 2.12), (0.0, 1.12)], depth=-1.5)
        shrinkwrap(sh, torso, 0.012)
        assign(sh, sm)
        self.add(sh, self.body_parts, self.root)
        if tie:
            t = kit.poly(f"{k}_tie", [(-0.09, 2.06), (0.09, 2.06), (0.13, 1.2), (0, 1.08), (-0.13, 1.2)], depth=-1.5)
            shrinkwrap(t, torso, 0.022)
            assign(t, material(f"{k}_tiem", tie, rough=0.4, sheen=0.2))
            self.add(t, self.body_parts, self.root)
        for s in (-1, 1):
            arm = tube(f"{k}_arm{s}", [(s * 1.05, 0.15, 1.85), (s * 1.3, -0.1, 1.2), (s * 1.25, -0.6, 1.02), (s * 0.85, -1.35, 1.08)], 0.3)
            assign(arm, jm)
            self.add(arm, self.body_parts, self.root)
            glove = sphere(f"{k}_glove{s}", 0.3, deform=lambda x, y, z: (x, y * 1.2, z * 0.75))
            glove.location = (s * 0.72, -1.6, 1.1)
            assign(glove, material("glove", (250, 250, 250), rough=0.5))
            self.add(glove, self.body_parts, self.root)
        return torso


class Gavelini(Character):
    def __init__(self, origin=(0, 0, 0), turn=0.0):
        super().__init__("gavelini", origin, turn)
        self.head = kit.empty("gavelini_head", (0, 0, 3.35), self.root)
        wood = _wood("gavel_wood")
        brass = material("brass", BRASS, metal=1.0, rough=0.25)
        # the gavel head: a fat wooden barrel lying sideways, brass bands at each end
        face = kit.cylinder("gavelini_face", 0.95, 2.5, seg=64)
        face.rotation_euler = (0, math.radians(90), 0)
        mod(face, "BEVEL", width=0.12, segments=4)
        assign(face, wood)
        self.add(face)
        self.face = face
        for s in (-1, 1):
            band = kit.cylinder(f"gavelini_band{s}", 0.99, 0.16, seg=64)
            band.rotation_euler = (0, math.radians(90), 0)
            band.location = (s * 1.02, 0, 0)
            assign(band, brass)
            self.add(band)
        handle = kit.cylinder("gavelini_handle", 0.24, 1.5, r2=0.2)
        handle.location = (0, 0.05, -1.15)
        assign(handle, wood)
        self.add(handle, self.body_parts, self.root)
        handle.location = (0, 0.05, 2.25)
        self.eyes([(-0.34, -0.72, 0.26), (0.34, -0.72, 0.26)], 0.27, (60, 110, 70), wood, lash=0)
        self.brow_pair([-0.36, 0.36], -0.97, 0.62, material("gav_brow", (245, 245, 245), rough=0.8), thick=0.07)
        # a big curly white mustache
        mm = material("gav_stache", (248, 248, 248), rough=0.85)
        for s in (-1, 1):
            st = tube(f"gavelini_stache{s}", [(0.0, -0.97, -0.08), (s * 0.3, -0.98, -0.12), (s * 0.55, -0.88, -0.05),
                                             (s * 0.62, -0.84, 0.08), (s * 0.5, -0.9, 0.12)], 0.085)
            assign(st, mm)
            self.add(st)
        # half-moon reading glasses perched low
        gm = material("gav_glass_frame", (40, 30, 24), metal=0.6, rough=0.3)
        for s in (-1, 1):
            pts = [(s * 0.34 + 0.22 * math.cos(a), -1.02, 0.18 - 0.17 * math.sin(a)) for a in [math.pi * i / 14 for i in range(15)]]
            rim = tube(f"gavelini_glass{s}", pts + [pts[0]], 0.025)
            assign(rim, gm)
            self.add(rim)
        # judge's white wig curls along the top
        wig = material("gav_wig", (240, 238, 232), rough=0.9)
        for i in range(9):
            x = -1.0 + i * 0.25
            for zz, yy in ((0.98, 0.0), (0.82, 0.45), (0.82, -0.4)):
                c = sphere(f"gavelini_curl{i}_{zz}_{yy}", 0.2)
                c.location = (x, yy, zz)
                assign(c, wig)
                self.add(c)
        self.m_lips = material("gav_lips", (120, 60, 40), rough=0.5)
        self.mouth_at, self.mouth_scale = (0.0, -0.45), 1.5
        self.suit((18, 18, 22), (250, 250, 250))
        jabot = kit.poly("gavelini_jabot", [(-0.25, 2.12), (0.25, 2.12), (0.18, 1.6), (0, 1.5), (-0.18, 1.6)], depth=-1.5)
        shrinkwrap(jabot, self.body_parts[0], 0.03)
        assign(jabot, material("jabot", (252, 252, 252), rough=0.7))
        self.add(jabot, self.body_parts, self.root)
        self.set_mouth("rest")


class Lockarella(Character):
    def __init__(self, origin=(0, 0, 0), turn=0.0):
        super().__init__("lockarella", origin, turn)
        self.head = kit.empty("lockarella_head", (0, 0, 3.35), self.root)
        gold = material("lock_gold", (236, 188, 70), metal=1.0, rough=0.22)
        steel = material("lock_steel", (210, 214, 222), metal=1.0, rough=0.15)
        body = kit.box("lockarella_face", (2.1, 1.3, 1.85))
        subsurf(body, 3)
        assign(body, gold)
        self.add(body)
        self.face = body
        # the shackle: a steel arch on top (raised = suspicious)
        self.shackle = tube("lockarella_shackle", [(-0.62, 0, 0.75), (-0.66, 0, 1.6), (0, 0, 2.15), (0.66, 0, 1.6), (0.62, 0, 0.75)], 0.17)
        assign(self.shackle, steel)
        self.add(self.shackle)
        bow = material("lock_bow", (255, 90, 160), rough=0.5, sheen=0.4)
        for s in (-1, 1):
            b = sphere(f"lockarella_bow{s}", 1.0, deform=lambda x, y, z: (x * 0.32, y * 0.12, z * 0.22))
            b.location, b.rotation_euler = (0.5 + s * 0.25, -0.08, 1.85), (0, math.radians(s * 20), 0)
            assign(b, bow)
            self.add(b)
        knot = sphere("lockarella_knot", 0.1)
        knot.location = (0.5, -0.12, 1.85)
        assign(knot, bow)
        self.add(knot)
        # keyhole (her "nose")
        kh = kit.poly("lockarella_keyhole", [(0.09 * math.cos(a), 0.02 + 0.09 * math.sin(a)) for a in [2 * math.pi * i / 20 for i in range(20)]], depth=-2.0)
        shrinkwrap(kh, body, 0.004)
        assign(kh, material("keyhole", (20, 16, 10), rough=0.8))
        self.add(kh)
        slot = kit.poly("lockarella_slot", [(-0.04, 0.0), (0.04, 0.0), (0.06, -0.2), (-0.06, -0.2)], depth=-2.0)
        shrinkwrap(slot, body, 0.004)
        assign(slot, material("keyhole", (20, 16, 10), rough=0.8))
        self.add(slot)
        self.eyes([(-0.42, -0.5, 0.38), (0.42, -0.5, 0.38)], 0.3, (60, 120, 200), gold, lash=0.06)
        self.brow_pair([-0.44, 0.44], -0.68, 0.78, material("lock_brow", (60, 40, 20), rough=0.7), thick=0.05)
        for s in (-1, 1):  # siren earrings
            e = sphere(f"lockarella_earring{s}", 0.13)
            e.location = (s * 1.12, -0.1, -0.35)
            assign(e, kit.emission("siren_red", (255, 50, 60), 6))
            self.add(e)
        self.m_lips = material("lock_lips", (210, 60, 110), rough=0.3)
        self.mouth_at, self.mouth_scale = (0.0, -0.45), 1.2
        self.suit((150, 40, 110), (250, 240, 246))
        self.set_mouth("rest")

    def sus(self, amount: float):
        """Shackle pops up as suspicion rises (0..1)."""
        self.shackle.location.z = 0.45 * amount


class Phishino(Character):
    """Standing defendant: fish body, tiny legs, cheap suit jacket, hook through the lip."""

    def __init__(self, origin=(0, 0, 0), turn=0.0):
        super().__init__("phishino", origin, turn)
        self.head = kit.empty("phishino_head", (0, 0, 2.7), self.root)
        scales = material("fish_scales", (70, 150, 210), rough=0.3, coat=0.7)
        nt = scales.node_tree
        vor = nt.nodes.new("ShaderNodeTexVoronoi")
        vor.inputs["Scale"].default_value = 9
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.25
        nt.links.new(vor.outputs["Distance"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], nt.nodes["Principled BSDF"].inputs["Normal"])
        belly = material("fish_belly", (220, 236, 240), rough=0.4)
        body = sphere("phishino_face", 1.0, 64, 48, deform=lambda x, y, z: (x * 1.0, y * 0.85, z * 1.35 * (1 - 0.15 * max(0, z))))
        assign(body, scales)
        self.add(body)
        self.face = body
        fin = material("fish_fin", (255, 150, 60), rough=0.4, sss=0.3)
        top = sphere("phishino_dorsal", 1.0, deform=lambda x, y, z: (x * 0.08, y * 0.6, z * 0.5))
        top.location = (0, 0.25, 1.25)
        assign(top, fin)
        self.add(top)
        for s in (-1, 1):
            f = sphere(f"phishino_fin{s}", 1.0, deform=lambda x, y, z: (x * 0.45, y * 0.08, z * 0.25))
            f.location, f.rotation_euler = (s * 1.08, -0.2, -0.75), (0, math.radians(s * 30), 0)
            assign(f, fin)
            self.add(f)
        self.eyes([(-0.36, -0.68, 0.5), (0.36, -0.68, 0.5)], 0.26, (230, 180, 40), scales, lash=0)
        self.brow_pair([-0.38, 0.38], -0.86, 0.85, material("fish_brow", (30, 40, 60), rough=0.7), thick=0.05)
        # sunglasses pushed up on his "forehead"
        sg = material("shades", (12, 12, 14), rough=0.05, metal=0.3)
        for s in (-1, 1):
            lens = sphere(f"phishino_shade{s}", 1.0, deform=lambda x, y, z: (x * 0.25, y * 0.06, z * 0.15))
            lens.location = (s * 0.32, -0.62, 1.02)
            lens.rotation_euler = (math.radians(-25), 0, 0)
            assign(lens, sg)
            self.add(lens)
        # big fish lips, and the hook through them
        self.m_lips = material("fish_lips", (255, 120, 140), rough=0.3, sss=0.2)
        self.mouth_at, self.mouth_scale = (0.0, -0.25), 1.9
        hook = tube("phishino_hook", [(0.32, -0.95, -0.15), (0.4, -1.05, -0.45), (0.25, -1.1, -0.62), (0.12, -1.05, -0.48)], 0.03)
        assign(hook, material("hook", (220, 224, 230), metal=1.0, rough=0.2))
        self.add(hook)
        line = tube("phishino_line", [(0.32, -0.95, -0.15), (0.6, -1.2, 1.5), (0.8, -1.4, 4.5)], 0.008)
        assign(line, material("line", (240, 240, 240), rough=0.3))
        self.add(line)
        # cheap gold-buttoned jacket, gold chain, tiny legs in sneakers
        jacket = material("fish_jacket", (200, 60, 50), rough=0.6, sheen=0.5)
        torso = kit.box("phishino_torso", (1.5, 1.0, 1.5), deform=_torso_shape)
        torso.location = (0, 0.1, 1.0)
        subsurf(torso, 2)
        assign(torso, jacket)
        self.add(torso, self.body_parts, self.root)
        chain = tube("phishino_chain", [(-0.45, -0.45, 1.65), (-0.2, -0.62, 1.2), (0.2, -0.62, 1.2), (0.45, -0.45, 1.65)], 0.06)
        assign(chain, material("gold_chain", (240, 190, 70), metal=1.0, rough=0.2))
        self.add(chain, self.body_parts, self.root)
        for s in (-1, 1):
            leg = kit.cylinder(f"phishino_leg{s}", 0.14, 1.0)
            leg.location = (s * 0.35, 0.1, -0.2)
            assign(leg, material("fish_pants", (30, 30, 40), rough=0.7))
            self.add(leg, self.body_parts, self.root)
            shoe = sphere(f"phishino_shoe{s}", 1.0, deform=lambda x, y, z: (x * 0.26, y * 0.45, z * 0.18))
            shoe.location = (s * 0.36, -0.15, -0.72)
            assign(shoe, material("sneaker", (250, 250, 250), rough=0.5))
            self.add(shoe, self.body_parts, self.root)
            arm = tube(f"phishino_arm{s}", [(s * 0.75, 0.1, 1.5), (s * 1.0, -0.2, 1.0), (s * 0.85, -0.6, 0.8)], 0.16)
            assign(arm, jacket)
            self.add(arm, self.body_parts, self.root)
            gl = sphere(f"phishino_glove{s}", 0.2)
            gl.location = (s * 0.82, -0.72, 0.78)
            assign(gl, material("glove", (250, 250, 250), rough=0.5))
            self.add(gl, self.body_parts, self.root)
        phone = kit.box("phishino_phone", (0.35, 0.05, 0.62), smooth=False)
        phone.location, phone.rotation_euler = (0.8, -0.85, 0.95), (math.radians(-15), 0, math.radians(10))
        link(phone, self.root)
        assign(phone, kit.emission("phone_screen", (120, 200, 255), 3))
        self.body_parts.append(phone)
        self.set_mouth("rest")



# ================================================================ the newsroom and the rest of the roster

def _blob(name, r, sx=1.0, sy=1.0, sz=1.0, loc=(0, 0, 0), seg=48):
    o = sphere(name, 1.0, seg, max(16, seg // 2), deform=lambda x, y, z: (x * r * sx, y * r * sy, z * r * sz))
    o.location = loc
    return o


def _mat_bump(m, kind="NOISE", scale=12.0, strength=0.2):
    nt = m.node_tree
    tex = nt.nodes.new("ShaderNodeTexNoise" if kind == "NOISE" else "ShaderNodeTexVoronoi")
    tex.inputs["Scale"].default_value = scale
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = strength
    nt.links.new(tex.outputs[0] if kind == "NOISE" else tex.outputs["Distance"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], nt.nodes["Principled BSDF"].inputs["Normal"])
    return m


def _stripes(name, a, b, scale=6.0, axis="X"):
    m = material(name, a, rough=0.6)
    nt = m.node_tree
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.bands_direction = axis
    wave.inputs["Scale"].default_value = scale
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    ramp.color_ramp.elements[0].color = (*kit.srgb(a), 1)
    ramp.color_ramp.elements[1].position = 0.5
    ramp.color_ramp.elements[1].color = (*kit.srgb(b), 1)
    nt.links.new(wave.outputs["Fac"], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], nt.nodes["Principled BSDF"].inputs["Base Color"])
    return m


class _Simple(Character):
    """Object-headed character: subclasses build self.face (+ extras) in head(); the rig does the rest."""
    KEY = ""
    SUIT = ((40, 40, 60), (245, 245, 245), None)
    IRIS = (80, 60, 40)
    EYE_R = 0.27
    EYE_AT = (0.36, -0.72, 0.25)
    BROW = ((40, 30, 24), 0.62, -0.92)
    MOUTH = ((0.0, -0.42), 1.3, (170, 70, 70))
    LASH = 0.0
    HEAD_Z = 3.3

    def __init__(self, origin=(0, 0, 0), turn=0.0):
        super().__init__(self.KEY, origin, turn)
        self.head = kit.empty(f"{self.KEY}_head", (0, 0, self.HEAD_Z), self.root)
        face_mat = self.build()
        ex, ey, ez = self.EYE_AT
        self.eyes([(-ex, ey, ez), (ex, ey, ez)], self.EYE_R, self.IRIS, face_mat, lash=self.LASH)
        bcol, bz, by = self.BROW
        if bcol:
            self.brow_pair([-ex - 0.02, ex + 0.02], by, bz, material(f"{self.KEY}_browm", bcol, rough=0.7), thick=0.055)
        at, sc, lips = self.MOUTH
        self.m_lips = material(f"{self.KEY}_lipsm", lips, rough=0.35)
        self.mouth_at, self.mouth_scale = at, sc
        jacket, shirt, tie = self.SUIT
        self.torso = self.suit(jacket, shirt, tie)
        self.extras()
        self.set_mouth("rest")

    def build(self):
        raise NotImplementedError

    def extras(self):
        pass

    def part(self, obj, mat, body=False):
        assign(obj, mat)
        return self.add(obj, self.body_parts if body else None, self.root if body else None)


class Velvetto(_Simple):
    """Vain 70s anchor: vintage ribbon-mic head, towering pompadour, lush mustache, burgundy suit."""
    KEY = "velvetto"
    SUIT = ((120, 28, 44), (250, 236, 210), (230, 170, 60))
    IRIS = (40, 90, 160)
    EYE_AT = (0.33, -0.78, 0.2)
    BROW = ((70, 40, 22), 0.55, -0.98)
    MOUTH = ((0.0, -0.5), 1.2, (160, 80, 70))

    def build(self):
        chrome = _mat_bump(material("mic_chrome", (210, 214, 222), metal=1.0, rough=0.28), "VORONOI", 40, 0.15)
        face = kit.cylinder("velvetto_face", 0.9, 1.9, seg=64)
        kit.mod(face, "BEVEL", width=0.35, segments=6)
        self.face = self.part(face, chrome)
        ring = kit.cylinder("velvetto_ring", 0.96, 0.18, seg=64)
        ring.location = (0, 0, -0.75)
        self.part(ring, material("mic_gold", (220, 180, 90), metal=1.0, rough=0.2))
        hair = material("velvet_hair", (92, 52, 28), rough=0.35, coat=0.4)
        self.part(_blob("velvetto_pomp", 1.0, 0.95, 0.9, 0.55, (0, -0.15, 1.05)), hair)
        self.part(_blob("velvetto_pomp2", 1.0, 0.7, 0.7, 0.45, (0.15, -0.45, 1.2)), hair)
        for s in (-1, 1):
            st = tube(f"velvetto_stache{s}", [(0, -0.98, -0.22), (s * 0.3, -0.98, -0.26), (s * 0.5, -0.88, -0.4)], 0.1)
            self.part(st, hair)
        return chrome


class Tonno(_Simple):
    """Deadpan tuna field reporter: trench coat, PRESS hat, microphone, permanently unimpressed."""
    KEY = "tonno"
    SUIT = ((196, 168, 120), (240, 240, 236), (60, 70, 90))
    IRIS = (30, 30, 30)
    EYE_AT = (0.4, -0.66, 0.3)
    BROW = ((30, 40, 60), 0.6, -0.86)
    MOUTH = ((0.0, -0.4), 1.4, (120, 140, 170))
    eye_bias = 38

    def build(self):
        skin = _mat_bump(material("tuna_skin", (150, 170, 196), metal=0.4, rough=0.3, coat=0.6), "VORONOI", 14, 0.12)
        face = _blob("tonno_face", 1.0, 1.0, 0.85, 1.25)
        self.face = self.part(face, skin)
        top = _blob("tonno_back", 1.0, 1.02, 0.86, 0.7, (0, 0.05, 0.55))
        self.part(top, material("tuna_dark", (40, 60, 100), metal=0.3, rough=0.3, coat=0.5))
        hat = material("fedora", (70, 60, 50), rough=0.7)
        brim = kit.cylinder("tonno_brim", 1.25, 0.06)
        brim.location = (0, 0, 1.1)
        self.part(brim, hat)
        crown = kit.cylinder("tonno_crown", 0.75, 0.55, r2=0.65)
        crown.location = (0, 0, 1.4)
        self.part(crown, hat)
        card = kit.box("tonno_press", (0.3, 0.02, 0.2), smooth=False)
        card.location = (0.45, -0.66, 1.35)
        self.part(card, material("press_card", (250, 250, 240), rough=0.5))
        tail = _blob("tonno_tail", 1.0, 0.1, 0.5, 0.7, (0, 0.95, 0.1))
        tail.rotation_euler = (math.radians(20), 0, 0)
        self.part(tail, material("tuna_fin", (250, 210, 60), rough=0.4))
        for s in (-1, 1):
            fin = _blob(f"tonno_gill{s}", 1.0, 0.08, 0.3, 0.35, (s * 0.95, -0.1, -0.35))
            self.part(fin, material("tuna_fin", (250, 210, 60), rough=0.4))
        return skin

    def extras(self):
        mic = kit.cylinder("tonno_mic", 0.08, 0.9)
        mic.location, mic.rotation_euler = (0.55, -1.75, 1.6), (math.radians(-20), 0, 0)
        self.part(mic, material("mic_black", (20, 20, 24), rough=0.4), body=True)
        ball = sphere("tonno_micball", 0.2)
        ball.location = (0.55, -1.9, 2.05)
        self.part(ball, _mat_bump(material("mic_mesh", (90, 90, 96), metal=0.8, rough=0.4), "VORONOI", 60, 0.3), body=True)


class Thunderini(_Simple):
    """Over-the-top weatherman: storm-cloud head, lightning-bolt quiff, electric-blue suit."""
    KEY = "thunderini"
    SUIT = ((40, 90, 220), (250, 250, 250), (255, 220, 40))
    IRIS = (40, 120, 220)
    EYE_AT = (0.38, -0.86, 0.1)
    BROW = ((70, 80, 100), 0.45, -1.02)
    MOUTH = ((0.0, -0.45), 1.3, (150, 80, 90))

    def build(self):
        cloud = material("cloud", (236, 240, 248), rough=0.8, sss=0.4, sss_radius=(1, 1, 1))
        face = _blob("thunderini_face", 1.0, 1.05, 0.95, 0.95)
        self.face = self.part(face, cloud)
        for i, (x, y, z, r) in enumerate([(-0.9, 0.1, 0.35, 0.6), (0.9, 0.1, 0.35, 0.62), (-0.45, 0.15, 0.85, 0.62),
                                          (0.45, 0.2, 0.9, 0.66), (0, 0.3, 1.05, 0.6), (-1.1, 0.25, -0.2, 0.45), (1.1, 0.25, -0.2, 0.45)]):
            self.part(_blob(f"thunderini_puff{i}", r, loc=(x, y, z)), cloud)
        bolt = tube("thunderini_bolt", [(0.1, -0.4, 1.4), (-0.15, -0.45, 1.75), (0.2, -0.45, 1.9), (-0.05, -0.5, 2.35)], 0.07)
        self.part(bolt, kit.emission("bolt", (255, 220, 40), 6))
        return cloud


class Pallonetto(_Simple):
    """Loud sports guy: basketball head, sweatband, referee stripes, a foam finger."""
    KEY = "pallonetto"
    SUIT = ((30, 30, 30), (250, 250, 250), None)
    IRIS = (90, 60, 30)
    EYE_AT = (0.36, -0.82, 0.2)
    BROW = ((30, 20, 10), 0.55, -0.98)
    MOUTH = ((0.0, -0.45), 1.4, (120, 50, 30))

    def build(self):
        ball = _mat_bump(material("ball", (232, 110, 40), rough=0.6), "VORONOI", 90, 0.35)
        face = _blob("pallonetto_face", 1.0)
        self.face = self.part(face, ball)
        seam = material("seam", (25, 20, 18), rough=0.7)
        for a in (0, 90):
            pts = [(1.005 * math.cos(math.radians(t)) * math.cos(math.radians(a)), 1.005 * math.cos(math.radians(t)) * math.sin(math.radians(a)) * 0 + 1.005 * math.sin(math.radians(a)) * math.cos(math.radians(t)) * 0, 1.005 * math.sin(math.radians(t)))
                   for t in range(0, 361, 15)]
            if a == 90:
                pts = [(0.0, 1.005 * math.cos(math.radians(t)), 1.005 * math.sin(math.radians(t))) for t in range(0, 361, 15)]
            else:
                pts = [(1.005 * math.cos(math.radians(t)), 0.35, 1.005 * math.sin(math.radians(t)) * 0.94) for t in range(0, 361, 15)]
            self.part(tube(f"pallonetto_seam{a}", pts, 0.025, closed=True), seam)
        band = kit.cylinder("pallonetto_band", 1.02, 0.22, seg=64)
        band.location = (0, 0, 0.62)
        band.scale = (1, 1, 1)
        self.part(band, material("sweatband", (240, 40, 60), rough=0.8))
        return ball

    def extras(self):
        self.torso.data.materials.clear()
        self.torso.data.materials.append(_stripes("ref_stripes", (250, 250, 250), (20, 20, 20), 4.0))
        finger = kit.box("pallonetto_foam", (0.6, 0.25, 1.3))
        finger.location, finger.rotation_euler = (1.25, -1.7, 1.9), (0, math.radians(-12), 0)
        kit.subsurf(finger, 2)
        self.part(finger, material("foam", (255, 210, 30), rough=0.8), body=True)


class Breakina(_Simple):
    """Breaking-news anchor: a red siren dome for a head, everything is URGENT."""
    KEY = "breakina"
    SUIT = ((20, 20, 26), (250, 250, 250), (230, 30, 50))
    IRIS = (120, 60, 40)
    EYE_AT = (0.36, -0.86, -0.05)
    BROW = ((30, 20, 20), 0.32, -1.0)
    MOUTH = ((0.0, -0.55), 1.25, (220, 30, 60))
    LASH = 0.06

    def build(self):
        base_m = material("siren_base", (230, 232, 238), metal=0.8, rough=0.25)
        face = kit.cylinder("breakina_face", 1.0, 1.4, seg=64)
        face.location = (0, 0, -0.2)
        kit.mod(face, "BEVEL", width=0.2, segments=5)
        self.face = self.part(face, base_m)
        dome = sphere("breakina_dome", 0.9, keep=lambda x, y, z: z > -0.05)
        dome.location = (0, 0, 0.5)
        red = material("siren_glass", (230, 20, 30), rough=0.08, coat=1.0, emit=(255, 30, 40), emit_strength=1.5)
        self.part(dome, red)
        cap = kit.cylinder("breakina_cap", 0.95, 0.1, seg=64)
        cap.location = (0, 0, 0.5)
        self.part(cap, base_m)
        return base_m


class Trafficone(_Simple):
    """Traffic-copter reporter: a traffic cone with a pilot headset and aviators."""
    KEY = "trafficone"
    SUIT = ((80, 90, 50), (240, 236, 220), None)
    IRIS = (60, 50, 40)
    EYE_AT = (0.3, -0.62, 0.05)
    BROW = ((30, 30, 30), 0.38, -0.72)
    MOUTH = ((0.0, -0.55), 1.15, (200, 80, 40))

    def build(self):
        orange = _stripes("cone_stripes", (255, 110, 20), (250, 250, 250), 2.2, axis="Z")
        face = kit.cylinder("trafficone_face", 1.0, 2.6, seg=64, r2=0.2)
        face.location = (0, 0, 0.3)
        self.face = self.part(face, orange)
        base = kit.box("trafficone_base", (2.2, 2.2, 0.15), smooth=False)
        base.location = (0, 0, -1.0)
        self.part(base, material("cone_base", (240, 100, 20), rough=0.6))
        hs = material("headset", (30, 30, 34), rough=0.4)
        band = tube("trafficone_band", [(-0.78, 0, 0.0), (-0.6, 0, 0.9), (0, 0, 1.25), (0.6, 0, 0.9), (0.78, 0, 0.0)], 0.06)
        self.part(band, hs)
        for s in (-1, 1):
            cup = kit.cylinder(f"trafficone_cup{s}", 0.28, 0.2)
            cup.location, cup.rotation_euler = (s * 0.78, 0, 0.0), (0, math.radians(90), 0)
            self.part(cup, hs)
        boom = tube("trafficone_boom", [(0.78, -0.1, -0.05), (0.6, -0.6, -0.4), (0.25, -0.82, -0.5)], 0.025)
        self.part(boom, hs)
        return orange


class Firewallo(_Simple):
    """Chill brick-wall turtle: blocks spam all day. 'Blocked, bro.'"""
    KEY = "firewallo"
    SUIT = ((170, 70, 50), (240, 240, 230), None)
    IRIS = (70, 50, 30)
    EYE_AT = (0.36, -0.78, 0.25)
    BROW = ((40, 60, 30), 0.6, -0.95)
    MOUTH = ((0.0, -0.35), 1.4, (90, 120, 60))
    eye_bias = 22

    def build(self):
        skin = _mat_bump(material("turtle", (120, 180, 90), rough=0.5, sss=0.2), "NOISE", 8, 0.15)
        face = _blob("firewallo_face", 1.0, 1.0, 0.95, 0.9)
        self.face = self.part(face, skin)
        shades = material("shades", (12, 12, 14), rough=0.05, metal=0.3)
        for s in (-1, 1):
            lens = _blob(f"firewallo_shade{s}", 1.0, 0.27, 0.06, 0.15, (s * 0.34, -0.55, 0.85))
            lens.rotation_euler = (math.radians(-30), 0, 0)
            self.part(lens, shades)
        return skin

    def extras(self):
        m = material("brick", (170, 70, 50), rough=0.85)
        nt = m.node_tree
        br = nt.nodes.new("ShaderNodeTexBrick")
        br.inputs["Color1"].default_value = (*kit.srgb((170, 64, 44)), 1)
        br.inputs["Color2"].default_value = (*kit.srgb((140, 50, 36)), 1)
        br.inputs["Mortar"].default_value = (*kit.srgb((210, 200, 190)), 1)
        br.inputs["Scale"].default_value = 3.0
        nt.links.new(br.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
        shell = _blob("firewallo_shell", 1.0, 1.4, 0.8, 1.3, (0, 0.9, 1.5))
        self.part(shell, m, body=True)


class Nonna(_Simple):
    """Savage grandma: a pasta bowl with a spaghetti bun and a meatball; roasts every scammer."""
    KEY = "nonna"
    SUIT = ((150, 110, 160), (250, 246, 236), None)
    IRIS = (90, 70, 50)
    EYE_AT = (0.36, -0.86, 0.08)
    BROW = ((200, 200, 200), 0.4, -1.0)
    MOUTH = ((0.0, -0.5), 1.15, (190, 90, 100))
    LASH = 0.04

    def build(self):
        bowl = material("bowl", (246, 244, 236), rough=0.2, coat=0.6)
        face = sphere("nonna_face", 1.0, 64, 32, keep=lambda x, y, z: z < 0.4, deform=lambda x, y, z: (x * 1.05, y * 0.95, z * 0.95))
        kit.mod(face, "SOLIDIFY", thickness=0.06)
        self.face = self.part(face, bowl)
        rim = tube("nonna_rim", [(1.02 * math.cos(a), 0.93 * math.sin(a), 0.36) for a in [2 * math.pi * i / 48 for i in range(48)]], 0.06, closed=True)
        self.part(rim, material("bowl_blue", (40, 80, 170), rough=0.3))
        pasta = material("pasta", (246, 214, 130), rough=0.5, sss=0.3)
        import random
        r = random.Random(7)
        for i in range(26):
            a0 = r.uniform(0, 2 * math.pi)
            pts = []
            for k in range(8):
                a = a0 + k * 0.8
                rad = 0.85 - k * 0.08
                pts.append((rad * math.cos(a), rad * math.sin(a) * 0.9, 0.38 + k * 0.1 + r.uniform(-0.04, 0.04)))
            self.part(tube(f"nonna_noodle{i}", pts, 0.035), pasta)
        mb = _mat_bump(material("meatball", (120, 50, 30), rough=0.8), "NOISE", 20, 0.5)
        self.part(_blob("nonna_meatball", 0.32, loc=(0, 0.05, 1.25)), mb)
        sauce = material("sauce", (200, 40, 30), rough=0.2, coat=0.6)
        self.part(_blob("nonna_sauce", 0.5, 1.0, 1.0, 0.25, (0, 0, 1.0)), sauce)
        gl = material("nonna_glass", (200, 160, 60), metal=1.0, rough=0.2)
        for s in (-1, 1):
            ring = tube(f"nonna_glasses{s}", [(s * 0.36 + 0.3 * math.cos(a), -1.08, 0.08 + 0.3 * math.sin(a)) for a in [2 * math.pi * i / 24 for i in range(24)]], 0.025, closed=True)
            self.part(ring, gl)
        return bowl


class Capibarra(_Simple):
    """Zen capybara with a 'verify you're human' checkbox hat. Nothing rattles him."""
    KEY = "capibarra"
    SUIT = ((90, 120, 100), (240, 240, 230), None)
    IRIS = (30, 20, 14)
    EYE_R = 0.2
    EYE_AT = (0.42, -0.6, 0.35)
    BROW = (None, 0, 0)
    MOUTH = ((0.0, -0.55), 1.0, (120, 70, 50))
    eye_bias = 45

    def build(self):
        fur = _mat_bump(material("capy_fur", (150, 104, 70), rough=0.9, sheen=0.6), "NOISE", 40, 0.2)
        face = _blob("capibarra_face", 1.0, 1.0, 1.15, 0.92)
        self.face = self.part(face, fur)
        snout = _blob("capibarra_snout", 1.0, 0.75, 0.6, 0.55, (0, -0.75, -0.2))
        self.part(snout, fur)
        nose = _blob("capibarra_nose", 1.0, 0.35, 0.1, 0.12, (0, -1.32, 0.0))
        self.part(nose, material("capy_nose", (50, 32, 26), rough=0.5))
        for s in (-1, 1):
            self.part(_blob(f"capibarra_ear{s}", 0.2, 1.0, 0.5, 1.0, (s * 0.6, 0.1, 0.92)), fur)
        box = kit.box("capibarra_check", (0.7, 0.7, 0.7))
        box.location = (0, 0.05, 1.25)
        kit.subsurf(box, 1)
        self.part(box, material("check_box", (250, 250, 250), rough=0.4))
        tick = tube("capibarra_tick", [(-0.22, -0.38, 1.27), (-0.05, -0.38, 1.1), (0.25, -0.38, 1.48)], 0.06)
        self.part(tick, material("check_green", (40, 190, 90), rough=0.4))
        self.mouth_at = (0.0, -0.45)
        self.face = snout
        return fur


class Cookini(_Simple):
    """Clingy tracking cookie: chocolate-chip head, desperate to be accepted."""
    KEY = "cookini"
    SUIT = ((240, 150, 190), (250, 250, 250), None)
    IRIS = (100, 60, 30)
    EYE_AT = (0.36, -0.42, 0.25)
    BROW = ((80, 50, 30), 0.62, -0.52)
    MOUTH = ((0.0, -0.4), 1.3, (140, 60, 50))
    LASH = 0.04

    def build(self):
        dough = _mat_bump(material("cookie", (214, 160, 90), rough=0.85), "NOISE", 18, 0.6)
        face = kit.cylinder("cookini_face", 1.15, 0.6, seg=64)
        face.rotation_euler = (math.radians(90), 0, 0)
        kit.mod(face, "BEVEL", width=0.22, segments=5)
        self.face = self.part(face, dough)
        choc = material("choc", (60, 32, 20), rough=0.4)
        import random
        r = random.Random(3)
        for i in range(14):
            a, d = r.uniform(0, 2 * math.pi), r.uniform(0.3, 1.0)
            x, z = d * math.cos(a), d * math.sin(a)
            if abs(z - 0.25) < 0.3 and abs(abs(x) - 0.36) < 0.3 or abs(z + 0.4) < 0.25 and abs(x) < 0.35:
                continue
            self.part(_blob(f"cookini_chip{i}", 0.1, loc=(x, -0.31, z)), choc)
        return dough


class Hotspotto(_Simple):
    """Hyper free-Wi-Fi router: blinking lights, antennas, way too eager to connect."""
    KEY = "hotspotto"
    SUIT = ((60, 60, 70), (240, 240, 240), None)
    IRIS = (40, 160, 220)
    EYE_AT = (0.38, -0.66, 0.15)
    BROW = ((30, 30, 30), 0.48, -0.7)
    MOUTH = ((0.0, -0.35), 1.15, (60, 60, 70))

    def build(self):
        shell = material("router", (245, 245, 248), rough=0.25, coat=0.5)
        face = kit.box("hotspotto_face", (2.3, 1.2, 1.3))
        kit.subsurf(face, 3)
        self.face = self.part(face, shell)
        for i, (x, ang) in enumerate([(-0.85, -15), (0.0, 0), (0.85, 15)]):
            ant = kit.cylinder(f"hotspotto_ant{i}", 0.07, 1.3)
            ant.location, ant.rotation_euler = (x, 0.3, 1.1), (0, math.radians(ang), 0)
            self.part(ant, material("ant", (40, 40, 44), rough=0.4))
        for i, c in enumerate([(60, 255, 120), (60, 255, 120), (255, 180, 40), (60, 160, 255)]):
            led = sphere(f"hotspotto_led{i}", 0.045)
            led.location = (-0.3 + i * 0.2, -0.66, -0.5)
            self.part(led, kit.emission(f"led{i}", c, 12))
        return shell


class Bitcoino(_Simple):
    """Reformed crypto bro: a gold coin with a rocket backpack. 'To the moon... jk it's a scam.'"""
    KEY = "bitcoino"
    SUIT = ((30, 30, 40), (250, 250, 250), (255, 200, 60))
    IRIS = (50, 120, 60)
    EYE_AT = (0.36, -0.3, 0.25)
    BROW = ((80, 60, 20), 0.62, -0.4)
    MOUTH = ((0.0, -0.4), 1.3, (160, 110, 40))

    def build(self):
        gold = material("coin_gold", (240, 190, 70), metal=1.0, rough=0.25)
        face = kit.cylinder("bitcoino_face", 1.15, 0.4, seg=96)
        face.rotation_euler = (math.radians(90), 0, 0)
        kit.mod(face, "BEVEL", width=0.08, segments=4)
        self.face = self.part(face, gold)
        rim = tube("bitcoino_rim", [(1.12 * math.cos(a), -0.2, 1.12 * math.sin(a)) for a in [2 * math.pi * i / 64 for i in range(64)]], 0.06, closed=True)
        self.part(rim, gold)
        cap = kit.cylinder("bitcoino_cap", 0.8, 0.35)
        cap.location = (0, 0.1, 1.25)
        self.part(cap, material("snapback", (30, 30, 34), rough=0.6))
        bill = _blob("bitcoino_bill", 1.0, 0.7, 0.6, 0.06, (0, -0.55, 1.12))
        self.part(bill, material("snapback", (30, 30, 34), rough=0.6))
        return gold


class Bananino(_Simple):
    """Caller-ID-spoofing banana phone: 'Ring ring! It's... totally your bank.'"""
    KEY = "bananino"
    SUIT = ((60, 120, 200), (250, 250, 250), (255, 230, 60))
    IRIS = (60, 40, 30)
    EYE_AT = (0.3, -0.62, 0.2)
    BROW = ((60, 50, 20), 0.58, -0.75)
    MOUTH = ((0.0, -0.42), 1.15, (180, 120, 40))
    HEAD_Z = 3.45

    def build(self):
        peel = _mat_bump(material("banana", (250, 220, 60), rough=0.45, coat=0.3), "NOISE", 6, 0.1)
        face = _blob("bananino_face", 1.0, 0.72, 0.7, 1.45)
        face.rotation_euler = (0, math.radians(14), 0)
        self.face = self.part(face, peel)
        tip = kit.cylinder("bananino_tip", 0.1, 0.35, r2=0.07)
        tip.location = (0.3, 0, 1.5)
        self.part(tip, material("banana_tip", (70, 50, 30), rough=0.7))
        cord = tube("bananino_cord", [(0.6, 0.1, -0.9), (1.0, -0.2, -1.3), (0.8, -0.5, -1.6), (1.2, -0.7, -1.9), (1.0, -1.0, -2.2)], 0.035)
        self.part(cord, material("cord", (30, 30, 30), rough=0.5))
        return peel


class Vaultazzo(_Simple):
    """Street-smart tough guy: a steel bank-vault head, dial for a nose, pinstripes and a fedora. 'That's a scam, yo!'"""
    KEY = "vaultazzo"
    SUIT = ((34, 34, 40), (240, 240, 240), (150, 20, 30))
    IRIS = (60, 50, 40)
    EYE_AT = (0.38, -0.66, 0.28)
    BROW = ((20, 20, 20), 0.66, -0.7)
    MOUTH = ((0.0, -0.45), 1.3, (90, 80, 80))
    eye_bias = 15

    def build(self):
        steel = _mat_bump(material("vault_steel", (130, 136, 146), metal=1.0, rough=0.35), "NOISE", 30, 0.05)
        face = kit.box("vaultazzo_face", (2.2, 1.3, 2.0))
        kit.subsurf(face, 2)
        self.face = self.part(face, steel)
        dial = kit.cylinder("vaultazzo_dial", 0.22, 0.12, seg=48)
        dial.location, dial.rotation_euler = (0, -0.68, 0.0), (math.radians(90), 0, 0)
        self.part(dial, material("vault_dial", (40, 40, 44), metal=0.9, rough=0.2))
        for s in (-1, 1):
            bolt = kit.cylinder(f"vaultazzo_hinge{s}", 0.1, 0.5)
            bolt.location = (s * 1.08, -0.4, s * 0.4)
            self.part(bolt, material("vault_gold", (210, 170, 70), metal=1.0, rough=0.2))
        hat = material("fedora_dark", (28, 28, 32), rough=0.6)
        brim = kit.cylinder("vaultazzo_brim", 1.5, 0.07)
        brim.location, brim.rotation_euler = (0, 0, 1.0), (math.radians(-6), 0, 0)
        self.part(brim, hat)
        crown = kit.cylinder("vaultazzo_crown", 0.95, 0.6, r2=0.8)
        crown.location = (0, 0.05, 1.32)
        self.part(crown, hat)
        band = kit.cylinder("vaultazzo_band", 0.96, 0.14)
        band.location = (0, 0.05, 1.1)
        self.part(band, material("fedora_band", (255, 214, 10), rough=0.5))
        return steel

    def extras(self):
        self.torso.data.materials.clear()
        self.torso.data.materials.append(_stripes("pinstripe", (34, 34, 40), (150, 150, 160), 28.0))


class Perla(_Simple):
    """Sassy, rich reporter: a glossy pink pearl with a big blonde blowout, diamonds and a tweed suit."""
    KEY = "perla"
    SUIT = ((236, 150, 180), (255, 250, 250), None)
    IRIS = (40, 120, 180)
    EYE_AT = (0.36, -0.8, 0.16)
    BROW = ((150, 110, 50), 0.52, -0.95)
    MOUTH = ((0.0, -0.45), 1.2, (230, 60, 110))
    LASH = 0.07

    def build(self):
        pearl = material("pearl", (250, 226, 232), rough=0.12, coat=1.0, sheen=0.6, sss=0.2)
        face = _blob("perla_face", 1.0, 0.98, 0.95, 1.02)
        self.face = self.part(face, pearl)
        hair = material("blonde", (240, 204, 120), rough=0.35, coat=0.4)
        nt = hair.node_tree
        wave = nt.nodes.new("ShaderNodeTexWave")
        wave.wave_type = "BANDS"
        wave.bands_direction = "Z"
        wave.inputs["Scale"].default_value = 14
        wave.inputs["Distortion"].default_value = 5
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.2
        nt.links.new(wave.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], nt.nodes["Principled BSDF"].inputs["Normal"])

        def deform(x, y, z):
            x, y, z = x * 1.25, y * 1.15, z * 1.2
            if z < 0:
                x *= 1 + 0.25 * min(1.0, -z)
            return x, y + 0.12, z + 0.15

        def keep(x, y, z):
            if z < -0.95:
                return False
            if y < -0.35 and z < 0.55 - 0.12 * x and abs(x) < 0.8:
                return False
            return True
        blow = sphere("perla_hair", 1.0, 64, 48, deform=deform, keep=keep)
        kit.mod(blow, "SOLIDIFY", thickness=0.14, offset=-1)
        kit.subsurf(blow, 2)
        self.part(blow, hair)
        for s in (-1, 1):
            curl = _blob(f"perla_curl{s}", 0.42, loc=(s * 1.05, -0.2, -0.95))
            self.part(curl, hair)
            gem = _blob(f"perla_diamond{s}", 0.12, 1, 1, 1.3, (s * 0.98, -0.25, -0.45))
            self.part(gem, material("diamond", (240, 250, 255), rough=0.0, transmission=1.0))
        shades = material("shades_pink", (240, 80, 140), rough=0.1, metal=0.4)
        for s in (-1, 1):
            lens = _blob(f"perla_shade{s}", 1.0, 0.26, 0.05, 0.16, (s * 0.33, -0.55, 0.95))
            lens.rotation_euler = (math.radians(-35), 0, 0)
            self.part(lens, shades)
        return pearl

    def extras(self):
        pm = material("pearls", (250, 244, 236), rough=0.1, coat=1.0)
        for i in range(15):
            a = math.radians(-70 + i * 10)
            b = _blob(f"perla_neck{i}", 0.07, loc=(0.5 * math.sin(a), -0.45 - 0.2 * math.cos(a), 2.05 - 0.35 * math.cos(a)))
            self.part(b, pm, body=True)


class Trofeo(_Simple):
    """Hype bragger: a gold trophy cup head. Everything he does is 'tremendous, the best, believe me'."""
    KEY = "trofeo"
    SUIT = ((20, 30, 70), (250, 250, 250), (220, 30, 40))
    IRIS = (60, 90, 140)
    EYE_AT = (0.34, -0.85, 0.2)
    BROW = ((120, 90, 20), 0.55, -1.0)
    MOUTH = ((0.0, -0.4), 1.25, (160, 100, 30))

    def build(self):
        gold = material("trophy_gold", (245, 196, 60), metal=1.0, rough=0.18)
        cup = kit.cylinder("trofeo_face", 1.05, 1.8, seg=64, r2=0.7)
        cup.rotation_euler = (math.radians(180), 0, 0)
        kit.mod(cup, "BEVEL", width=0.1, segments=4)
        self.face = self.part(cup, gold)
        rim = tube("trofeo_rim", [(1.07 * math.cos(a), 1.07 * math.sin(a), 0.9) for a in [2 * math.pi * i / 48 for i in range(48)]], 0.08, closed=True)
        self.part(rim, gold)
        for s in (-1, 1):
            h = tube(f"trofeo_handle{s}", [(s * 0.95, 0, 0.6), (s * 1.5, 0, 0.55), (s * 1.45, 0, -0.1), (s * 0.85, 0, -0.35)], 0.09)
            self.part(h, gold)
        star = tube("trofeo_star", [(0.5 * math.cos(math.radians(90 + i * 144)) * 0.6, -0.95, 1.35 + 0.3 * math.sin(math.radians(90 + i * 144))) for i in range(6)], 0.05)
        self.part(star, kit.emission("star_glow", (255, 230, 120), 5))
        return gold


class Unicornio(_Simple):
    """Tech-billionaire wannabe: a unicorn in a grey hoodie and earbuds, posting 'visionary' takes at 3 AM."""
    KEY = "unicornio"
    SUIT = ((110, 112, 120), (60, 62, 70), None)
    IRIS = (150, 60, 200)
    EYE_AT = (0.38, -0.7, 0.3)
    BROW = ((200, 120, 230), 0.66, -0.88)
    MOUTH = ((0.0, -0.35), 1.2, (200, 120, 160))

    def build(self):
        white = material("uni_white", (250, 248, 252), rough=0.5, sss=0.2)
        face = _blob("unicornio_face", 1.0, 0.95, 1.05, 1.0)
        self.face = self.part(face, white)
        horn = kit.cylinder("unicornio_horn", 0.2, 1.1, r2=0.0)
        horn.location, horn.rotation_euler = (0, -0.35, 1.35), (math.radians(-15), 0, 0)
        self.part(horn, _stripes("horn", (255, 214, 10), (255, 160, 220), 10, axis="Z"))
        mane = material("mane", (170, 120, 255), rough=0.4)
        for i, (x, z) in enumerate([(-0.3, 0.95), (0.0, 1.0), (0.3, 0.95), (0.55, 0.75), (-0.55, 0.75)]):
            self.part(_blob(f"unicornio_mane{i}", 0.3, loc=(x, 0.25, z)), mane)
        for s in (-1, 1):
            self.part(_blob(f"unicornio_ear{s}", 0.22, 0.6, 0.5, 1.3, (s * 0.6, 0.1, 0.95)), white)
            bud = _blob(f"unicornio_bud{s}", 0.1, loc=(s * 0.98, -0.1, 0.0))
            self.part(bud, material("airbud", (252, 252, 252), rough=0.2))
        return white


class Ringella(_Simple):
    """Unbothered influencer: her head is a glowing ring light; phone always up, never stressed."""
    KEY = "ringella"
    SUIT = ((250, 240, 230), (240, 220, 200), None)
    IRIS = (110, 70, 40)
    EYE_AT = (0.3, -0.22, 0.18)
    BROW = ((120, 80, 50), 0.46, -0.28)
    MOUTH = ((0.0, -0.32), 1.05, (220, 110, 120))
    LASH = 0.06
    eye_bias = 18

    def build(self):
        skin = material("ring_face", (246, 214, 190), rough=0.4, sss=0.3)
        face = kit.cylinder("ringella_face", 0.85, 0.3, seg=64)
        face.rotation_euler = (math.radians(90), 0, 0)
        kit.mod(face, "BEVEL", width=0.12, segments=4)
        self.face = self.part(face, skin)
        ring = tube("ringella_ring", [(1.15 * math.cos(a), 0.0, 1.15 * math.sin(a)) for a in [2 * math.pi * i / 64 for i in range(64)]], 0.2, closed=True)
        self.part(ring, kit.emission("ringlight", (255, 248, 236), 8))
        return skin

    def extras(self):
        phone = kit.box("ringella_phone", (0.4, 0.05, 0.75), smooth=False)
        phone.location, phone.rotation_euler = (0.95, -1.9, 1.9), (math.radians(-10), 0, math.radians(-15))
        self.part(phone, material("phone_case", (255, 170, 200), rough=0.3), body=True)


class Patatino(_Simple):
    """Conspiracy uncle: a potato in a tinfoil hat who thinks EVERYTHING is a scam (sometimes he's right)."""
    KEY = "patatino"
    SUIT = ((110, 90, 60), (220, 200, 160), None)
    IRIS = (70, 110, 60)
    EYE_AT = (0.36, -0.82, 0.22)
    BROW = ((60, 40, 20), 0.6, -1.0)
    MOUTH = ((0.0, -0.45), 1.25, (140, 90, 60))

    def build(self):
        tater = _mat_bump(material("potato", (196, 150, 90), rough=0.85), "NOISE", 5, 0.5)
        face = _blob("patatino_face", 1.0, 0.95, 0.9, 1.15)
        face.rotation_euler = (0, math.radians(8), 0)
        self.face = self.part(face, tater)
        foil = _mat_bump(material("tinfoil", (220, 222, 228), metal=1.0, rough=0.2), "VORONOI", 6, 0.6)
        hat = kit.cylinder("patatino_foil", 0.85, 1.2, r2=0.05)
        hat.location, hat.rotation_euler = (0.05, 0.05, 1.45), (0, math.radians(8), 0)
        self.part(hat, foil)
        return tater


class Kettlebello(_Simple):
    """Overly intense fitness coach: a kettlebell head with a sweatband. 'Protect your password like your gains!'"""
    KEY = "kettlebello"
    SUIT = ((30, 30, 34), (255, 214, 10), None)
    IRIS = (40, 40, 40)
    EYE_AT = (0.36, -0.86, 0.05)
    BROW = ((20, 20, 20), 0.38, -1.0)
    MOUTH = ((0.0, -0.45), 1.35, (120, 120, 130))

    def build(self):
        iron = _mat_bump(material("kettle_iron", (40, 42, 46), metal=0.6, rough=0.45), "NOISE", 25, 0.1)
        face = _blob("kettlebello_face", 1.0, 1.05, 1.0, 0.95)
        self.face = self.part(face, iron)
        handle = tube("kettlebello_handle", [(-0.6, 0, 0.6), (-0.65, 0, 1.4), (0, 0, 1.65), (0.65, 0, 1.4), (0.6, 0, 0.6)], 0.16)
        self.part(handle, iron)
        band = kit.cylinder("kettlebello_band", 1.03, 0.2, seg=64)
        band.location = (0, 0, 0.45)
        self.part(band, material("sweat_yellow", (255, 214, 10), rough=0.8))
        return iron

    def extras(self):
        self.torso.data.materials.clear()
        self.torso.data.materials.append(material("tank", (30, 30, 34), rough=0.7))


class Screamatto(_Simple):
    """Chaotic streamer: a game-controller head in an RGB headset, always yelling into the mic."""
    KEY = "screamatto"
    SUIT = ((90, 40, 160), (30, 30, 30), None)
    IRIS = (60, 200, 120)
    EYE_AT = (0.42, -0.66, 0.22)
    BROW = ((30, 30, 30), 0.58, -0.72)
    MOUTH = ((0.0, -0.32), 1.25, (80, 60, 90))

    def build(self):
        pad = material("controller", (36, 36, 44), rough=0.35, coat=0.4)
        face = kit.box("screamatto_face", (2.6, 1.2, 1.5), deform=lambda x, y, z: (x, y, z - 0.25 * (x / 1.3) ** 2 if z < 0 else z))
        kit.subsurf(face, 3)
        self.face = self.part(face, pad)
        for i, (x, z, c) in enumerate([(1.0, 0.25, (60, 200, 90)), (1.15, 0.05, (230, 60, 60)), (0.85, 0.05, (60, 120, 240)), (1.0, -0.15, (250, 200, 40))]):
            b = sphere(f"screamatto_btn{i}", 0.08)
            b.location = (x, -0.62, z)
            self.part(b, kit.emission(f"btn{i}", c, 4))
        rgb = kit.emission("rgb", (180, 60, 255), 8)
        band = tube("screamatto_band", [(-1.0, 0.1, 0.2), (-0.8, 0.1, 1.0), (0, 0.1, 1.25), (0.8, 0.1, 1.0), (1.0, 0.1, 0.2)], 0.07)
        self.part(band, material("headset_blk", (20, 20, 24), rough=0.4))
        for s in (-1, 1):
            cup = kit.cylinder(f"screamatto_cup{s}", 0.35, 0.25)
            cup.location, cup.rotation_euler = (s * 1.12, 0.05, 0.15), (0, math.radians(90), 0)
            self.part(cup, material("headset_blk", (20, 20, 24), rough=0.4))
            glow = tube(f"screamatto_glow{s}", [(s * 1.26, 0.05 + 0.3 * math.cos(a), 0.15 + 0.3 * math.sin(a)) for a in [2 * math.pi * i / 24 for i in range(24)]], 0.03, closed=True)
            self.part(glow, rgb)
        return pad


class Flamingotti(_Simple):
    """Deadpan, deep-voiced night-shift guy: a pink flamingo in aviators and a white linen suit, neon-sunset calm."""
    KEY = "flamingotti"
    SUIT = ((244, 240, 232), (60, 220, 210), None)
    IRIS = (30, 24, 20)
    EYE_R = 0.22
    EYE_AT = (0.4, -0.7, 0.3)
    BROW = ((200, 70, 120), 0.58, -0.86)
    MOUTH = ((0.0, -0.3), 0.9, (230, 120, 160))
    eye_bias = 42

    def build(self):
        pink = _mat_bump(material("flamingo", (255, 128, 170), rough=0.75, sheen=0.8), "NOISE", 30, 0.1)
        face = _blob("flamingotti_face", 1.0, 0.92, 0.95, 1.0)
        self.face = self.part(face, pink)
        beak = kit.cylinder("flamingotti_beak", 0.32, 1.0, r2=0.1)
        beak.location, beak.rotation_euler = (0, -1.05, -0.35), (math.radians(115), 0, 0)
        self.part(beak, material("beak", (250, 236, 220), rough=0.4))
        tip = kit.cylinder("flamingotti_tip", 0.12, 0.3, r2=0.02)
        tip.location, tip.rotation_euler = (0, -1.45, -0.62), (math.radians(140), 0, 0)
        self.part(tip, material("beak_tip", (20, 20, 22), rough=0.4))
        frame = material("aviator_gold", (220, 180, 90), metal=1.0, rough=0.2)
        tint = material("aviator_tint", (60, 220, 210), rough=0.02, metal=0.6)
        for s in (-1, 1):
            self.part(_blob(f"flamingotti_lens{s}", 1.0, 0.3, 0.05, 0.2, (s * 0.4, -0.95, 0.55)), tint)
        self.part(tube("flamingotti_bar", [(-0.7, -0.95, 0.62), (0, -1.0, 0.66), (0.7, -0.95, 0.62)], 0.025), frame)
        crest = material("crest", (255, 90, 150), rough=0.6)
        for i in range(3):
            self.part(tube(f"flamingotti_crest{i}", [(0, 0.1, 0.9), (0.05 * (i - 1), 0.35 + 0.1 * i, 1.25), (0.1 * (i - 1), 0.7 + 0.1 * i, 1.2)], 0.06), crest)
        return pink


CAST = {c.KEY if hasattr(c, "KEY") and c.KEY else k: c for k, c in {
    "gavelini": Gavelini, "lockarella": Lockarella, "phishino": Phishino,
    "velvetto": Velvetto, "tonno": Tonno, "thunderini": Thunderini, "pallonetto": Pallonetto,
    "breakina": Breakina, "trafficone": Trafficone, "firewallo": Firewallo, "nonna": Nonna,
    "capibarra": Capibarra, "cookini": Cookini, "hotspotto": Hotspotto, "bitcoino": Bitcoino, "bananino": Bananino,
    "vaultazzo": Vaultazzo, "perla": Perla, "trofeo": Trofeo, "unicornio": Unicornio, "ringella": Ringella,
    "patatino": Patatino, "kettlebello": Kettlebello, "screamatto": Screamatto, "flamingotti": Flamingotti}.items()}
