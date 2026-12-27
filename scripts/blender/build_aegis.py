"""Build AEGIS-01, the proposed spacecraft, and a cutaway of its plasma engine.

    blender --background --factory-startup --python scripts/blender/build_aegis.py -- --out frontend/public/assets/models [--render <folder>] [--only sling|manta]

Original work made entirely by this script: no third-party meshes, textures or fonts. All dimensions come from
backend/app/aegis/spacecraft.py, so the picture, the laboratory and the tests describe the same spacecraft.

Outputs   aegis-01.glb       every part is an empty named "part_<id>" with its meshes below it; wings unfold through nested hinges
          hall-cutaway.glb   the Hall thruster with a quarter removed; parts "engine_<id>"
          aegis-02.glb       the flat, dodging satellite (backend/app/aegis/manta.py); same naming as aegis-01.glb
          sling.glb          a kinetic launcher (chamber, arm, tunnel, buildings) and its projectile; parts "sling_<id>"
          launcher.glb       a rocket of the SSLV class with separable stages, nose cone and pad: "stage_<id>", "fairing_L/R", "pad"
Axes      Blender +X flight direction, +Z zenith, wings along Y. In glTF / three.js: forward +X, up +Y, wings along Z.
"""
import json
import math
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.aegis import manta as mt, spacecraft as sc  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
arg = lambda k, d=None: argv[argv.index(k) + 1] if k in argv else d  # noqa: E731
OUT, RENDER, TMP = Path(arg("--out", str(ROOT / "frontend/public/assets/models"))).resolve(), arg("--render"), Path(tempfile.mkdtemp(prefix="aegis"))
random.seed(7)
rng = np.random.default_rng(7)
bpy.ops.wm.read_factory_settings(use_empty=True)
BX, BY, BZ = sc.BUS


# ------------------------------------------------------------------ textures (numpy -> image)
def image(name, rgb, data=False):
    h, w = rgb.shape[:2]
    img = bpy.data.images.new(name, w, h)
    if data:
        img.colorspace_settings.name = "Non-Color"
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = np.clip(rgb, 0, 1)
    img.pixels.foreach_set(px[::-1].ravel())
    img.filepath_raw, img.file_format = str(TMP / f"{name}.png"), "PNG"
    img.save()
    return img


def normals(height, strength):
    dx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * strength
    dy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * strength
    n = np.stack([-dx, dy, np.ones_like(dx)], -1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True) * 0.5 + 0.5


def creases(size, folds, lo, hi):
    """Tileable crumpled-foil height: a sum of randomly oriented folds."""
    y, x = np.mgrid[0:size, 0:size] / size
    h = np.zeros((size, size))
    for _ in range(folds):
        a, b = rng.integers(-hi, hi + 1, 2)
        if abs(a) + abs(b) < lo:
            continue
        warp = 0.06 * np.sin(2 * np.pi * (rng.integers(1, 4) * x + rng.random())) + 0.06 * np.sin(2 * np.pi * (rng.integers(1, 4) * y + rng.random()))
        h += np.abs((a * x + b * y + warp + rng.random()) % 1 - 0.5) / math.sqrt(a * a + b * b)
    return h


def cells():
    """One panel, 0.95 x 1.10 m: 12 x 7 solar cells with cropped corners, contact fingers, busbars and bypass diodes."""
    W, H, nx, ny = 1024, 1184, 6, 14
    y, x = np.mgrid[0:H, 0:W]
    m = 20
    u, v = (x - m) / (W - 2 * m) * nx, (y - m) / (H - 2 * m) * ny
    i, j, fu, fv = np.floor(u), np.floor(v), u % 1, v % 1
    inside = (u > 0) & (u < nx) & (v > 0) & (v < ny)
    cw, ch = (W - 2 * m) / nx, (H - 2 * m) / ny
    dx, dy = np.minimum(fu, 1 - fu) * cw, np.minimum(fv, 1 - fv) * ch
    cell = inside & (dx > 2.2) & (dy > 2.2) & (dx + dy > 15)
    shade = rng.normal(0, 1, (ny, nx))[np.clip(j, 0, ny - 1).astype(int), np.clip(i, 0, nx - 1).astype(int)]
    rgb = np.empty((H, W, 3))
    rgb[:] = (0.15, 0.085, 0.035)  # kapton between the cells
    rgb[cell] = (np.array([0.016, 0.042, 0.150])[None] * (1 + 0.16 * shade[cell])[:, None])
    fingers = cell & ((y % 5) == 0)
    rgb[fingers] = rgb[fingers] * 0.55 + np.array([0.09, 0.11, 0.17]) * 0.45
    bus = cell & ((np.abs(fu - 0.25) * cw < 1.1) | (np.abs(fu - 0.75) * cw < 1.1))
    rgb[bus] = (0.62, 0.64, 0.68)
    tabs = inside & ~cell & (np.abs(fv - 0) * ch < 2.5) & ((np.abs(fu - 0.25) * cw < 7) | (np.abs(fu - 0.75) * cw < 7))
    rgb[tabs] = (0.75, 0.75, 0.78)
    orm = np.ones((H, W, 3))
    orm[..., 1], orm[..., 2] = np.where(cell, 0.16, 0.55), np.where(bus | tabs, 1.0, np.where(cell, 0.55, 0.0))
    return image("cells", rgb ** (1 / 2.2)), image("cells_orm", orm, True)


def material(name, color, metal=0.0, rough=0.5, tex=None, orm=None, bump=None, coat=0.0, emit=None, bump_scale=1.0, tint=True):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt, b = m.node_tree, m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value, b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value = (*color, 1), metal, rough
    b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = coat, 0.05
    if emit:
        b.inputs["Emission Color"].default_value, b.inputs["Emission Strength"].default_value = (*emit, 1), 1.0

    def node(img):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = img
        return t
    if tex:
        nt.links.new(node(tex).outputs["Color"], b.inputs["Base Color"])
    if orm:
        s = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(node(orm).outputs["Color"], s.inputs["Color"])
        nt.links.new(s.outputs["Green"], b.inputs["Roughness"])
        nt.links.new(s.outputs["Blue"], b.inputs["Metallic"])
    if bump:
        n = nt.nodes.new("ShaderNodeNormalMap")
        n.inputs["Strength"].default_value = bump_scale
        nt.links.new(node(bump).outputs["Color"], n.inputs["Color"])
        nt.links.new(n.outputs["Normal"], b.inputs["Normal"])
    return m


foil_h = creases(1024, 46, 3, 9) + 0.35 * creases(1024, 40, 10, 26)
foil_n = image("foil_n", normals(foil_h, 26), True)
yy, xx = np.mgrid[0:256, 0:256]
weave = ((xx // 16 + yy // 16) % 4 < 2).astype(float)
fine = np.where(weave > 0, np.sin(xx * 2 * np.pi / 8), np.sin(yy * 2 * np.pi / 8)) * 0.5 + 0.5
carbon_t = image("carbon", (0.022 + 0.03 * weave * (0.6 + 0.4 * fine))[..., None].repeat(3, 2) ** (1 / 2.2))
ty, tx = np.mgrid[0:512, 0:512]
osr = np.minimum(np.minimum(tx % 64, 63 - tx % 64), np.minimum(ty % 64, 63 - ty % 64))
osr_t = image("osr", np.where(osr < 1.5, 0.45, 0.90 + 0.03 * rng.random((8, 8))[ty // 64, tx // 64])[..., None].repeat(3, 2))
osr_orm = image("osr_orm", np.stack([np.ones((512, 512)), np.where(osr < 1.5, 0.7, 0.10), np.where(osr < 1.5, 0, 0.45)], -1), True)
cloth_h = 0.5 * (np.sin(tx * 2 * np.pi / 8) * np.sin(ty * 2 * np.pi / 8)) + 3 * creases(512, 16, 1, 4)
cloth_n = image("cloth_n", normals(cloth_h, 1.1), True)
cell_t, cell_orm = cells()

MAT = {
    "gold": material("foil_gold", (0.95, 0.62, 0.22), 1.0, 0.27, bump=foil_n, bump_scale=0.62),
    "black_foil": material("foil_black", (0.025, 0.025, 0.028), 0.35, 0.42, bump=foil_n, bump_scale=0.7),
    "cells": material("solar_cells", (1, 1, 1), 0.5, 0.2, tex=cell_t, orm=cell_orm, coat=0.6),
    "carbon": material("carbon_fibre", (1, 1, 1), 0.0, 0.38, tex=carbon_t, coat=0.35),
    "osr": material("radiator_tiles", (1, 1, 1), 0.4, 0.1, tex=osr_t, orm=osr_orm),
    "cloth": material("beta_cloth", (0.78, 0.78, 0.76), 0.0, 0.72, bump=cloth_n, bump_scale=0.55),
    "alu": material("aluminium", (0.74, 0.76, 0.79), 1.0, 0.34),
    "alu_dark": material("aluminium_anodised", (0.10, 0.11, 0.125), 0.9, 0.42),
    "iridite": material("aluminium_gold_chromate", (0.70, 0.58, 0.34), 1.0, 0.36),
    "steel": material("steel", (0.60, 0.60, 0.62), 1.0, 0.22),
    "titanium": material("titanium", (0.50, 0.47, 0.44), 1.0, 0.33),
    "niobium": material("nozzle_alloy", (0.20, 0.165, 0.15), 0.95, 0.40),
    "ceramic": material("boron_nitride", (0.87, 0.85, 0.80), 0.0, 0.62),
    "scorched": material("boron_nitride_worn", (0.30, 0.24, 0.20), 0.0, 0.75),
    "copper": material("copper_winding", (0.86, 0.38, 0.20), 1.0, 0.33),
    "iron": material("magnetic_iron", (0.28, 0.29, 0.32), 1.0, 0.45),
    "anode": material("anode_steel", (0.78, 0.74, 0.68), 1.0, 0.25),
    "white": material("white_paint", (0.86, 0.87, 0.88), 0.0, 0.45),
    "black": material("black_optical", (0.006, 0.006, 0.007), 0.0, 0.62),
    "glass": material("lens_glass", (0.015, 0.03, 0.06), 0.1, 0.03, coat=1.0),
    "board": material("electronics_box", (0.13, 0.15, 0.19), 0.85, 0.40),
    "green": material("connector_green", (0.03, 0.17, 0.09), 0.1, 0.5),
    "cable": material("cable_white", (0.80, 0.78, 0.72), 0.0, 0.6),
    "orange": material("safety_orange", (0.90, 0.24, 0.03), 0.0, 0.5),
    "ink": material("marking", (0.035, 0.04, 0.06), 0.0, 0.6),
    "ink_white": material("marking_white", (0.92, 0.92, 0.94), 0.0, 0.6),
}


# ------------------------------------------------------------------ geometry helpers
def empty(name, parent=None, at=(0, 0, 0), **props):
    o = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(o)
    o.parent, o.location = parent, at
    for k, v in props.items():
        o[k] = v
    return o


def finish(bm, name, mat, parent, at=(0, 0, 0), rot=None, smooth=35):
    me = bpy.data.meshes.new(name)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    for m in (mat if isinstance(mat, (list, tuple)) else [mat]):
        me.materials.append(MAT[m])
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    o.parent, o.location = parent, at
    if rot is not None:
        o.rotation_euler = rot
    if smooth:
        me.shade_smooth()
        me.set_sharp_from_angle(angle=math.radians(smooth))
    return o


def box(name, size, mat, parent, at=(0, 0, 0), rot=None, bevel=0.004, seg=2, uv=1.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    if bevel:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=min(bevel, min(size) * 0.45), segments=seg, affect="EDGES", profile=0.5)
    layer = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        n = [abs(c) for c in f.normal]
        ax = n.index(max(n))
        for l in f.loops:
            c = l.vert.co
            l[layer].uv = [(c.y, c.z), (c.x, c.z), (c.x, c.y)][ax][0] * uv, [(c.y, c.z), (c.x, c.z), (c.x, c.y)][ax][1] * uv
    return finish(bm, name, mat, parent, at, rot)


AXIS = {"x": Matrix.Rotation(math.pi / 2, 4, "Y"), "-x": Matrix.Rotation(-math.pi / 2, 4, "Y"), "y": Matrix.Rotation(-math.pi / 2, 4, "X"), "-y": Matrix.Rotation(math.pi / 2, 4, "X"), "z": Matrix.Identity(4), "-z": Matrix.Rotation(math.pi, 4, "X")}


def lathe(name, profile, mat, parent, at=(0, 0, 0), axis="z", seg=48, sweep=360.0, start=0.0, closed=False, rot=None, smooth=35):
    """Turn a profile [(radius, height)] around its axis. closed: the profile is a loop, and a partial sweep gets solid end faces."""
    bm = bmesh.new()
    full = sweep >= 359.99
    n = seg if full else max(3, round(seg * sweep / 360))
    rings = []
    for k in range(n if full else n + 1):
        a = math.radians(start + sweep * k / n)
        rings.append([bm.verts.new((r * math.cos(a), r * math.sin(a), h)) for r, h in profile])
    m = len(profile)
    for k in range(len(rings) if full else len(rings) - 1):
        A, B = rings[k], rings[(k + 1) % len(rings)]
        for i in range(m if closed else m - 1):
            q = [A[i], A[(i + 1) % m], B[(i + 1) % m], B[i]]
            q = [v for i_, v in enumerate(q) if (v.co - q[i_ - 1].co).length > 1e-9]
            if len(q) > 2:
                bm.faces.new(q)
    if closed and not full:
        bm.faces.new(rings[0])
        bm.faces.new(rings[-1])
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    layer = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        for l in f.loops:
            c = l.vert.co
            l[layer].uv = (math.atan2(c.y, c.x) / math.pi, c.z * 4)
    if axis != "z":
        bmesh.ops.transform(bm, matrix=AXIS[axis], verts=bm.verts)
    return finish(bm, name, mat, parent, at, rot, smooth)


def cyl(name, r, h, mat, parent, at=(0, 0, 0), axis="z", seg=32, bevel=0.0, r2=None, rot=None):
    r2 = r if r2 is None else r2
    b = min(bevel, h * 0.4, r * 0.4)
    prof = [(0, -h / 2), (r - b, -h / 2), (r, -h / 2 + b), (r2, h / 2 - b), (r2 - b, h / 2), (0, h / 2)] if b else [(0, -h / 2), (r, -h / 2), (r2, h / 2), (0, h / 2)]
    return lathe(name, prof, mat, parent, at, axis, seg, rot=rot)


def tube(name, points, r, mat, parent, bend=6):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution, cu.resolution_u, cu.use_fill_caps = "3D", r, 3, bend, True
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(len(points) - 1)
    for p, c in zip(sp.bezier_points, points):
        p.co, p.handle_left_type, p.handle_right_type = c, "AUTO", "AUTO"
    tmp = bpy.data.objects.new(name, cu)
    bpy.context.collection.objects.link(tmp)
    me = bpy.data.meshes.new_from_object(tmp)
    bpy.data.objects.remove(tmp)
    me.materials.clear()
    me.materials.append(MAT[mat])
    me.shade_smooth()
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    o.parent = parent
    return o


def blanket(name, w, h, parent, at, rot, mat="gold", holes=(), puff=0.012, div=56):
    """A foil blanket: a crumpled, slightly puffed sheet, pinned down along its edges. holes: (x, y, radius)."""
    nx, ny = div, max(8, round(div * h / w))
    bm = bmesh.new()
    seed = rng.random(6) * 10
    g = []
    for j in range(ny + 1):
        row = []
        for i in range(nx + 1):
            x, y = (i / nx - 0.5) * w, (j / ny - 0.5) * h
            edge = min(1.0, 14 * min(i / nx, 1 - i / nx, j / ny, 1 - j / ny))
            z = puff * edge * (0.45 + 0.35 * math.sin(7 * x + seed[0]) * math.sin(6 * y + seed[1]) + 0.3 * abs(math.sin(13 * x + 9 * y + seed[2])) + 0.24 * abs(math.sin(17 * y - 8 * x + seed[3])))
            row.append(bm.verts.new((x, y, z)))
        g.append(row)
    for j in range(ny):
        for i in range(nx):
            q = [g[j][i], g[j][i + 1], g[j + 1][i + 1], g[j + 1][i]]
            c = sum((v.co for v in q), Vector()) / 4
            if not any((c.x - a) ** 2 + (c.y - b) ** 2 < r * r for a, b, r in holes):
                bm.faces.new(q)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    layer = bm.loops.layers.uv.new("UVMap")
    ou, ov = rng.random(2)
    for f in bm.faces:
        for l in f.loops:
            l[layer].uv = (l.vert.co.x * 1.7 + ou, l.vert.co.y * 1.7 + ov)
    o = finish(bm, name, mat, parent, at, rot, smooth=180)
    n = max(2, round(w / 0.16))
    for sy in (-1, 1):  # fastening buttons
        for i in range(n):
            x, y = (i + 0.5) / n * w - w / 2, sy * (h / 2 - 0.014)
            if not any((x - a) ** 2 + (y - b) ** 2 < (r + 0.02) ** 2 for a, b, r in holes):
                cyl(f"{name}_button", 0.006, 0.004, "iridite", o, (x, y, puff * 0.25), seg=12)
    return o


def label(text, size, parent, at, rot, mat="ink", hull=0.0):
    """hull: radius of the cylinder the lettering is wrapped around (0 = flat)."""
    cu = bpy.data.curves.new("text", "FONT")
    cu.body, cu.size, cu.align_x, cu.align_y, cu.resolution_u = text, size, "CENTER", "CENTER", 3
    cu.space_character = 1.12
    tmp = bpy.data.objects.new("text", cu)
    bpy.context.collection.objects.link(tmp)
    me = bpy.data.meshes.new_from_object(tmp)
    bpy.data.objects.remove(tmp)
    if hull:
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.triangulate(bm, faces=bm.faces)
        bmesh.ops.subdivide_edges(bm, edges=[e for e in bm.edges if e.calc_length() > hull * 0.08], cuts=4, use_grid_fill=False)
        for v in bm.verts:
            a = v.co.x / hull
            v.co = (hull * math.sin(a), v.co.y, hull * (math.cos(a) - 1))
        bm.to_mesh(me)
        bm.free()
    me.materials.clear()
    me.materials.append(MAT[mat])
    o = bpy.data.objects.new(f"label_{text}", me)
    bpy.context.collection.objects.link(o)
    o.parent, o.location, o.rotation_euler = parent, at, rot
    return o


def bolts(name, spots, parent, axis, r=0.0045, h=0.004, mat="steel"):
    for p in spots:
        cyl(name, r, h, mat, parent, p, axis, seg=6)


def loft(name, rings, mat, parent, at=(0, 0, 0), uv=0.5):
    """Skin over closed rings of points (all with the same number of points), with end caps."""
    bm = bmesh.new()
    v = [[bm.verts.new(p) for p in r] for r in rings]
    n = len(v[0])
    for a, b in zip(v, v[1:]):
        for i in range(n):
            bm.faces.new((a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]))
    bm.faces.new(v[0]); bm.faces.new(v[-1])
    layer = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        for l in f.loops:
            l[layer].uv = ((l.vert.co.x + l.vert.co.z) * uv, l.vert.co.y * uv)
    return finish(bm, name, mat, parent, at, smooth=40)


R = math.radians


# ------------------------------------------------------------------ the plasma engine (also used for the cutaway)
def hall_engine(parent, sweep=360.0, names=None):
    """Hall thruster of the SPT-100 class, exhaust towards local +Z, millimetre profile. names: parent per component for the cutaway."""
    get = names or (lambda k: parent)
    s0 = -45.0 if sweep < 360 else 0.0
    mm = lambda pts: [(r / 1000, h / 1000) for r, h in pts]  # noqa: E731
    turn = lambda n, pts, mat, comp: lathe(n, mm(pts), mat, get(comp), seg=96, sweep=sweep, start=s0, closed=True)  # noqa: E731
    out, inn = sc.HALL["channel_mm"] / 2, sc.HALL["channel_mm"] * 0.35  # 100 mm outside, 70 mm inside, as the SPT-100
    turn("channel_outer", [(out, 0), (out + 6, 0), (out + 6, 46), (out, 46)], "ceramic", "channel")
    turn("channel_inner", [(inn - 6, 0), (inn, 0), (inn, 46), (inn - 6, 46)], "ceramic", "channel")
    turn("channel_floor", [(inn - 6, -5), (out + 6, -5), (out + 6, 0), (inn - 6, 0)], "ceramic", "channel")
    for a, b in ((out - 0.4, out + 6.2), (inn - 6.2, inn + 0.4)):  # the last centimetre is eroded by ions
        turn("channel_worn", [(a, 36), (b, 46.3), (a if a < b - 3 and b > out else a, 46.3)] if False else [(a, 37), (b, 37), (b, 46.4), (a, 46.4)], "scorched", "channel")
    turn("anode", [(inn + 3, 3), (out - 3, 3), (out - 3, 9), (out - 5, 11), (inn + 5, 11), (inn + 3, 9)], "anode", "anode")
    turn("back_iron", [(0.1, -13), (out + 24, -13), (out + 24, -6), (0.1, -6)], "iron", "magnet")
    turn("inner_core", [(0.1, -6), (11, -6), (11, 41), (0.1, 41)], "iron", "magnet")
    turn("inner_pole", [(0.1, 41), (inn - 7.5, 41), (inn - 7.5, 47.5), (0.1, 47.5)], "iron", "magnet")
    turn("outer_pole", [(out + 7.5, 41), (out + 24, 41), (out + 24, 47.5), (out + 7.5, 47.5)], "iron", "magnet")
    for k in range(9):  # winding layers
        turn("inner_coil", [(12, -4 + k * 4.8), (inn - 9, -4 + k * 4.8), (inn - 9, 0.2 + k * 4.8), (12, 0.2 + k * 4.8)], "copper", "coil")
    for k in range(4):
        a = R(45 + 90 * k + (0 if sweep >= 360 else 0))
        if sweep < 360 and not (R(s0) - 0.01 <= (a if a < R(s0 + sweep) + 0.3 else a - 2 * math.pi) <= R(s0 + sweep) + 0.01):
            continue
        c = (0.0665 * math.cos(a) * 1.0, 0.0665 * math.sin(a) * 1.0, 0.0)
        cyl("outer_core", 0.0045, 0.047, "iron", get("magnet"), (c[0], c[1], 0.0175), seg=20)
        for q in range(9):
            lathe("outer_coil", mm([(4.8, 0), (8.6, 0), (8.6, 4.1), (4.8, 4.1)]), "copper", get("coil"), (c[0], c[1], (-4 + q * 4.8) / 1000), seg=28, closed=True)
    for k in range(8):
        a = R(22.5 + 45 * k)
        if sweep >= 360 or -45 <= math.degrees(a) <= 225:
            cyl("pole_bolt", 0.0026, 0.003, "steel", get("magnet"), (0.0685 * math.cos(a), 0.0685 * math.sin(a), 0.0485), seg=6)


def hollow_cathode(parent, at, rot, mats=("ceramic", "alu")):
    c = empty("cathode_body", parent, at)
    c.rotation_euler = rot
    lathe("keeper", [(0.0, 0.052), (0.0024, 0.052), (0.0024, 0.0505), (0.0095, 0.049), (0.0105, 0.046), (0.0105, 0.0), (0.0, 0.0)], "anode", c, seg=32)
    lathe("cathode_sleeve", [(0.0106, 0.004), (0.013, 0.004), (0.013, 0.034), (0.0106, 0.036)], mats[0], c, seg=32, closed=True)
    lathe("cathode_base", [(0, -0.018), (0.016, -0.018), (0.016, 0.002), (0, 0.002)], mats[1], c, seg=32)
    return c


# ------------------------------------------------------------------ AEGIS-01
def spacecraft_model():
    root = empty("AEGIS_01")
    P = {p["id"]: empty(f"part_{p['id']}", root, explode=[p["explode"][0], p["explode"][2], -p["explode"][1]]) for p in sc.parts()}  # explode vector in glTF axes

    # structure: frame, decks, blankets
    s = P["structure"]
    e = 0.022
    for y in (-1, 1):
        for z in (-1, 1):
            box("frame", (BX, e, e), "alu", s, (0, y * (BY - e) / 2, z * (BZ - e) / 2), bevel=0.002)
    for x in (-1, 1):
        for z in (-1, 1):
            box("frame", (e, BY - 2 * e, e), "alu", s, (x * (BX - e) / 2, 0, z * (BZ - e) / 2), bevel=0.002)
        for y in (-1, 1):
            box("frame", (e, e, BZ - 2 * e), "alu", s, (x * (BX - e) / 2, y * (BY - e) / 2, 0), bevel=0.002)
    deck = lathe("deck", [(0.225, -0.006), (0.225, 0.006), (0.47, 0.006), (0.47, -0.006)], "iridite", s, (0.0, 0, 0.125), seg=4, closed=True, start=45, smooth=0)
    deck.scale = (1.41, 1.41, 1)
    box("aft_plate", (0.012, BY - 0.05, BZ - 0.05), "iridite", s, (-BX / 2 + 0.012, 0, 0), bevel=0.002)
    blanket("blanket_top", BX - 0.03, BY - 0.03, s, (0, 0, BZ / 2), (0, 0, 0))
    blanket("blanket_bottom", BX - 0.03, BY - 0.03, s, (0, 0, -BZ / 2), (math.pi, 0, 0), holes=((0.12, 0, 0.235),))
    blanket("blanket_aft", BY - 0.03, BZ - 0.03, s, (-BX / 2, 0, 0), (R(90), 0, R(-90)), holes=((0, 0.02, 0.095), (0, -0.30, 0.055)))
    for y in (-1, 1):
        blanket("blanket_side", BX - 0.03, BZ - 0.02, s, (0, y * BY / 2, 0), (R(90), 0, R(180) if y > 0 else 0), holes=((0, 0, 0.075),), puff=0.006, div=36)
    box("name_plate", (0.004, 0.50, 0.12), "white", s, (-BX / 2 - 0.02, 0, 0.30), bevel=0.001)
    label("AEGIS-01", 0.085, s, (-BX / 2 - 0.0232, 0, 0.30), (R(90), 0, R(-90)), "ink")

    # radiators
    rx, rz = sc.RADIATOR
    for y in (-1, 1):
        w = box("radiator_panel", (rx, 0.016, rz), "osr", P["radiators"], (-0.075, y * (BY / 2 + 0.022), 0), bevel=0.003, uv=3.1)
        for x in (-1, 1):
            for z in (-1, 1):
                cyl("radiator_mount", 0.007, 0.016, "alu", w, (x * 0.36, -y * 0.013, z * 0.38), "y", 12)
        cyl("radiator_collar", 0.088, 0.02, "alu", P["radiators"], (0, y * (BY / 2 + 0.024), 0), "y", 48, 0.003)
        label("VYOMA", 0.105, P["radiators"], (-0.27, y * (BY / 2 + 0.0308), 0.27), (R(90), 0, R(180) if y > 0 else 0))

    # Whipple shield: outer bumper on stand-offs, inner wall
    w = P["whipple_shield"]
    for off, mat, zz in ((0.075, "cloth", BZ), (0.075 - sc.SHIELD["gap_mm"] / 1000, "alu", BZ - 0.03)):
        x1, y1, x0, c = BX / 2 + off, BY / 2 + off * 0.75, BX / 2 - sc.SHIELD["wrap"], 0.07
        path = [(x0, -y1), (x1 - c, -y1)] + [(x1 - c + c * math.sin(t), -y1 + c - c * math.cos(t)) for t in np.linspace(0, math.pi / 2, 8)[1:]] + [(x1, 0.0)]
        path = path + [(x, -y) for x, y in reversed(path[:-1])]
        bm = bmesh.new()
        layer = bm.loops.layers.uv.new("UVMap")
        run = np.concatenate(([0], np.cumsum([math.dist(a, b) for a, b in zip(path, path[1:])])))
        nz = 12
        g = [[bm.verts.new((x, y, (k / nz - 0.5) * zz)) for k in range(nz + 1)] for x, y in path]
        for i in range(len(path) - 1):
            for k in range(nz):
                f = bm.faces.new((g[i][k], g[i + 1][k], g[i + 1][k + 1], g[i][k + 1]))
                for l, (q, z) in zip(f.loops, ((i, k), (i + 1, k), (i + 1, k + 1), (i, k + 1))):
                    l[layer].uv = (run[q] * 2.2, z / nz * zz * 2.2)
        o = finish(bm, "bumper" if mat == "cloth" else "inner_wall", mat, w, smooth=60)
        mod = o.modifiers.new("t", "SOLIDIFY")
        mod.thickness, mod.offset = 0.004, 0
    front = BX / 2 + 0.075
    spots = [(front + 0.0025, y, z) for y in (-0.42, -0.14, 0.14, 0.42) for z in (-0.41, -0.137, 0.137, 0.41)]
    bolts("shield_bolt", spots, w, "x", 0.0075, 0.005)
    for x, y, z in spots:
        cyl("standoff", 0.006, 0.05, "alu", w, (front - 0.027, y, z), "x", 12)
    for z in (-0.137, 0.137):
        box("seam", (0.002, 0.96, 0.006), "white", w, (front + 0.0022, 0, z), bevel=0)
    label("VYOMA", 0.17, w, (front + 0.0032, 0, 0.0), (R(90), 0, R(90)), "ink")

    # wings: nested hinges, so that the viewer can unfold them
    W = sc.WING
    for side, name in ((1, "L"), (-1, "R")):
        drive = P["array_drives"]
        cyl("drive_housing", 0.062, 0.075, "alu_dark", drive, (0, side * (BY / 2 + 0.03), 0), "y", 48, 0.004)
        cyl("drive_flange", 0.045, 0.03, "steel", drive, (0, side * (BY / 2 + 0.08), 0), "y", 48, 0.003)
        bolts("drive_bolt", [(0.053 * math.cos(R(a)), side * (BY / 2 + 0.0685), 0.053 * math.sin(R(a))) for a in range(0, 360, 45)], drive, "y", 0.004, 0.005)
        wing = empty(f"wing_{name}", P["solar_arrays"], (0, side * (BY / 2 + 0.095), 0))  # turns about Y
        yoke = empty(f"yoke_{name}", wing, (0, 0, 0))  # folds about X
        yl = W["yoke"] - 0.095
        for x in (-1, 1):
            tube("yoke_arm", [(x * 0.02, 0, 0), (x * 0.08, side * 0.06, 0), (x * 0.33, side * (yl - 0.03), 0), (x * 0.36, side * yl, 0)], 0.0105, "carbon", yoke)
        tube("yoke_bar", [(-0.38, side * yl, 0), (0, side * yl, 0), (0.38, side * yl, 0)], 0.0105, "carbon", yoke)
        tube("yoke_brace", [(-0.21, side * yl * 0.55, 0), (0.21, side * yl * 0.55, 0)], 0.007, "carbon", yoke)
        tube("wing_harness", [(0.01, 0, 0.012), (0.05, side * 0.08, 0.014), (0.2, side * yl * 0.6, 0.014), (0.24, side * yl, 0.016)], 0.004, "cable", yoke)
        parent, at = yoke, (0, side * yl, 0)
        for k in range(W["panels"]):
            up = 1 if k % 2 == 0 else -1  # hinge line on alternating faces: the panels stack when folded
            t = W["thick"]
            hinge = empty(f"hinge_{name}{k + 1}", parent, (at[0], at[1], at[2] + up * (t / 2 + 0.003)), fold=float(up * side * 180 * (1 if k else 1)))
            mid = side * (W["gap"] / 2 + W["length"] / 2)
            z = -up * (t / 2 + 0.003)
            box("panel_core", (W["chord"], W["length"], t * 0.8), "carbon", hinge, (0, mid, z), bevel=0.003, uv=5)
            bm = bmesh.new()
            layer = bm.loops.layers.uv.new("UVMap")
            hx, hy = W["chord"] / 2 - 0.008, W["length"] / 2 - 0.008
            f = bm.faces.new([bm.verts.new((x, y, 0)) for x, y in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))])
            for l, uv in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
                l[layer].uv = uv
            finish(bm, "panel_cells", "cells", hinge, (0, mid, z + t * 0.4 + 0.0012), smooth=0)
            for x in (-0.3, 0.3):
                cyl("hinge_barrel", 0.009, 0.07, "steel", hinge, (x, 0, 0), "x", 20, 0.001)
                box("hinge_leaf", (0.055, 0.05, 0.004), "alu", hinge, (x, side * 0.034, z - t * 0.42), bevel=0.001)
            for x in (-0.22, 0.22):
                box("back_harness", (0.018, W["length"] - 0.1, 0.004), "cable", hinge, (x, mid, z - t * 0.42), bevel=0.001)
            box("back_stiffener", (0.03, W["length"] - 0.06, 0.012), "carbon", hinge, (0, mid, z - t * 0.55), bevel=0.003, uv=5)
            parent, at = hinge, (0, side * (W["gap"] + W["length"]), z)

    # propulsion
    h = empty("hall_mount", P["hall_thruster"], (-BX / 2 - 0.028, 0, 0.02))
    h.rotation_euler = (0, R(-90), 0)
    hall_engine(h)
    lathe("gimbal_ring", [(0.082, -0.03), (0.092, -0.03), (0.092, -0.006), (0.082, -0.006)], "alu", h, seg=64, closed=True)
    for a in (0, 120, 240):
        tube("gimbal_strut", [(0.087 * math.cos(R(a)), 0.087 * math.sin(R(a)), -0.012), (0.094 * math.cos(R(a + 8)), 0.094 * math.sin(R(a + 8)), 0.01), (0.077 * math.cos(R(a + 16)), 0.077 * math.sin(R(a + 16)), 0.02)], 0.0035, "titanium", h)
    for y in (-1, 1):
        hollow_cathode(P["cathode"], (-BX / 2 - 0.045, y * 0.062, 0.128), (0, R(-90 - 24), y * R(18)))
        tube("cathode_line", [(-BX / 2 - 0.02, y * 0.062, 0.125), (-BX / 2 - 0.012, y * 0.075, 0.15), (-BX / 2 + 0.01, y * 0.085, 0.16)], 0.003, "steel", P["cathode"])
    c = empty("chemical_mount", P["chemical_thruster"], (-BX / 2 - 0.005, 0, -0.30))
    c.rotation_euler = (0, R(-90), 0)
    bell = [(0.006 + 0.034 * math.sqrt(t), 0.055 + 0.085 * t) for t in np.linspace(0, 1, 16)]
    lathe("nozzle", [(0.017, 0.0), (0.018, 0.03), (0.0145, 0.043)] + [(r + 0.0014, z) for r, z in bell] + [(r, z) for r, z in reversed(bell)], "niobium", c, seg=64, smooth=60)
    cyl("catalyst_bed", 0.021, 0.036, "titanium", c, (0, 0, 0.0), seg=40, bevel=0.003)
    cyl("chem_flange", 0.034, 0.006, "alu", c, (0, 0, -0.012), seg=40, bevel=0.001)
    box("chem_valve", (0.022, 0.03, 0.03), "steel", c, (0.031, 0, 0.004), bevel=0.003)
    for y in (-1, 1):
        for z in (-1, 1):
            r = empty("rcs_cluster", P["rcs"], (-0.462, y * 0.478, z * 0.445))
            box("rcs_block", (0.06, 0.06, 0.05), "alu_dark", r, bevel=0.006)
            for d, ax in (((-1, 0, 0), "-x"), ((0, y, 0), "y" if y > 0 else "-y"), ((0, 0, z), "z" if z > 0 else "-z")):
                lathe("rcs_nozzle", [(0.004, 0), (0.0035, 0.006), (0.009, 0.026), (0.0082, 0.026), (0.003, 0.006)], "niobium", r, tuple(0.028 * q for q in d), ax, 24, smooth=60)

    # inside
    def tank(part, d, at, liner):
        cyl("tank", 0, 0.0001, liner, P[part], at) if False else None
        o = lathe("tank_shell", [(d / 2 * math.sin(t), -d / 2 * math.cos(t)) for t in np.linspace(0, math.pi, 25)], liner, P[part], at, seg=48, smooth=80)
        lathe("tank_band", [(d / 2 + 0.001, -0.006), (d / 2 + 0.004, -0.006), (d / 2 + 0.004, 0.006), (d / 2 + 0.001, 0.006)], "steel", P[part], at, seg=48, closed=True)
        for a in (45, 135, 225, 315):
            tube("tank_strut", [(at[0] + d / 2 * math.cos(R(a)), at[1] + d / 2 * math.sin(R(a)), at[2]), (at[0] + (d / 2 + 0.03) * math.cos(R(a)), at[1] + (d / 2 + 0.03) * math.sin(R(a)), at[2] + 0.06), (at[0] + (d / 2 + 0.035) * math.cos(R(a)), at[1] + (d / 2 + 0.035) * math.sin(R(a)), 0.118)], 0.0045, "titanium", P[part], 3)
        cyl("tank_port", 0.009, 0.03, "steel", P[part], (at[0], at[1], at[2] - d / 2 - 0.01), seg=16)
        return o
    z = sc.sizing()
    tank("xenon_tank", z["xenon_tank_m"], (-0.31, 0.24, -0.02), "carbon")
    tank("hydrazine_tank", z["hydrazine_tank_m"], (-0.31, -0.24, 0.0), "titanium")
    tube("xenon_line", [(-0.31, 0.24, -0.135), (-0.33, 0.17, -0.18), (-0.42, 0.06, -0.08), (-0.485, 0.0, 0.0)], 0.003, "steel", P["xenon_tank"])
    tube("fuel_line", [(-0.31, -0.24, -0.09), (-0.34, -0.17, -0.2), (-0.43, -0.05, -0.28), (-0.485, 0.0, -0.3)], 0.003, "steel", P["hydrazine_tank"])

    def unit(part, size, at, fins="y", mat="board", ports=4):
        o = box("unit", size, mat, P[part], at, bevel=0.006)
        L, N = (size[0], size[1]) if fins == "y" else (size[1], size[0])
        for k in range(int(N / 0.022)):
            q = (k + 0.5) * 0.022 - int(N / 0.022) * 0.011
            box("fin", (L * 0.92, 0.004, 0.012) if fins == "y" else (0.004, L * 0.92, 0.012), mat, o, (0, q, size[2] / 2 + 0.005) if fins == "y" else (q, 0, size[2] / 2 + 0.005), bevel=0)
        for k in range(ports):
            cyl("connector", 0.011, 0.02, "steel", o, (-size[0] / 2 - 0.008, (k - (ports - 1) / 2) * 0.045, 0), "x", 20, 0.002)
            cyl("connector_core", 0.008, 0.022, "green", o, (-size[0] / 2 - 0.009, (k - (ports - 1) / 2) * 0.045, 0), "x", 16)
        for a in (-1, 1):
            for b in (-1, 1):
                box("foot", (0.022, 0.022, 0.006), mat, o, (a * (size[0] / 2 + 0.006), b * (size[1] / 2 - 0.02), -size[2] / 2 + 0.003), bevel=0.001)
        return o
    unit("ppu", (0.26, 0.34, 0.13), (-0.31, 0, 0.20), "y", "alu_dark", 6)
    bat = unit("battery", (0.24, 0.26, 0.15), (0.31, 0.30, 0.21), "x", "alu_dark", 3)
    box("battery_label", (0.10, 0.002, 0.05), "orange", bat, (0, -0.131, 0.02), bevel=0)
    unit("computer", (0.24, 0.26, 0.13), (0.31, -0.30, 0.20), "y", "board", 4)
    for k in range(4):
        a = R(45 + 90 * k)
        g = empty("wheel", P["reaction_wheels"], (0.0 + 0.105 * math.cos(a), 0.15 * math.sin(a) * 1.0, 0.36))
        g.rotation_euler = (R(35) * -math.sin(a), R(35) * math.cos(a), 0)
        lathe("wheel_case", [(0, -0.03), (0.076, -0.03), (0.084, -0.022), (0.084, 0.012), (0.07, 0.026), (0.03, 0.034), (0, 0.034)], "alu", g, seg=56)
        cyl("wheel_hub", 0.02, 0.012, "alu_dark", g, (0, 0, 0.038), seg=32, bevel=0.002)
        bolts("wheel_bolt", [(0.077 * math.cos(R(q)), 0.077 * math.sin(R(q)), 0.0135) for q in range(0, 360, 60)], g, "z", 0.004, 0.005)
    for pts in ([(-0.18, 0.1, 0.17), (-0.02, 0.24, 0.16), (0.19, 0.3, 0.18)], [(-0.18, -0.1, 0.17), (-0.02, -0.24, 0.16), (0.19, -0.3, 0.18)], [(0.18, -0.24, 0.16), (0.12, -0.02, 0.15), (0.18, 0.24, 0.16)], [(-0.44, 0.02, 0.2), (-0.47, 0.02, 0.14), (-0.485, 0.02, 0.06)]):
        tube("harness", pts, 0.0065, "cable", P["structure"])

    # telescope, looking down
    t = empty("telescope_mount", P["telescope"], (0.12, 0, 0))
    lathe("telescope_barrel", [(0.0, 0.10), (0.13, 0.10), (0.195, 0.07), (0.205, 0.05), (0.205, -0.60), (0.196, -0.60), (0.196, -0.05), (0.0, -0.05)], "black_foil", t, seg=72)
    lathe("telescope_lip", [(0.196, -0.605), (0.212, -0.605), (0.212, -0.585), (0.196, -0.585)], "alu", t, seg=72, closed=True)
    lathe("primary_mirror", [(0.045, -0.085), (0.12, -0.092), (0.193, -0.105), (0.193, -0.12), (0.045, -0.10)], "steel", t, seg=72, closed=True, smooth=80)
    lathe("inner_baffle", [(0.040, -0.09), (0.045, -0.09), (0.036, -0.30), (0.033, -0.30)], "black", t, seg=40, closed=True)
    cyl("secondary_mirror", 0.045, 0.03, "black", t, (0, 0, -0.50), seg=40, bevel=0.003)
    for a in (0, 90, 180, 270):
        o = box("spider", (0.155, 0.003, 0.02), "black", t, (0.12 * math.cos(R(a)), 0.12 * math.sin(R(a)), -0.50), (0, 0, R(a)), bevel=0)
    for q in range(5):
        lathe("baffle_vane", [(0.183, -0.2 - 0.08 * q), (0.196, -0.2 - 0.08 * q), (0.196, -0.203 - 0.08 * q), (0.183, -0.203 - 0.08 * q)], "black", t, seg=60, closed=True)
    door = cyl("aperture_door", 0.215, 0.012, "alu", t, (0.36, 0, -0.71), seg=64, bevel=0.003, rot=(0, R(-118), 0))
    cyl("door_inside", 0.2, 0.004, "black", door, (0, 0, 0.008), seg=64)
    box("door_hinge", (0.05, 0.08, 0.025), "alu_dark", t, (0.225, 0, -0.605), bevel=0.003)

    # top deck
    top = BZ / 2 + 0.012
    for y in (-1, 1):
        g = empty("tracker", P["star_trackers"], (0.31, y * 0.17, top + 0.045))
        g.rotation_euler = (R(-28) * y, R(22), 0)
        lathe("tracker_baffle", [(0.026, 0.0), (0.03, 0.02), (0.058, 0.135), (0.055, 0.135), (0.027, 0.022)], "black", g, seg=40)
        lathe("tracker_rim", [(0.055, 0.133), (0.061, 0.133), (0.061, 0.139), (0.055, 0.139)], "alu", g, seg=40, closed=True)
        cyl("tracker_lens", 0.024, 0.004, "glass", g, (0, 0, 0.018), seg=32)
        box("tracker_body", (0.085, 0.085, 0.07), "alu_dark", g, (0, 0, -0.03), bevel=0.006)
        box("tracker_foot", (0.11, 0.11, 0.012), "alu", P["star_trackers"], (0.31, y * 0.17, top + 0.002), bevel=0.002)
        cyl("gnss_base", 0.062, 0.012, "alu", P["gnss"], (-0.02, y * 0.33, top + 0.004), seg=48, bevel=0.002)
        lathe("gnss_dome", [(0.05 * math.cos(q), 0.01 + 0.024 * math.sin(q)) for q in np.linspace(0, math.pi / 2, 10)], "white", P["gnss"], (-0.02, y * 0.33, top), seg=48, smooth=80)
    g = empty("sail_box", P["drag_sail"], (-0.33, 0, top + 0.055))
    box("sail_case", (0.20, 0.30, 0.11), "alu_dark", g, bevel=0.008)
    box("sail_foil", (0.17, 0.27, 0.008), "gold", g, (0, 0, 0.056), bevel=0.002, uv=3)
    for a in (45, 135, 225, 315):
        cyl("boom_spool", 0.018, 0.10, "steel", g, (0.082 * math.copysign(1, math.cos(R(a))), 0.132 * math.copysign(1, math.sin(R(a))), 0), seg=24, bevel=0.002)
    box("sail_stripe", (0.202, 0.03, 0.02), "orange", g, (0, 0, 0.03), bevel=0)
    for x, y in ((0.05, 0.0),):
        g = empty("s_band", P["antennas"], (x, y, top))
        cyl("s_band_base", 0.03, 0.012, "alu", g, (0, 0, 0.004), seg=32, bevel=0.002)
        lathe("s_band_radome", [(0.024, 0.01), (0.022, 0.07), (0.012, 0.09), (0, 0.094)], "white", g, seg=32, smooth=70)

    # front and underside
    g = empty("sentinel_mount", P["sentinel"], (BX / 2 + 0.10, 0.27, 0.30))
    box("sentinel_foot", (0.05, 0.05, 0.04), "alu", g, (-0.02, 0, 0), bevel=0.004)
    cyl("sentinel_ring", 0.055, 0.03, "alu_dark", g, (0.015, 0, 0), "x", 48, 0.004)
    box("sentinel_head", (0.10, 0.17, 0.11), "white", g, (0.075, 0, 0), bevel=0.014, seg=4)
    for y, r in ((-0.036, 0.034), (0.046, 0.024)):
        lathe("sentinel_lens_ring", [(r, 0), (r + 0.006, 0), (r + 0.006, 0.02), (r, 0.024)], "alu_dark", g, (0.122, y, 0), "x", 40, closed=True)
        cyl("sentinel_lens", r, 0.004, "glass", g, (0.128, y, 0), "x", 40)
    low = -BZ / 2 - 0.012
    for x, y in ((0.40, -0.40), (-0.42, 0.40)):
        g = empty("reflector", P["retroreflector"], (x, y, low))
        lathe("reflector_dome", [(0.045, 0.0), (0.045, -0.008), (0.032, -0.03), (0.012, -0.038), (0, -0.038)], "alu_dark", g, seg=40)
        for a in range(8):
            cyl("prism", 0.0095, 0.005, "glass", g, (0.037 * math.cos(R(a * 45)), 0.037 * math.sin(R(a * 45)), -0.021), seg=20, rot=(R(52) * math.sin(R(a * 45)), -R(52) * math.cos(R(a * 45)), 0))
        cyl("prism", 0.0095, 0.004, "glass", g, (0, 0, -0.039), seg=20)
    g = empty("x_band", P["antennas"], (-0.27, -0.24, low - 0.055))
    g.rotation_euler = (R(8), R(-10), 0)
    cyl("x_band_mast", 0.016, 0.06, "alu", P["antennas"], (-0.27, -0.24, low - 0.02), seg=24)
    box("x_band_panel", (0.27, 0.27, 0.016), "white", g, (0, 0, -0.012), bevel=0.004)
    for i in range(8):
        for j in range(8):
            box("patch", (0.023, 0.023, 0.002), "iridite", g, ((i - 3.5) * 0.031, (j - 3.5) * 0.031, -0.021), bevel=0)
    g = empty("s_band", P["antennas"], (-0.42, -0.02, low))
    lathe("s_band_radome", [(0.024, 0.0), (0.022, -0.06), (0.012, -0.08), (0, -0.084)], "white", g, seg=32, smooth=70)
    g = empty("grapple_mount", P["grapple"], (-BX / 2 - 0.014, 0.30, -0.08))
    g.rotation_euler = (0, R(-90), 0)
    cyl("grapple_plate", 0.075, 0.01, "alu", g, seg=48, bevel=0.002)
    tube("grapple_bar", [(-0.045, 0, 0.0), (-0.045, 0, 0.03), (-0.03, 0, 0.045), (0.03, 0, 0.045), (0.045, 0, 0.03), (0.045, 0, 0.0)], 0.006, "steel", g)
    for a in (45, 135, 225, 315):
        cyl("grapple_marker", 0.009, 0.003, "ink", g, (0.058 * math.cos(R(a)), 0.058 * math.sin(R(a)), 0.006), seg=20)
        cyl("grapple_marker_dot", 0.004, 0.004, "ink_white", g, (0.058 * math.cos(R(a)), 0.058 * math.sin(R(a)), 0.0065), seg=16)
    return root


def merge(root):
    """Join meshes that share a parent and a material: far fewer draw calls, same picture."""
    bpy.context.view_layer.update()
    dep = bpy.context.evaluated_depsgraph_get()
    keep = [o for o in root.children_recursive if o.type == "EMPTY" and (o.name.startswith(("part_", "wing_", "yoke_", "hinge_", "engine_", "stage_", "fairing_", "pad", "sling_")))]
    groups = {}
    for o in [o for o in root.children_recursive if o.type == "MESH"]:
        p = o.parent
        while p not in keep and p is not root:
            p = p.parent
        me = bpy.data.meshes.new_from_object(o.evaluated_get(dep))
        me.transform(p.matrix_world.inverted() @ o.matrix_world)
        if (p.matrix_world.inverted() @ o.matrix_world).determinant() < 0:
            me.flip_normals()
        groups.setdefault((p, me.materials[0]), []).append(me)
    old = [o for o in root.children_recursive if o not in keep]
    for (p, mat), meshes in groups.items():
        bm = bmesh.new()
        for me in meshes:
            bm.from_mesh(me)
        me = bpy.data.meshes.new(f"{p.name}_{mat.name}")
        sharp = [e.index for e in bm.edges if not e.smooth]
        bm.to_mesh(me)
        bm.free()
        me.materials.append(mat)
        o = bpy.data.objects.new(me.name, me)
        bpy.context.collection.objects.link(o)
        o.parent = p
    for o in old:
        bpy.data.objects.remove(o)


def export(root, path):
    bpy.ops.object.select_all(action="DESELECT")
    for o in (root, *root.children_recursive):
        o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_apply=True, export_extras=True, export_yup=True, export_image_format="WEBP", export_image_quality=88, export_animations=False,
                              export_draco_mesh_compression_enable=False)
    tris = sum(len(p.vertices) - 2 for o in root.children_recursive if o.type == "MESH" for p in o.data.polygons)
    print(f"EXPORTED {path.name}: {path.stat().st_size / 1e6:.2f} MB, {tris} triangles, {sum(o.type == 'MESH' for o in root.children_recursive)} meshes")


ONLY = arg("--only")
if not ONLY:
    craft = spacecraft_model()
    merge(craft)
    export(craft, OUT / "aegis-01.glb")

    engine = empty("HALL_ENGINE", at=(30, 0, 0))
    comps = {k: empty(f"engine_{k}", engine) for k in ("channel", "anode", "magnet", "coil", "cathode")}
    hall_engine(None, 270.0, lambda k: comps[k])
    hollow_cathode(comps["cathode"], (0.0, 0.097, 0.018), (R(24), 0, 0))
    merge(engine)
    export(engine, OUT / "hall-cutaway.glb")


# ------------------------------------------------------------------ AEGIS-02 "Manta"
def manta_model():
    root = empty("AEGIS_02", at=(100, 0, 0))
    P = {p["id"]: empty(f"part_{p['id']}", root, explode=[p["explode"][0], p["explode"][2], -p["explode"][1]]) for p in mt.parts()}
    Lx, H = mt.BODY["length"] / 2, mt.BODY["thick"] / 2
    w = mt.half_width

    def high(x):  # half thickness: slimmer towards nose and tail
        u = (x + Lx) / (2 * Lx)
        return H * (0.50 + 0.50 * math.sin(math.pi * min(1, max(0, u * 0.94 + 0.06))) ** 0.55)
    band = 0.60  # share of the height that is rim
    xs = [-Lx + 2 * Lx * (1 - math.cos(math.pi * q / 56)) / 2 for q in range(57)]

    # shells: rounded from the rim towards the flat back and belly
    def shell(part, sgn, mats, cell):
        bm = bmesh.new()
        layer = bm.loops.layers.uv.new("UVMap")
        rs = [-1, -0.985, -0.95, -0.9, -0.82, -0.7, -0.55, -0.4, -0.2, 0, 0.2, 0.4, 0.55, 0.7, 0.82, 0.9, 0.95, 0.985, 1]
        g = [[bm.verts.new((x, r * w(x) * 0.992, sgn * high(x) * (band + (1 - band) * (1 - abs(r) ** 5) ** 0.7))) for r in rs] for x in xs]
        for i in range(len(xs) - 1):
            for k in range(len(rs) - 1):
                f = bm.faces.new((g[i][k], g[i + 1][k], g[i + 1][k + 1], g[i][k + 1]))
                f.material_index = 1 if cell(sum(v.co.x for v in f.verts) / 4, (rs[k] + rs[k + 1]) / 2) else 0
                for l in f.loops:
                    l[layer].uv = (l.vert.co.x / 0.95 + 0.5, l.vert.co.y / 1.1 + 0.5)
        o = finish(bm, "shell", mats, P[part], smooth=50)
        for i, m in enumerate(mats):  # merge() keeps one material per mesh
            q = o.copy()
            q.data = o.data.copy()
            bpy.context.collection.objects.link(q)
            b = bmesh.new()
            b.from_mesh(q.data)
            bmesh.ops.delete(b, geom=[f for f in b.faces if f.material_index != i], context="FACES")
            for f in b.faces:
                f.material_index = 0
            b.to_mesh(q.data)
            b.free()
            q.data.materials.clear()
            q.data.materials.append(MAT[m])
        bpy.data.objects.remove(o)
    shell("upper_shell", 1, ("carbon", "cells"), lambda x, r: abs(r) < 0.82 and -0.92 < x < 0.80)
    shell("lower_shell", -1, ("white", "osr"), lambda x, r: abs(r) < 0.82 and -0.95 < x < 0.10)
    top, low = lambda x: high(x) + 0.001, lambda x: -high(x) - 0.001  # noqa: E731
    for y in (-0.41, 0, 0.41):  # joints between the cell fields
        tube("seam", [(x, y, top(x) + 0.001) for x in np.linspace(-0.92, 0.78, 14)], 0.004, "iridite", P["upper_shell"], 2)
    for x in (-0.55, 0.0, 0.5):
        tube("seam", [(x, y, top(x) + 0.001) for y in (-0.80 * w(x), 0, 0.80 * w(x))], 0.004, "iridite", P["upper_shell"], 2)
    label("VYOMA", 0.17, P["lower_shell"], (0.02, -0.52, low(0.2) - 0.002), (math.pi, 0, 0), "ink")
    label("AEGIS-02", 0.085, P["upper_shell"], (0.66, 0, top(0.66) + 0.009), (0, R(6), R(90)), "ink_white")

    # armoured rim: bumper outside, wall inside, with the seams of its segments
    def outline(inset):
        side = [(x, w(x) - inset) for x in xs]
        return [(x + (inset if q == 0 else 0) - (inset if q == len(xs) - 1 else 0), y) for q, (x, y) in enumerate(side)]
    for inset, mat, sh in ((0.0, "graphite", 1.0), (mt.RIM["gap_mm"] / 1000, "alu", 0.92)):
        bm = bmesh.new()
        layer = bm.loops.layers.uv.new("UVMap")
        path = outline(inset)
        path = path + [(x, -y) for x, y in reversed(path)]
        prof = [(-1, 0.0), (-0.8, 0.012), (0, 0.018), (0.8, 0.012), (1, 0.0)]
        run = np.concatenate(([0], np.cumsum([math.dist(a, b) for a, b in zip(path, path[1:] + path[:1])])))
        g = []
        for x, y in path:
            n = Vector((x / Lx * 0.5, y / (mt.BODY["width"] / 2), 0)).normalized()
            g.append([bm.verts.new((x + n.x * o, y + n.y * o, q * band * high(x) * sh)) for q, o in prof])
        for i in range(len(path)):
            j = (i + 1) % len(path)
            for k in range(len(prof) - 1):
                f = bm.faces.new((g[i][k], g[j][k], g[j][k + 1], g[i][k + 1]))
                for l, (q, e) in zip(f.loops, ((i, k), (i + 1, k), (i + 1, k + 1), (i, k + 1))):
                    l[layer].uv = (run[q] * 4, e)
        finish(bm, "bumper" if inset == 0 else "inner_wall", mat, P["rim_shield"], smooth=60)
    for q in (-1, 1):
        for s in (-1, 1):
            tube("rim_line", [(x, q * (w(x) + 0.004), s * band * high(x)) for x in xs[1:-1:2]], 0.0045, "gold", P["rim_shield"], 2)
    for x in np.linspace(-0.95, 0.98, 12):
        for q in (-1, 1):
            tube("rim_joint", [(x, q * (w(x) + 0.006), -band * high(x)), (x, q * (w(x) + 0.0235), 0), (x, q * (w(x) + 0.006), band * high(x))], 0.0035, "alu", P["rim_shield"], 2)

    # core deck
    bm = bmesh.new()
    zd = -0.085
    ring = [(x * 0.955, y * 0.90) for x, y in outline(0.0)[1:-1]]
    ring = ring + [(x, -y) for x, y in reversed(ring)]
    f = bm.faces.new([bm.verts.new((x, y, zd)) for x, y in ring])
    e = bmesh.ops.extrude_face_region(bm, geom=[f])
    bmesh.ops.translate(bm, vec=(0, 0, 0.018), verts=[v for v in e["geom"] if isinstance(v, bmesh.types.BMVert)])
    finish(bm, "deck", "iridite", P["core_deck"], smooth=0)
    zt = zd + 0.018
    for x, y in ((-0.72, 0.45), (-0.72, -0.45), (0.1, 0.74), (0.1, -0.74), (0.72, 0.42), (0.72, -0.42)):
        cyl("post", 0.012, 0.19, "titanium", P["core_deck"], (x, y, 0.02), seg=20)
    for pts in ([(-0.55, 0.12, zt + 0.015), (-0.1, 0.2, zt + 0.012), (0.3, 0.55, zt + 0.015)], [(-0.55, -0.12, zt + 0.015), (-0.1, -0.2, zt + 0.012), (0.3, -0.55, zt + 0.015)], [(-0.62, 0.1, zt + 0.05), (-0.85, 0.04, 0.0), (-1.02, 0.0, 0.0)], [(0.27, 0.62, zt + 0.02), (0.5, 0.6, zt + 0.015), (0.7, 0.36, zt + 0.02)]):
        tube("harness", pts, 0.007, "cable", P["core_deck"])

    def unit(part, size, at, mat="board", ports=4, turn=0.0):
        o = box("unit", size, mat, P[part], at, (0, 0, turn), bevel=0.006)
        n = int(size[1] / 0.022)
        for k in range(n):
            box("fin", (size[0] * 0.92, 0.004, 0.009), mat, o, (0, (k + 0.5) * 0.022 - n * 0.011, size[2] / 2 + 0.004), bevel=0)
        for k in range(ports):
            cyl("connector", 0.010, 0.018, "steel", o, (-size[0] / 2 - 0.007, (k - (ports - 1) / 2) * 0.04, 0), "x", 18, 0.002)
            cyl("connector_core", 0.007, 0.020, "green", o, (-size[0] / 2 - 0.008, (k - (ports - 1) / 2) * 0.04, 0), "x", 14)
        return o
    unit("ppu", (0.24, 0.30, 0.10), (-0.66, 0, zt + 0.05), "alu_dark", 6)
    for x, y in ((0.30, 0.43), (0.30, -0.43), (0.56, 0.36), (0.56, -0.36)):
        b = unit("batteries", (0.20, 0.17, 0.09), (x, y, zt + 0.045), "alu_dark", 2)
        box("battery_label", (0.09, 0.05, 0.002), "orange", b, (0, 0, 0.0545), bevel=0)
    for y in (-1, 1):
        b = unit("dodge_brain", (0.24, 0.17, 0.085), (0.24, y * 0.655, zt + 0.0425), "board", 4)
        box("brain_stripe", (0.18, 0.012, 0.002), "violet", b, (0, 0, 0.053), bevel=0)

    def tank(part, d, at, mat):
        lathe("tank_shell", [(d / 2 * math.sin(t), -d / 2 * math.cos(t)) for t in np.linspace(0, math.pi, 25)], mat, P[part], at, seg=48, smooth=80)
        lathe("tank_band", [(d / 2 + 0.001, -0.006), (d / 2 + 0.004, -0.006), (d / 2 + 0.004, 0.006), (d / 2 + 0.001, 0.006)], "steel", P[part], at, seg=48, closed=True)
        for a in (45, 135, 225, 315):
            tube("tank_strut", [(at[0] + d / 2 * math.cos(R(a)), at[1] + d / 2 * math.sin(R(a)), at[2]), (at[0] + (d / 2 + 0.03) * math.cos(R(a)), at[1] + (d / 2 + 0.03) * math.sin(R(a)), zt)], 0.0045, "titanium", P[part], 3)
        cyl("tank_port", 0.008, 0.024, "steel", P[part], (at[0], at[1], at[2] + d / 2 + 0.006), seg=16)
    z = mt.sizing()
    for y in (-1, 1):
        tank("xenon_tanks", z["xenon_tank_m"], (-0.50, y * 0.33, zt + 0.078), "carbon")
        tube("xenon_line", [(-0.50, y * 0.33, zt + 0.155), (-0.62, y * 0.25, 0.09), (-0.84, y * 0.08, 0.05), (-1.0, y * 0.03, 0.02)], 0.003, "steel", P["xenon_tanks"])
    tank("fuel_tank", z["fuel_tank_m"], (-0.30, 0, zt + 0.108), "titanium")
    for y in (-1, 1):
        tube("fuel_line", [(-0.30, 0, 0.05), (-0.2, y * 0.12, 0.04), (0.0, y * 0.30, 0.0)], 0.0032, "steel", P["fuel_tank"])

    # jump engines: one pair up, one pair down, left and right of the centre of mass
    bell = [(0.0055 + 0.024 * math.sqrt(t), 0.030 + 0.062 * t) for t in np.linspace(0, 1, 16)]
    for y in (-1, 1):
        for s in (-1, 1):
            m = empty("jump_mount", P["jump_engines"], (0.0, y * 0.31, s * 0.055))
            m.rotation_euler = (0 if s > 0 else math.pi, 0, 0)
            lathe("jump_nozzle", [(0.013, -0.03), (0.014, 0.015), (0.0115, 0.024)] + [(r + 0.0013, q) for r, q in bell] + [(r, q) for r, q in reversed(bell)], "niobium", m, seg=56, smooth=60)
            cyl("jump_bed", 0.018, 0.03, "titanium", m, (0, 0, -0.02), seg=36, bevel=0.003)
            box("jump_valve", (0.02, 0.028, 0.026), "steel", m, (0.03, 0, -0.022), bevel=0.003)
            lathe("jump_port", [(0.040, 0.0), (0.052, 0.0), (0.052, 0.006), (0.040, 0.006)], "alu", P["jump_engines"], (0.0, y * 0.31, s * high(0) - (0.0 if s > 0 else 0.006)), seg=48, closed=True)
            lathe("jump_ring", [(0.053, 0.0), (0.062, 0.0), (0.062, 0.003), (0.053, 0.003)], "orange", P["jump_engines"], (0.0, y * 0.31, s * high(0) - (0.0 if s > 0 else 0.003)), seg=48, closed=True)
            cyl("jump_dark", 0.041, 0.002, "black", P["jump_engines"], (0.0, y * 0.31, s * (high(0) - 0.012)), seg=40) if False else None

    # plasma engine, sail and docking fixture in the tail
    h = empty("hall_mount", P["hall_thruster"], (-Lx - 0.004, 0, 0.0))
    h.rotation_euler = (0, R(-90), 0)
    hall_engine(h)
    lathe("gimbal_ring", [(0.082, -0.03), (0.092, -0.03), (0.092, -0.006), (0.082, -0.006)], "alu", h, seg=64, closed=True)
    hollow_cathode(P["hall_thruster"], (-Lx - 0.02, 0.112, 0.0), (0, R(-90), R(20)))
    box("sail_case", (0.13, 0.22, 0.10), "alu_dark", P["drag_sail"], (-Lx + 0.02, -0.27, 0), bevel=0.008)
    box("sail_foil", (0.008, 0.19, 0.075), "gold", P["drag_sail"], (-Lx - 0.046, -0.27, 0), bevel=0.002, uv=3)
    g = empty("dock", P["docking"], (-Lx - 0.012, 0.28, 0))
    g.rotation_euler = (0, R(-90), 0)
    cyl("dock_plate", 0.062, 0.01, "alu", g, seg=48, bevel=0.002)
    tube("dock_bar", [(-0.038, 0, 0.0), (-0.038, 0, 0.026), (-0.026, 0, 0.038), (0.026, 0, 0.038), (0.038, 0, 0.026), (0.038, 0, 0.0)], 0.005, "steel", g)
    for a in (45, 135, 225, 315):
        cyl("dock_marker", 0.007, 0.003, "ink", g, (0.049 * math.cos(R(a)), 0.049 * math.sin(R(a)), 0.006), seg=20)

    # gyros: wheels in tilting frames
    for x, y, t in ((-0.72, 0.42, 40), (-0.72, -0.42, -40), (-0.22, 0.58, -40), (-0.22, -0.58, 40)):
        g = empty("gyro", P["gyros"], (x, y, zt + 0.095))
        box("gyro_base", (0.20, 0.20, 0.018), "alu", g, (0, 0, -0.085), bevel=0.003)
        for s in (-1, 1):
            box("gyro_post", (0.02, 0.05, 0.10), "alu_dark", g, (s * 0.092, 0, -0.035), bevel=0.004)
        k = empty("gyro_frame", g)
        k.rotation_euler = (R(t), 0, 0)
        lathe("gyro_ring", [(0.072, -0.012), (0.081, -0.012), (0.081, 0.012), (0.072, 0.012)], "titanium", k, seg=56, closed=True)
        lathe("gyro_wheel", [(0.0, -0.012), (0.02, -0.014), (0.045, -0.006), (0.052, -0.024), (0.068, -0.024), (0.068, 0.024), (0.052, 0.024), (0.045, 0.006), (0.02, 0.014), (0, 0.012)], "steel", k, seg=64)
        cyl("gyro_axle", 0.007, 0.165, "steel", k, (0, 0, 0), "x", 20)

    # telescope: a barrel lying in the nose, a slanted mirror and a window in the belly
    t = empty("scope", P["telescope"], (-0.12, 0, 0.0))
    lathe("scope_barrel", [(0.0, 0.93), (0.085, 0.93), (0.112, 0.90), (0.118, 0.86), (0.118, 0.46), (0.110, 0.46), (0.110, 0.84), (0.0, 0.84)], "black_foil", t, axis="x", seg=64)
    lathe("scope_mirror", [(0.028, 0.835), (0.07, 0.828), (0.108, 0.812), (0.108, 0.80), (0.028, 0.822)], "steel", t, axis="x", seg=64, closed=True, smooth=80)
    cyl("scope_second", 0.026, 0.024, "black", t, (0.52, 0, 0), "x", 36, 0.003)
    for a in (0, 90, 180, 270):
        box("spider", (0.016, 0.088, 0.003), "black", t, (0.52, 0.066 * math.cos(R(a)), 0.066 * math.sin(R(a))), (R(a), 0, 0), bevel=0)
    box("fold_mirror", (0.006, 0.21, 0.27), "steel", t, (0.36, 0, 0.005), (0, R(45), 0), bevel=0.002)
    box("fold_frame", (0.012, 0.23, 0.29), "alu_dark", t, (0.352, 0, 0.013), (0, R(45), 0), bevel=0.003)
    lathe("window_ring", [(0.108, 0.0), (0.128, 0.0), (0.128, 0.012), (0.108, 0.012)], "alu", P["telescope"], (0.24, 0, low(0.24) - 0.006), seg=64, closed=True)
    cyl("window", 0.109, 0.004, "glass", P["telescope"], (0.24, 0, low(0.24) - 0.003), seg=64)

    # belly antennas, laser link, trackers, navigation
    for x, y, a, b in ((-0.30, 0.40, 0.40, 0.44), (0.64, 0.27, 0.26, 0.20), (0.64, -0.27, 0.26, 0.20)):
        g = box("antenna_panel", (a, b, 0.012), "white", P["antennas"], (x, y, low(x) - 0.004), bevel=0.003)
        nx, ny = int(a / 0.034), int(b / 0.034)
        for i in range(nx):
            for j in range(ny):
                box("patch", (0.023, 0.023, 0.002), "iridite", g, ((i - (nx - 1) / 2) * 0.034, (j - (ny - 1) / 2) * 0.034, -0.0068), bevel=0)
    g = empty("laser", P["laser_link"], (0.62, 0.30, top(0.62)))
    lathe("laser_well", [(0.062, -0.05), (0.062, 0.004), (0.072, 0.004), (0.072, -0.05)], "alu", g, seg=48, closed=True)
    lathe("laser_ball", [(0.05 * math.sin(q), -0.012 - 0.05 * math.cos(q)) for q in np.linspace(0, math.pi, 21)], "white", g, seg=48, smooth=80)
    cyl("laser_lens", 0.026, 0.012, "glass", g, (0.016, 0.012, 0.030), seg=36, rot=(R(-18), R(24), 0))
    for y in (-1, 1):
        g = empty("tracker", P["star_trackers"], (0.62, -0.30 if y < 0 else -0.18, top(0.62) - 0.03))
        g.rotation_euler = (R(16) * y, R(10), 0)
        lathe("tracker_cup", [(0.022, -0.05), (0.022, 0.0), (0.040, 0.036), (0.044, 0.036), (0.026, -0.05)], "black", g, seg=40, closed=True)
        cyl("tracker_lens", 0.021, 0.004, "glass", g, (0, 0, -0.012), seg=32)
        cyl("gnss_disc", 0.045, 0.012, "white", P["gnss"], (-0.98, y * 0.26, top(-0.98) + 0.004), seg=48, bevel=0.004)

    # halo: eight eyes in the rim
    def rim_at(a):
        d = (math.cos(R(a)), math.sin(R(a)))
        best = max((q for q in np.linspace(0.3, 1.2, 400) if abs(q * d[0]) < Lx and abs(q * d[1]) <= w(q * d[0])), default=0.8)
        return best * d[0], best * d[1]
    for a in (14, 60, 104, 148, 212, 256, 300, 346):
        x, y = rim_at(a)
        o = 0.018
        g = empty("eye", P["halo"], (x + o * math.cos(R(a)), y + o * math.sin(R(a)), 0))
        g.rotation_euler = (0, 0, R(a))
        box("eye_body", (0.05, 0.13, 0.066), "alu_dark", g, (-0.01, 0, 0), bevel=0.012, seg=3)
        for q, r in ((-0.03, 0.021), (0.034, 0.013)):
            lathe("eye_ring", [(r, 0.012), (r + 0.005, 0.012), (r + 0.005, 0.022), (r, 0.024)], "gold", g, (0, q, 0), "x", 36, closed=True)
            cyl("eye_lens", r, 0.004, "glass", g, (0.016, q, 0), "x", 36)
    for a in (35, 128, 232, 325):  # attitude jets
        x, y = rim_at(a)
        g = empty("jet", P["jets"], (x, y, 0))
        g.rotation_euler = (0, 0, R(a))
        for s in (-1, 1):
            lathe("jet_nozzle", [(0.004, 0.0), (0.0035, 0.006), (0.010, 0.028), (0.009, 0.028), (0.003, 0.006)], "niobium", g, (0.012, 0.0, s * 0.03), "x", 24, smooth=60)
        box("jet_block", (0.02, 0.05, 0.10), "alu", g, (0.006, 0, 0), bevel=0.006)

    # wings: they turn about their shoulder, and fold for the launch
    W = mt.WING
    x0 = -0.12
    for side, name in ((1, "L"), (-1, "R")):
        yb = w(x0) + 0.02
        drv = P["wing_drives"]
        cyl("drive_motor", 0.052, 0.11, "alu_dark", drv, (x0, side * (yb - 0.12), 0), "y", 48, 0.004)
        cyl("drive_collar", 0.046, 0.05, "steel", drv, (x0, side * (yb + 0.005), 0), "y", 48, 0.004)
        cyl("drive_band", 0.0535, 0.018, "violet", drv, (x0, side * (yb - 0.12), 0), "y", 48)
        wing = empty(f"wing_{name}", P["wings"], (x0, side * yb, 0))
        yoke = empty(f"yoke_{name}", wing, fold=180.0 * side, lift=0.20 if side > 0 else 0.31)  # for the launch the wings lie on the back, one above the other
        yl = W["yoke"] - 0.02
        for x in (-1, 1):
            tube("yoke_arm", [(x * 0.02, 0.0, 0), (x * 0.10, side * 0.045, 0), (x * 0.40, side * yl, 0)], 0.014, "carbon", yoke)
        cyl("yoke_hub", 0.03, 0.06, "titanium", yoke, (0, side * 0.03, 0), "y", 36, 0.003)
        parent, at, back = yoke, (0, side * yl, 0), 0.0
        th = W["thick"]
        for k in range(3):
            up = 1 if k % 2 == 0 else -1
            hinge = empty(f"hinge_{name}{k + 1}", parent, (at[0], at[1], at[2] + up * (th / 2 + 0.003)), fold=float(up * side * 180))
            zc, y0, y1 = -up * (th / 2 + 0.003), side * W["gap"] / 2, side * (W["gap"] / 2 + W["lengths"][k])
            c0, c1 = W["chords"][k], W["chords"][k + 1]
            b1 = back - W["sweep"] * W["lengths"][k] * (0.6 + 0.7 * k)
            quad = [(back - c0 / 2, y0), (back + c0 / 2, y0), (b1 + c1 / 2, y1), (b1 - c1 / 2, y1)]
            loft("panel_core", [[(x, y, zc + s * th * 0.4) for x, y in quad] for s in (-1, 1)], "carbon", hinge, uv=5)
            bm = bmesh.new()
            layer = bm.loops.layers.uv.new("UVMap")
            m = 0.012
            inner = [(quad[0][0] + m, y0 + side * m), (quad[1][0] - m, y0 + side * m), (quad[2][0] - m, y1 - side * m), (quad[3][0] + m, y1 - side * m)]
            grid = [[bm.verts.new((*(np.array(inner[0]) * (1 - u) * (1 - v) + np.array(inner[1]) * u * (1 - v) + np.array(inner[2]) * u * v + np.array(inner[3]) * (1 - u) * v), 0)) for v in np.linspace(0, 1, 7)] for u in np.linspace(0, 1, 7)]
            for i in range(6):
                for j in range(6):
                    f = bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]))
                    for l in f.loops:
                        l[layer].uv = ((l.vert.co.x - quad[0][0]) / 0.95, abs(l.vert.co.y - y0) / 1.1)
            finish(bm, "panel_cells", "cells", hinge, (0, 0, zc + th * 0.4 + 0.0012), smooth=0)
            for a, b in ((0, 3), (1, 2)):
                tube("wing_edge", [(*quad[a], zc), (*quad[b], zc)], 0.0095, "graphite", hinge, 1)
            if k == 2:
                tube("wing_tip", [(*quad[3], zc), (*quad[2], zc)], 0.0095, "gold", hinge, 1)
                box("tip_light", (0.05, 0.02, 0.018), "violet", hinge, (b1, y1, zc), bevel=0.004)
            for x in (-0.3, 0.3):
                cyl("hinge_barrel", 0.009, 0.07, "steel", hinge, (back + x * c0, 0, 0), "x", 20, 0.001)
            tube("back_stiffener", [(back, y0, zc - th * 0.55), (b1, y1, zc - th * 0.55)], 0.008, "carbon", hinge, 1)
            parent, at, back = hinge, (0, side * (W["gap"] + W["lengths"][k]), zc), b1
    return root


MAT["graphite"] = material("graphite_ceramic", (0.045, 0.047, 0.055), 0.35, 0.42, coat=0.25)
MAT["violet"] = material("signal_violet", (0.30, 0.16, 0.85), 0.0, 0.4, emit=(0.30, 0.16, 0.85))
if ONLY in (None, "manta"):
    manta = manta_model()
    merge(manta)
    export(manta, OUT / "aegis-02.glb")
    if ONLY and RENDER is None:
        sys.exit(0)


# ------------------------------------------------------------------ the launcher and its pad
def launcher():
    """34 m tall; stage lengths and diameters as published for ISRO's SSLV. Shapes in between, markings and the pad are ours. Local +Z up."""
    root = empty("LAUNCHER", at=(60, 0, 0))
    part = {k: empty(k, root) for k in ("stage_ss1", "stage_ss2", "stage_ss3", "stage_vtm", "fairing_L", "fairing_R", "pad")}

    def nozzle(p, r0, r1, z, h, seg=64):
        wall = [(r0 + (r1 - r0) * math.sqrt(t), -h * t) for t in np.linspace(0, 1, 16)]
        lathe("nozzle", [(r0 * 1.5, 0.12 * h), (r0 * 1.25, 0.02)] + [(r + 0.02, q) for r, q in wall] + [(r, q) for r, q in reversed(wall)], "niobium", p, (0, 0, z), seg=seg, smooth=60)
    s = part["stage_ss1"]
    nozzle(s, 0.34, 0.80, 1.15, 1.15)
    lathe("skirt", [(0.92, 0.55), (1.16, 0.55), (1.16, 0.75), (1.0, 2.1)], "alu_dark", s, seg=72)
    lathe("casing", [(1.0, 2.1), (1.0, 22.9)], "white", s, seg=96)
    for z in (2.1, 7.2, 12.4, 17.6, 22.7):
        lathe("joint", [(1.0, -0.09), (1.022, -0.07), (1.022, 0.07), (1.0, 0.09)], "alu", s, (0, 0, z), seg=96)
    for z0, z1 in ((18.9, 20.2),):
        lathe("band", [(1.003, z0), (1.003, z1)], "ink", s, seg=96)
    for a in (0, 180):
        o = box("raceway", (0.11, 0.17, 19.6), "white", s, (1.04 * math.cos(R(a)), 1.04 * math.sin(R(a)), 12.4), bevel=0.03)
    for a in (45, 135, 225, 315):
        bm = bmesh.new()
        prof = [(1.0, 0.55), (1.95, 0.62), (1.95, 1.05), (1.0, 2.5)]
        v = [[bm.verts.new((r, t, z)) for r, z in prof] for t in (-0.03, 0.03)]
        bm.faces.new(v[0]); bm.faces.new(v[1])
        for i in range(4):
            bm.faces.new((v[0][i], v[0][(i + 1) % 4], v[1][(i + 1) % 4], v[1][i]))
        finish(bm, "fin", "alu_dark", s, rot=(0, 0, R(a)), smooth=0)
    for k, ch in enumerate("VYOMA"):
        label(ch, 1.15, s, (0.0, -1.008, 16.6 - 1.45 * k), (R(90), 0, 0), "ink", hull=1.008)
    lathe("interstage", [(1.0, 22.9), (1.0, 24.6)], "alu_dark", s, seg=96)
    for q in range(24):
        a = 2 * math.pi * q / 24
        box("stringer", (0.02, 0.035, 1.5), "alu", s, (1.008 * math.cos(a), 1.008 * math.sin(a), 23.75), (0, 0, a), bevel=0)

    s = part["stage_ss2"]
    nozzle(s, 0.16, 0.52, 24.75, 1.25)
    lathe("casing", [(0.3, 24.72), (0.75, 24.85), (0.985, 25.2), (0.985, 27.4)], "white", s, seg=96)
    lathe("ring", [(0.985, 24.62), (1.0, 24.62), (1.0, 25.0), (0.985, 25.0)], "alu", s, seg=96, closed=True)
    lathe("interstage", [(1.0, 27.4), (1.0, 29.68)], "alu_dark", s, seg=96)
    s = part["stage_ss3"]
    nozzle(s, 0.13, 0.44, 28.45, 1.0)
    lathe("casing", [(0.22, 28.4), (0.6, 28.55), (0.85, 28.9), (0.85, 30.0), (0.6, 30.3), (0.3, 30.38), (0.0, 30.4)], "carbon", s, seg=96)
    lathe("skirt", [(0.86, 29.68), (1.0, 29.70), (1.0, 30.48), (0.9, 30.5)], "alu", s, seg=96)
    s = part["stage_vtm"]
    lathe("deck", [(0.0, 30.5), (0.98, 30.5), (1.0, 30.52), (1.0, 30.80), (0.98, 30.82), (0.0, 30.82)], "alu", s, seg=96)
    lathe("blanket", [(1.004, 30.54), (1.004, 30.78)], "gold", s, seg=96)
    for q in range(8):
        a = 2 * math.pi * (q + 0.5) / 8
        lathe("vtm_nozzle", [(0.012, 0), (0.01, 0.02), (0.035, 0.09), (0.032, 0.09), (0.008, 0.02)], "niobium", s, (1.02 * math.cos(a), 1.02 * math.sin(a), 30.58), "-z", 20, smooth=60)
        cyl("vtm_tank", 0.11, 0.0001, "titanium", s, (0, 0, 30.7)) if False else None
    lathe("adapter", [(0.62, 30.82), (0.46, 31.02), (0.46, 31.06), (0.48, 31.06), (0.64, 30.82)], "carbon", s, seg=72)

    # nose cone: two halves that open along the X-Z plane
    ogive = [(1.0, 30.0), (1.2, 30.55), (1.2, 32.6)] + [(1.2 * math.cos(t) ** 0.85, 32.6 + 1.75 * math.sin(t)) for t in np.linspace(0.05, math.pi / 2 - 0.02, 22)] + [(0.0, 34.35)]
    inner = [(max(0.0, r - 0.035), z - (0.02 if r < 0.4 else 0)) for r, z in ogive]
    for nm, st in (("fairing_L", 0.0), ("fairing_R", 180.0)):
        lathe("shell", ogive, "white", part[nm], seg=96, sweep=180.0, start=st, smooth=60)
        lathe("lining", list(reversed(inner)), "cloth", part[nm], seg=96, sweep=180.0, start=st, smooth=60)
        for a in (st, st + 180.0):
            tube("split_rail", [(0.99 * r * math.cos(R(a)), 0.99 * r * math.sin(R(a)), z) for r, z in ogive[::5]], 0.016, "alu", part[nm], 2)
    label("AEGIS-01", 0.36, part["fairing_R"], (0, -1.206, 31.75), (R(90), 0, 0), "ink", hull=1.206)

    # pad
    p = part["pad"]
    cyl("apron", 60, 0.6, "white", p, (0, 0, -7.0), seg=96)
    box("pedestal", (7.5, 7.5, 6.2), "white", p, (0, 0, -3.8), bevel=0.15)
    lathe("launch_ring", [(1.0, -0.75), (1.6, -0.75), (1.6, 0.35), (1.18, 0.5), (1.0, 0.5)], "steel", p, seg=72, closed=True)
    box("trench", (3.0, 14.0, 3.2), "ink", p, (0, 9.0, -5.2), bevel=0)
    tx, w = -5.2, 1.25  # service tower beside the rocket
    for x in (-w, w):
        for y in (-w, w):
            box("tower_leg", (0.18, 0.18, 44), "orange", p, (tx + x, y, 15.2), bevel=0)
    for k in range(18):
        z = -6 + k * 2.4
        for s_, ax in ((-w, 0), (w, 0), (-w, 1), (w, 1)):
            box("tower_beam", (0.1, 2 * w, 0.12) if ax == 0 else (2 * w, 0.1, 0.12), "orange", p, (tx + (s_ if ax == 0 else 0), 0 if ax == 0 else s_, z), bevel=0)
            L_ = math.hypot(2 * w, 2.4)
            t = math.atan2(2.4, 2 * w) * (1 if k % 2 else -1)
            if k < 17:
                box("tower_brace", (0.07, L_, 0.07) if ax == 0 else (L_, 0.07, 0.07), "orange", p, (tx + (s_ if ax == 0 else 0), 0 if ax == 0 else s_, z + 1.2), (t, 0, 0) if ax == 0 else (0, -t, 0), bevel=0)
    for z in (24.0, 29.6):
        box("service_arm", (3.0, 0.5, 0.35), "alu", p, (tx + w + 1.45, 0, z), bevel=0.02)
        tube("umbilical", [(tx + w, 0.3, z + 0.1), (tx + w + 1.4, 0.35, z - 0.7), (tx + w + 2.85, 0.1, z)], 0.05, "ink", p)
    for x, y in ((-24, -24), (24, -24), (-24, 24), (24, 24)):  # lightning masts
        lathe("mast", [(0.55, -6.7), (0.12, 48), (0.0, 54)], "alu", p, (x, y, 0), seg=10)
    return root


if not ONLY:
    rocket = launcher()
    merge(rocket)
    export(rocket, OUT / "launcher.glb")


# ------------------------------------------------------------------ the sling (kinetic launcher)
def sling_model():
    """A 100 m kinetic launcher. Sizes that matter (arm, tunnel, projectile) come from backend/app/aegis/sling.py; the look is ours.
    The chamber lies flat here: +X is the throw, +Z the axis of the arm, the projectile lets go at y = -50. The page stands it
    upright, like a wheel: throw up to the right, roof towards the viewer. "legs" and "town" are modelled in place, +Z up."""
    code = "import json; from app.aegis import sling as s; print(json.dumps({**{k: getattr(s, k) for k in ('MASS', 'W', 'R', 'ANGLE', 'TUNNEL_M', 'DIAMETER', 'LENGTH', 'FIBRE', 'CENTRE_M', 'LEG_M')}, 'can': s.cargo()}))"
    python = next(p for p in (ROOT / ".venv/Scripts/python.exe", ROOT / ".venv/bin/python") if p.exists())  # Blender's own Python has no scipy
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    sl = SimpleNamespace(**json.loads(subprocess.run([str(python), "-c", code], cwd=ROOT / "backend", env=env, capture_output=True, text=True, check=True).stdout))
    root = empty("SLING", at=(200, 0, 0))
    P = {k: empty(f"sling_{k}", root) for k in ("body", "roof", "arm", "counter", "clamp_L", "clamp_R", "tunnel", "cover", "legs", "town", "shell_L", "shell_R", "one", "two", "cargo")}
    IN, H, gap0, gap1 = 53.0, 4.6, -80.0, -64.0
    # floor and wall
    b = P["body"]
    lathe("floor", [(0, -H - 0.9), (IN + 1.6, -H - 0.9), (IN + 1.6, -H - 0.1), (IN, -H), (0, -H)], "white", b, seg=192)
    for r0 in (12, 25, 38, 48):
        lathe("floor_ring", [(r0 - 0.12, -H), (r0 - 0.1, -H + 0.05), (r0 + 0.1, -H + 0.05), (r0 + 0.12, -H)], "alu_dark", b, seg=160)
    lathe("wall", [(IN, -H), (IN, H), (IN + 1.1, H), (IN + 1.1, -H)], "white", b, seg=192, sweep=360 - (gap1 - gap0), start=gap1, closed=True)
    for k in range(72):
        a = 2 * math.pi * (k + 0.5) / 72
        d = math.degrees(a) - 360 if a > math.pi else math.degrees(a)
        if not gap0 - 1 < d < gap1 + 1:
            box("wall_rib_in", (0.35, 0.28, 2 * H), "alu", b, ((IN - 0.16) * math.cos(a), (IN - 0.16) * math.sin(a), 0), (0, 0, a), bevel=0)
            box("wall_rib_out", (0.9, 0.35, 2 * H + 1.2), "white", b, ((IN + 1.5) * math.cos(a), (IN + 1.5) * math.sin(a), 0), (0, 0, a), bevel=0)
            if k % 2 == 0:
                box("lamp", (0.12, 1.9, 0.28), "lamp", b, ((IN - 0.1) * math.cos(a + 0.0436), (IN - 0.1) * math.sin(a + 0.0436), 2.9), (0, 0, a + 0.0436), bevel=0)
    for z in (-H - 0.5, H + 0.5):
        lathe("rim", [(IN + 1.0, z - 0.5), (IN + 2.5, z - 0.5), (IN + 2.5, z + 0.5), (IN + 1.0, z + 0.5)], "alu", b, seg=192, closed=True)
    cyl("motor", 7.0, 4.0, "alu_dark", b, (0, 0, -H - 2.8), seg=64, bevel=0.3)
    cyl("bearing", 3.6, 2.6, "steel", b, (0, 0, -H + 1.1), seg=64, bevel=0.15)
    # catcher for the counterweight: a tunnel full of sand on the other side
    box("catcher", (34, 9.5, 9.6), "concrete", b, (-64, 12, 0), bevel=0.5)
    for x in (-52, -58, -64, -70, -76):
        box("catcher_rib", (0.9, 10.3, 10.4), "concrete", b, (x, 12, 0), bevel=0.15)
    # roof
    t = P["roof"]
    lathe("roof", [(0, H), (IN + 1.6, H), (IN + 1.6, H + 0.5), (IN - 2, H + 1.0), (8, H + 2.6), (0, H + 2.7)], "white", t, seg=192)
    for k in range(36):
        a = 2 * math.pi * k / 36
        box("roof_beam", (45.5, 0.42, 1.0), "white", t, (29.6 * math.cos(a), 29.6 * math.sin(a), H + 2.05), (0, math.atan2(1.6, 45), a), bevel=0.04, seg=1)
        box("roof_beam_in", (47, 0.22, 0.3), "alu", t, (28.5 * math.cos(a), 28.5 * math.sin(a), H - 0.12), (0, 0, a), bevel=0)
    for r0, z in ((16, H + 2.45), (30, H + 1.95), (43, H + 1.5)):
        lathe("roof_ring", [(r0 - 0.35, z - 0.4), (r0 - 0.35, z + 0.42), (r0 + 0.35, z + 0.42), (r0 + 0.35, z - 0.4)], "alu", t, seg=144, closed=True)
    cyl("hub_house", 8.2, 2.6, "alu_dark", t, (0, 0, H + 3.7), seg=72, bevel=0.35)
    cyl("hub_cap", 5.2, 1.8, "white", t, (0, 0, H + 5.7), seg=64, bevel=0.5)
    for k in range(8):
        a = 2 * math.pi * k / 8
        tube("vacuum_pipe", [(8 * math.cos(a), 8 * math.sin(a), H + 3.6), (12 * math.cos(a), 12 * math.sin(a), H + 3.7), (14 * math.cos(a), 14 * math.sin(a), H + 2.6)], 0.42, "steel", t)
    label("VYOMA", 15, t, (18.5, 18.5, H + 2.62), (0, 0, -R(sl.ANGLE)), "ink")

    # the arm: carbon fibre, its section follows equal stress (sling.machine)
    m, rho = P["arm"], sl.FIBRE
    pull = sl.MASS * sl.W ** 2 * sl.R
    rings = []
    for r in np.linspace(2.4, 47.4, 26):
        area = pull / rho["stress"] * math.exp(rho["density"] * sl.W ** 2 * (sl.R ** 2 - r * r) / (2 * rho["stress"]))
        w = math.sqrt(area * 1.9) * 1.06  # wide along the motion, flat across it
        h = area / w
        ring = []
        for q in range(20):
            a = 2 * math.pi * q / 20
            c, s = math.cos(a), math.sin(a)
            ring.append((w / 2 * math.copysign(abs(c) ** 0.45, c), -r, h / 2 * math.copysign(abs(s) ** 0.45, s)))
        rings.append(ring)
    loft("blade", rings, "carbon", m)
    cyl("hub", 3.0, 3.4, "titanium", m, seg=72, bevel=0.25)
    cyl("hub_top", 1.7, 5.4, "steel", m, (0, 0, 1.6), seg=48, bevel=0.2)
    for k in range(20):
        a = 2 * math.pi * k / 20
        cyl("hub_bolt", 0.13, 0.16, "steel", m, (2.55 * math.cos(a), 2.55 * math.sin(a), 1.75), seg=6)
    box("short_arm", (2.6, 6.0, 1.7), "carbon", m, (0, 5.0, 0), bevel=0.2)
    box("ballast", (7.6, 3.2, 3.9), "alu_dark", m, (0, 9.1, 0), bevel=0.3)
    for k in range(9):
        box("ballast_plate", (7.75, 0.12, 4.02), "steel", m, (0, 7.85 + 0.31 * k, 0), bevel=0.02)
    box("fork", (2.3, 1.5, 1.0), "titanium", m, (0, -48.0, 0), bevel=0.12)
    for x in (-3.4, 0, 3.4):
        box("beam_foot", (0.55, 0.9, 0.7), "titanium", m, (x, -48.9, 0), bevel=0.06)
    box("beam", (8.0, 0.5, 0.75), "titanium", m, (0, -48.75, 0), bevel=0.08)
    box("counter", (4.6, 2.2, 3.0), "orange", P["counter"], (0, 0, 0), bevel=0.25)
    for x in (-1.5, 0, 1.5):
        box("counter_band", (0.3, 2.3, 3.1), "steel", P["counter"], (x, 0, 0), bevel=0.03)
    for nm, sgn in (("clamp_L", 1), ("clamp_R", -1)):  # two jaws; they pivot at the beam
        for x in (-3.4, 0, 3.4):
            pts = [(x, -0.62 - 0.66 * math.sin(R(q)) + 0.0, sgn * (0.62 * math.cos(R(q)) if q > 0 else 0.62)) for q in (-55, -20, 15, 50, 80)]
            tube("jaw", [(x, 0.45, sgn * 0.3)] + pts, 0.1, "steel", P[nm])

    # the wall around the mouth of the exit tunnel, so that the wheel stays airtight; it leaves the projectile's way open
    top = H + 0.95
    for x in np.arange(8.5, 27.5, 1.0):
        y0 = -math.sqrt(IN ** 2 - x * x)
        fills = [(y0, -57.6, sgn * (2.65 + top) / 2, top - 2.65) for sgn in (-1, 1)] + [(-52.7, -57.6, 0, 5.4)] + ([(y0, -47.3, 0, 5.4)] if y0 > -47.3 else [])
        for a, b2, z, h in fills:
            box("tunnel_wall", (1.02, a - b2, h), "white", b, (x, (a + b2) / 2, z), bevel=0)
    for k in range(36):  # ribs on the motor side
        a = 2 * math.pi * k / 36
        box("floor_beam", (45.5, 0.42, 1.0), "white", b, (30 * math.cos(a), 30 * math.sin(a), -H - 1.2), (0, 0, a), bevel=0.04, seg=1)
    for r0 in (16, 30, 43):
        lathe("floor_ring_out", [(r0 - 0.35, -H - 1.9), (r0 - 0.35, -H - 0.8), (r0 + 0.35, -H - 0.8), (r0 + 0.35, -H - 1.9)], "alu", b, seg=144, closed=True)

    # exit tunnel along y = -50
    u, T = P["tunnel"], sl.TUNNEL_M
    lathe("tube", [(2.2, 13.0), (2.2, T), (2.6, T), (2.6, 13.0)], "white", u, (0, -50, 0), "x", seg=72, closed=True)
    for x in np.arange(24.5, T - 1, 3.5):
        lathe("hoop", [(2.6, x - 0.16), (2.95, x - 0.16), (2.95, x + 0.16), (2.6, x + 0.16)], "alu", u, (0, -50, 0), "x", seg=72, closed=True)
    for x in (31.0, 45.0):  # fast doors that shut behind the projectile
        for sgn in (-1, 1):
            box("door_drive", (1.5, 2.6, 4.6), "alu_dark", u, (x, -50, sgn * 4.7), bevel=0.2)
            box("door_band", (1.6, 2.7, 0.35), "orange", u, (x, -50, sgn * 5.3), bevel=0.05)
    lathe("mouth", [(2.2, T - 0.1), (2.2, T + 0.3), (3.3, T + 0.3), (3.3, T - 1.3), (2.6, T - 1.3)], "orange", u, (0, -50, 0), "x", seg=72, closed=True)
    for k in range(24):
        a = 2 * math.pi * k / 24
        cyl("mouth_bolt", 0.09, 0.14, "steel", u, (T + 0.36, -50 + 2.95 * math.cos(a), 2.95 * math.sin(a)), "x", seg=6)
    lathe("cover", [(0, T + 0.12), (2.3, T + 0.04), (2.3, T), (0, T + 0.08)], "cloth", P["cover"], (0, -50, 0), "x", seg=72)

    # everything below stands on level ground: +Z is up here, the origin is the middle of the wheel, the viewer looks along +Y
    g, G, c = P["legs"], -sl.CENTRE_M, math.cos(R(sl.ANGLE))

    def leg(name, foot, head, a, b_, mat, n=7):
        """A tapering box from the ground up; a, b_: (width along x, along y) at the foot and at the head."""
        rings = []
        for q in np.linspace(0, 1, n):
            x, y, z = (foot[i] + (head[i] - foot[i]) * q for i in range(3))
            w, d = (a[i] + (b_[i] - a[i]) * q ** 0.8 for i in (0, 1))
            k = 0.16 * min(w, d)
            rings.append([(x + sx * (w / 2 - e), y + sy * (d / 2 - f), z) for sx, sy, e, f in ((-1, -1, 0, k), (-1, -1, k, 0), (1, -1, k, 0), (1, -1, 0, k), (1, 1, 0, k), (1, 1, k, 0), (-1, 1, k, 0), (-1, 1, 0, k))])
        return loft(name, rings, mat, g)

    def lattice(x, y, w, top, step=7.0, r=0.28):
        m = max(1, round((top - G) / step))
        zs = np.linspace(G, top, m + 1)
        cs = [(x + sx * w / 2, y + sy * w / 2) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for q in cs:
            tube("tower_leg", [(*q, G), (*q, top)], r, "white", g, bend=1)
        for z0, z1 in zip(zs, zs[1:]):
            for i in range(4):
                p, q = cs[i], cs[(i + 1) % 4]
                tube("tower_tie", [(*p, z1), (*q, z1)], r * 0.55, "white", g, bend=1)
                tube("tower_tie", [(*p, z0), (*q, z1)], r * 0.5, "white", g, bend=1)
                tube("tower_tie", [(*q, z0), (*p, z1)], r * 0.5, "white", g, bend=1)
        box("tower_foot", (w + 5, w + 5, 1.6), "concrete", g, (x, y, G + 0.6), bevel=0.2)

    for sx in (-1, 1):  # four great legs carry the wheel at its sides
        for sy in (-1, 1):
            leg("great_leg", (sx * 47, sy * sl.LEG_M, G), (sx * 29, sy * 8.6, -5), (15, 7), (8.5, 2.6), "white")
            box("great_foot", (21, 13, 2.6), "concrete", g, (sx * 47, sy * sl.LEG_M, G + 0.9), bevel=0.3)
            box("great_head", (10.5, 3.6, 6), "alu_dark", g, (sx * 29, sy * 8.9, -5), bevel=0.4)
        tube("leg_tie", [(sx * 44.4, -30, G + 9), (sx * 44.4, 30, G + 9)], 1.0, "white", g, bend=1)
        leg("bearing_leg", (sx * 17, 31, G), (sx * 3.4, 12.6, -2), (7, 5), (3.6, 3.0), "white")  # the motor side
        box("bearing_foot", (11, 9, 2.0), "concrete", g, (sx * 17, 31, G + 0.7), bevel=0.25)
    for y in (-7.2, 0, 7.2):  # the cradle under the rim
        ring = [[((55.9 + e) * math.cos(R(q)), y + f, (55.9 + e) * math.sin(R(q))) for e, f in ((0, -1.1), (3.6, -1.1), (3.6, 1.1), (0, 1.1))] for q in np.linspace(-138, -42, 49)]
        loft("cradle", ring, "white", g)
    for q in range(-132, -47, 14):
        x, z = 59 * math.cos(R(q)), 59 * math.sin(R(q))
        if z - G > 4:
            for y in (-7.2, 7.2):
                leg("cradle_post", (x * 1.04, y * 1.25, G), (x, y, z), (3.0, 3.0), (2.0, 2.0), "white", 3)
    box("cradle_base", (92, 24, 3.4), "concrete", g, (0, 0, G + 1.2), bevel=0.3)
    cyl("motor_house", 6.4, 6.4, "alu_dark", g, (0, 12.6, 0), "y", seg=64, bevel=0.5)
    cyl("motor_cap", 4.2, 1.6, "white", g, (0, 16.4, 0), "y", seg=56, bevel=0.4)
    tube("vacuum_main", [(0, -12.2, 0), (0.8, -15.2, -1.2), (8, -21.5, -22), (15, -27, -50), (16, -28, G)], 1.7, "alu", g, bend=14)  # pumps the wheel empty through its axle
    cyl("vacuum_flange", 3.2, 0.9, "alu_dark", g, (0, -11.9, 0), "y", seg=48, bevel=0.15)
    box("pump_house", (17, 10, 6), "white", g, (24, -34, G + 3), bevel=0.25)
    for k in range(4):
        cyl("pump", 1.5, 3.2, "steel", g, (18 + 4 * k, -41.5, G + 1.6), seg=28, bevel=0.3)
    for d in (27, 50):  # towers under the exit tunnel
        x = (sl.R + d) * c
        z = (d - sl.R) * c
        lattice(x + 2.2, 0, 8.5, z - 5.2)
        box("saddle", (9.5, 9.5, 1.2), "alu_dark", g, (x + 2.2, 0, z - 4.7), bevel=0.15)
        for y in (-3.4, 3.4):
            tube("saddle_arm", [(x + 2.2, y, z - 4.4), (x, y, z)], 0.45, "steel", g, bend=1)
    lattice(-62, 13, 6.5, 14.0)  # lift and stairs to the axle
    box("lift_car", (4.4, 4.4, 5), "orange", g, (-62, 13, -34), bevel=0.2)
    box("bridge", (56, 2.2, 0.4), "alu", g, (-33, 13, 5.5), bevel=0.05)
    leg("sand_trap", (-66, 0, G), (-57, 0, -38), (44, 20), (22, 13), "concrete")  # stops the counterweight
    box("apron", (208, 122, 2.0), "concrete", g, (-4, 4, G - 0.82), bevel=0.2)
    for x, y, h, t_ in ((-32, -46, 21, 0.5), (60, -30, 15, -0.7), (-84, -30, 10, 0.9)):  # boom lifts, as big as in life
        for q in (-1.1, 1.1):
            for e in (-1.4, 1.4):
                cyl("wheel", 0.55, 0.5, "ink", g, (x + e, y + q * 1.05, G + 0.7), "y", seg=20)
        box("lift_body", (4.2, 2.2, 1.2), "orange", g, (x, y, G + 1.5), bevel=0.15)
        k = (x + 6 * t_, y + 1, G + h * 0.55)
        e = (x + 13 * t_, y + 5, G + h)
        tube("boom", [(x, y, G + 2), k], 0.28, "orange", g, bend=1)
        tube("boom", [k, e], 0.2, "orange", g, bend=1)
        box("basket", (1.8, 0.9, 1.1), "orange", g, e, bevel=0.04)
    for x, y, a_ in ((-58, -44, 0.2), (30, -50, -0.1), (88, -34, 1.2), (-96, -18, 1.5)):
        box("truck_cab", (2.6, 2.5, 2.6), "white", g, (x + 4.6 * math.cos(a_), y + 4.6 * math.sin(a_), G + 1.9), (0, 0, a_), bevel=0.25)
        box("truck_box", (7.0, 2.5, 2.9), "alu", g, (x, y, G + 2.2), (0, 0, a_), bevel=0.1)
    for x, y in ((-29, -48), (-27.5, -47), (12, -45), (13.4, -45.6), (40, -46), (58, -33), (-60, -40), (20, -46.5)):
        cyl("person", 0.24, 1.35, "orange" if x > 0 else "ink", g, (x, y, G + 0.95), seg=10, bevel=0.1)
        cyl("helmet", 0.16, 0.26, "white", g, (x, y, G + 1.78), seg=10, bevel=0.1)

    w = P["town"]  # behind the wheel
    w.location = (-34, 74, G + 53)
    Z0 = -53.0
    box("hall", (30, 66, 15), "white", w, (-72, -6, Z0 + 7.5), bevel=0.3)
    box("hall_roof", (31, 67, 0.8), "alu_dark", w, (-72, -6, Z0 + 15.3), bevel=0.15)
    for k in range(13):
        box("hall_fin", (0.6, 0.5, 14.4), "alu", w, (-87.2, -36 + 5 * k, Z0 + 7.3), bevel=0)
        if k < 12:
            box("window", (0.25, 3.6, 3.0), "glass", w, (-87.05, -33.5 + 5 * k, Z0 + 10.2), bevel=0)
            box("window", (0.25, 3.6, 3.0), "glass", w, (-87.05, -33.5 + 5 * k, Z0 + 4.6), bevel=0)
    for k in range(9):
        box("hall_rib", (0.5, 0.6, 14.4), "alu", w, (-85 + 3.25 * k, 27.2, Z0 + 7.3), bevel=0)
        box("hall_rib", (0.5, 0.6, 14.4), "alu", w, (-85 + 3.25 * k, -39.2, Z0 + 7.3), bevel=0)
    for k in range(4):
        box("hall_gate", (0.3, 9, 9.5), "alu_dark", w, (-56.9, -30 + 16 * k, Z0 + 4.8), bevel=0.05)
    for k in range(5):
        box("skylight", (22, 2.2, 1.0), "glass", w, (-72, -30 + 12 * k, Z0 + 16.0), bevel=0.1)
    box("office", (15, 30, 21), "white", w, (-78, 46, Z0 + 10.5), bevel=0.3)
    for f in range(5):
        box("office_glass", (15.2, 28, 2.2), "glass", w, (-78, 46, Z0 + 3 + 4 * f), bevel=0)
    for k in range(4):  # flywheels that store the energy for the spin-up
        cyl("store", 5.2, 7, "white", w, (-108, -50 + 13 * k, Z0 + 3.5), seg=48, bevel=0.4)
        cyl("store_cap", 3.2, 1.2, "alu_dark", w, (-108, -50 + 13 * k, Z0 + 7.5), seg=40, bevel=0.2)
    for k in range(3):
        cyl("tank", 3.2, 11, "alu", w, (-108, 22 + 9 * k, Z0 + 5.5), seg=40, bevel=0.8)
    lathe("mast", [(0.5, Z0), (0.14, Z0 + 42), (0, Z0 + 46)], "alu", w, (-112, 62, 0), seg=10)
    for x, y in ((-99, 57), (-103, 57), (-107, 57), (-99, 64), (-107, 64)):
        box("car", (2.0, 4.4, 1.5), "ink" if x % 2 else "white", w, (x, y, Z0 + 0.8), bevel=0.35)

    # the projectile: nose along +X, origin at its middle
    rad, L = sl.DIAMETER / 2, sl.LENGTH / 2
    ogive = [(rad, -5.4), (rad, 2.9)] + [(rad * (1 - q ** 1.8), 2.9 + (L - 2.9) * q) for q in np.linspace(0.06, 0.985, 22)]
    tail = [(0.40, -L), (rad, -5.4)]
    inner = [(max(0.0, r - 0.03), x) for r, x in tail + ogive]
    for nm, st in (("shell_L", 0.0), ("shell_R", 180.0)):
        p = P[nm]
        lathe("shell", tail + ogive, "carbon", p, axis="x", seg=72, sweep=180.0, start=st, smooth=50)
        lathe("lining", list(reversed(inner)), "cloth", p, axis="x", seg=72, sweep=180.0, start=st, smooth=50)
        lathe("tip", [(0.075, L - 0.42), (0.04, L - 0.12), (0.0, L)], "niobium", p, axis="x", seg=32, sweep=180.0, start=st, smooth=60)
        for a in (st + 45, st + 135):
            bm = bmesh.new()
            prof = [(0.44, -L + 0.05), (1.12, -L - 0.15), (1.12, -L + 0.55), (rad - 0.01, -L + 2.3)]
            v = [[bm.verts.new((x, r, q)) for r, x in prof] for q in (-0.022, 0.022)]
            bm.faces.new(v[0]); bm.faces.new(v[1])
            for i in range(4):
                bm.faces.new((v[0][i], v[0][(i + 1) % 4], v[1][(i + 1) % 4], v[1][i]))
            finish(bm, "fin", "alu_dark", p, rot=(R(a), 0, 0), smooth=0)
    for y, turn, nm in ((-rad - 0.004, 0, "shell_R"), (rad + 0.004, 180, "shell_L")):
        label("VYOMA", 0.55, P[nm], (-1.6, y, 0), (R(90), 0, R(turn)), "ink_white")

    def bell(p, r0, r1, x, h):
        wall = [(r0 + (r1 - r0) * math.sqrt(q), x - h * q) for q in np.linspace(0, 1, 14)]
        lathe("bell", [(r0 * 1.6, x + 0.1)] + [(r + 0.012, q) for r, q in wall] + list(reversed(wall)), "niobium", p, axis="x", seg=56, smooth=60)
    p = P["one"]
    bell(p, 0.09, 0.33, -5.75, 0.75)
    lathe("tank", [(0.1, -5.7), (0.36, -5.62), (0.49, -5.35), (0.49, 1.3)], "carbon", p, axis="x", seg=72)
    for x in np.arange(-5.0, 1.3, 0.9):
        lathe("tank_hoop", [(0.49, x - 0.03), (0.502, x - 0.02), (0.502, x + 0.02), (0.49, x + 0.03)], "titanium", p, axis="x", seg=72)
    lathe("interstage", [(0.49, 1.3), (0.5, 1.32), (0.5, 2.0), (0.47, 2.0), (0.47, 1.3)], "alu_dark", p, axis="x", seg=72)
    p = P["two"]
    bell(p, 0.05, 0.27, 1.98, 0.6)
    lathe("tank", [(0.05, 1.95), (0.34, 2.03), (0.49, 2.25), (0.49, 2.95), (0.478, 3.6), (0.455, 3.95), (0.3, 4.06), (0, 4.08)], "white", p, axis="x", seg=72)
    lathe("tank_band", [(0.493, 2.4), (0.493, 2.62)], "gold", p, axis="x", seg=72)
    p, k = P["cargo"], sl.can
    r0 = k["diameter_m"] / 2
    n = k["count"]
    lathe("deck", [(0, 4.09), (0.44, 4.09), (0.44, 4.13), (0, 4.13)], "alu", p, axis="x", seg=48)
    lathe("post", [(0.02, 4.1), (0.02, 4.82)], "alu", p, axis="x", seg=12)
    for q in range(n):
        layer, q7 = divmod(q, 7)
        a = 2 * math.pi * q7 / 6 + layer * math.pi / 6
        rr = 0.0 if q7 == 6 else 0.27
        x = 4.28 + 0.30 * layer
        prof = [(r0 * math.sin(e), -r0 * math.cos(e)) for e in np.linspace(0, math.pi, 25)]
        lathe("canister", prof, "titanium", p, (x, rr * math.cos(a), rr * math.sin(a)), "x", seg=32, smooth=80)
        lathe("belt", [(r0 + 0.001, -0.016), (r0 + 0.006, -0.012), (r0 + 0.006, 0.012), (r0 + 0.001, 0.016)], "orange", p, (x, rr * math.cos(a), rr * math.sin(a)), "x", seg=32)
    for q in range(3):
        a = 2 * math.pi * q / 3 + 0.26
        tube("cage", [(4.1, 0.43 * math.cos(a), 0.43 * math.sin(a)), (4.45, 0.42 * math.cos(a), 0.42 * math.sin(a)), (4.8, 0.25 * math.cos(a), 0.25 * math.sin(a))], 0.012, "alu", p)
    return root


MAT["concrete"] = material("concrete", (0.46, 0.455, 0.44), 0.0, 0.88)
MAT["lamp"] = material("lamp", (1, 1, 1), 0.0, 0.5, emit=(1.0, 0.97, 0.9))
sling = sling_model()
merge(sling)
export(sling, OUT / "sling.glb")


# ------------------------------------------------------------------ pictures
def render(folder):
    sc_ = bpy.context.scene
    sc_.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = kind
            prefs.get_devices()
            for d in prefs.devices:
                d.use = True
            sc_.cycles.device = "GPU"
            break
        except TypeError:
            continue
    sc_.cycles.samples, sc_.cycles.use_denoising = 96, True
    sc_.view_settings.view_transform = "AgX"
    sc_.render.resolution_x, sc_.render.resolution_y = 1600, 900
    w = bpy.data.worlds.new("w")
    sc_.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs["Color"].default_value, w.node_tree.nodes["Background"].inputs["Strength"].default_value = (0.02, 0.03, 0.05, 1), 1.0

    def light(kind, energy, at, size, color=(1, 1, 1), aim=(0, 0, 0)):
        L = bpy.data.lights.new("l", kind)
        L.energy, L.color = energy, color
        if kind == "AREA":
            L.size = size
        o = bpy.data.objects.new("l", L)
        bpy.context.collection.objects.link(o)
        o.location = at
        o.rotation_euler = (Vector(aim) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
        return o
    light("SUN", 4.5, (6, -5, 8), 0, (1, 0.97, 0.92))
    light("AREA", 700, (0, 3, -9), 14, (0.35, 0.55, 1.0))
    light("AREA", 260, (-7, 6, 5), 4, (0.8, 0.88, 1.0))
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    bpy.context.collection.objects.link(cam)
    sc_.camera = cam

    def shot(name, at, aim, lens):
        cam.location, cam.data.lens = at, lens
        cam.rotation_euler = (Vector(aim) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
        sc_.render.filepath = str(Path(folder) / name)
        bpy.ops.render.render(write_still=True)
        print("RENDERED", name)
    shot("front.png", (5.2, -4.6, 2.4), (0, 0.2, -0.05), 40)
    shot("aft.png", (-2.1, -1.5, 0.75), (-0.2, 0, 0.0), 42)
    shot("bus.png", (2.0, -1.55, 1.15), (0.05, 0, 0.0), 40)
    shot("below.png", (1.35, -1.5, -1.75), (0, 0, -0.15), 40)
    light("AREA", 6, (30.5, -0.5, 0.6), 0.5, aim=(30, 0, 0))
    light("AREA", 3, (29.6, -0.6, 0.3), 0.4, (0.7, 0.8, 1), aim=(30, 0, 0))
    light("SUN", 1.5, (66, -30, 40), 0, aim=(60, 0, 15))
    shot("rocket.png", (112, -78, 12), (60, 0, 15), 50)
    shot("nose.png", (66.5, -7.5, 33.5), (60, 0, 30.5), 40)
    shot("engine.png", (30.22, -0.27, 0.27), (30, 0.01, 0.012), 45)


if RENDER:
    Path(RENDER).mkdir(parents=True, exist_ok=True)
    render(RENDER)
