"""Small helpers over bpy: meshes, materials, curves. Everything is built from code."""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Vector


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def link(obj, parent=None):
    bpy.context.scene.collection.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


def empty(name, loc=(0, 0, 0), parent=None):
    e = bpy.data.objects.new(name, None)
    e.location = loc
    return link(e, parent)


def _obj_from_bm(name, bm, smooth=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    return bpy.data.objects.new(name, me)


def sphere(name, r=1.0, seg=48, rings=32, deform=None, keep=None, smooth=True):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, radius=r)
    if deform:
        for v in bm.verts:
            v.co = Vector(deform(*v.co))
    if keep:
        kill = [v for v in bm.verts if not keep(*v.co)]
        bmesh.ops.delete(bm, geom=kill, context="VERTS")
    return _obj_from_bm(name, bm, smooth)


def box(name, size=(1, 1, 1), deform=None, smooth=True):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=6, use_grid_fill=True)
    for v in bm.verts:
        v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
        if deform:
            v.co = Vector(deform(*v.co))
    return _obj_from_bm(name, bm, smooth)


def cylinder(name, r=1.0, depth=1.0, seg=48, smooth=True, r2=None):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r, radius2=r if r2 is None else r2, depth=depth)
    return _obj_from_bm(name, bm, smooth)


def poly(name, pts2d, plane="xz", depth=0.0):
    """A flat filled polygon (n-gon) from 2D points, in the XZ plane by default (facing -Y)."""
    bm = bmesh.new()
    vs = []
    for (a, b) in pts2d:
        co = (a, depth, b) if plane == "xz" else (a, b, depth)
        vs.append(bm.verts.new(co))
    bm.faces.new(vs)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=3, use_grid_fill=True)
    return _obj_from_bm(name, bm, smooth=True)


def mod(obj, kind, **kw):
    m = obj.modifiers.new(kind.lower(), kind)
    for k, v in kw.items():
        setattr(m, k, v)
    return m


def subsurf(obj, levels=2):
    return mod(obj, "SUBSURF", levels=levels, render_levels=levels)


def shrinkwrap(obj, target, offset=0.003, axis="Y"):
    m = mod(obj, "SHRINKWRAP", target=target, wrap_method="PROJECT", offset=offset,
            use_negative_direction=True, use_positive_direction=True)
    setattr(m, f"use_project_{axis.lower()}", True)
    return m


def tube(name, pts, radius, closed=False, res=12, caps=True):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 6
    cu.use_fill_caps = caps
    sp = cu.splines.new("NURBS")
    sp.points.add(len(pts) - 1)
    for p, co in zip(sp.points, pts):
        p.co = (co[0], co[1], co[2], 1.0)
    sp.use_endpoint_u = not closed
    sp.use_cyclic_u = closed
    sp.order_u = 3 if len(pts) >= 3 else 2
    sp.resolution_u = res
    return bpy.data.objects.new(name, cu)


# ---------------------------------------------------------------- materials

def _bsdf(m):
    nt = m.node_tree
    return nt.nodes.get("Principled BSDF")


def material(name, color, rough=0.5, metal=0.0, sss=0.0, sss_radius=(1.0, 0.35, 0.2), coat=0.0,
             emit=None, emit_strength=0.0, alpha=1.0, transmission=0.0, sheen=0.0, spec=0.5):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    b = _bsdf(m)
    b.inputs["Base Color"].default_value = (*srgb(color), 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Specular IOR Level"].default_value = spec
    if sss:
        b.inputs["Subsurface Weight"].default_value = sss
        b.inputs["Subsurface Radius"].default_value = sss_radius
        b.inputs["Subsurface Scale"].default_value = 0.08
    if coat:
        b.inputs["Coat Weight"].default_value = coat
    if sheen:
        b.inputs["Sheen Weight"].default_value = sheen
    if emit is not None:
        b.inputs["Emission Color"].default_value = (*srgb(emit), 1)
        b.inputs["Emission Strength"].default_value = emit_strength
    if transmission:
        b.inputs["Transmission Weight"].default_value = transmission
    if alpha < 1:
        b.inputs["Alpha"].default_value = alpha
    return m


def emission(name, color, strength=5.0):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*srgb(color), 1)
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs[0], out.inputs[0])
    return m


def image_emission(name, path, strength=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(path)
    em.inputs["Strength"].default_value = strength
    nt.links.new(tex.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs[0], out.inputs[0])
    return m


def srgb(c):
    """0-255 sRGB tuple -> linear floats."""
    def ch(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return tuple(ch(v) for v in c[:3])


def assign(obj, mat):
    if obj.data is not None:
        obj.data.materials.clear()
        obj.data.materials.append(mat)
    return obj


def area_light(name, loc, target, power, size, color=(255, 255, 255), shape="RECTANGLE", size_y=None):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy = power
    ld.shape = shape
    ld.size = size
    if size_y:
        ld.size_y = size_y
    ld.color = srgb(color)
    ob = link(bpy.data.objects.new(name, ld))
    ob.location = loc
    look_at(ob, target)
    return ob


def look_at(ob, target):
    d = Vector(target) - Vector(ob.location)
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def camera(name, loc, target, lens=50, dof_target=None, fstop=2.8):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    if dof_target is not None:
        cd.dof.use_dof = True
        cd.dof.focus_object = dof_target
        cd.dof.aperture_fstop = fstop
    ob = link(bpy.data.objects.new(name, cd))
    ob.location = loc
    look_at(ob, target)
    return ob


def cycles(samples=64, res=(1920, 1080), transparent=False):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 6
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = transparent
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    return sc


def render(path):
    bpy.context.scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def deg(v):
    return math.radians(v)


def image_alpha_emission(name, path, strength=1.0):
    """Emissive image with its alpha channel cut out (for logos/text on glass)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(path)
    em.inputs["Strength"].default_value = strength
    nt.links.new(tex.outputs["Color"], em.inputs["Color"])
    nt.links.new(tex.outputs["Alpha"], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs[0])
    return m


def plane(name, w, h, loc=(0, 0, 0), rot=(0, 0, 0)):
    bm = bmesh.new()
    vs = [bm.verts.new((x * w / 2, 0, z * h / 2)) for x, z in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    bm.faces.new(vs)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    uv = me.uv_layers.new()
    for li, (u, v) in zip(range(4), ((0, 0), (1, 0), (1, 1), (0, 1))):
        uv.data[li].uv = (u, v)
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    ob.rotation_euler = rot
    return link(ob)


def arc_panel(name, radius, height, span_deg, center=(0, 0, 0), seg=96, z0=0.0, facing_in=True):
    """A curved vertical panel (part of a cylinder), with U running along the arc."""
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new()
    cols = []
    for i in range(seg + 1):
        a = math.radians(-span_deg / 2 + span_deg * i / seg)
        x, y = center[0] + radius * math.sin(a), center[1] + radius * math.cos(a)
        cols.append((bm.verts.new((x, y, z0)), bm.verts.new((x, y, z0 + height)), i / seg))
    for (a0, a1, u0), (b0, b1, u1) in zip(cols, cols[1:]):
        f = bm.faces.new((a0, b0, b1, a1) if facing_in else (a0, a1, b1, b0))
        uvs = ((u0, 0), (u1, 0), (u1, 1), (u0, 1)) if facing_in else ((u0, 0), (u0, 1), (u1, 1), (u1, 0))
        for loop, uv in zip(f.loops, uvs):
            loop[uvl].uv = uv
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return link(bpy.data.objects.new(name, me))
