"""Wind test on the finished 3D models: test particles fly at the satellite like the thin air of a low orbit, hit it, and leave again.

    blender --background --factory-startup --python scripts/blender/wind_test.py

Free-molecular flow: at 200 km and above the air molecules meet the satellite, not each other. Every ray carries momentum; where it hits,
it leaves in a random direction (cosine law) with the speed of a gas at the wall's temperature, and may hit another part again.
Results are areas [m^2]: force = pressure of the flow (rho v^2 / 2) x area. Writes backend/app/aegis/manta_wind.json.
"""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[2]
N = 48400  # rays for each position
V, WALL_K, ACCOMMODATION, AIR_K, U = 7700.0, 300.0, 0.95, 900.0, 16 * 1.66053907e-27  # atomic oxygen
KB = 1.380649e-23
rng = np.random.default_rng(3)


def load(name, wing_deg, spread=1.0):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(ROOT / "frontend/public/assets/models" / name))
    for o in bpy.data.objects:
        if o.name.startswith("wing_"):
            o.rotation_mode = "XYZ"
            o.rotation_euler = (0, math.radians(wing_deg), 0)
    bpy.context.view_layer.update()
    root = next(o for o in bpy.data.objects if o.parent is None)
    shift = Matrix.Translation(-root.matrix_world.translation)
    verts, faces = [], []
    for o in bpy.data.objects:
        if o.type != "MESH":
            continue
        k, m = len(verts), shift @ o.matrix_world
        verts += [m @ v.co for v in o.data.vertices]
        faces += [[k + i for i in p.vertices] for p in o.data.polygons]
    return BVHTree.FromPolygons(verts, faces), max(v.length for v in verts) + 0.1


def blow(tree, R, pitch, yaw=0.0):
    """Flow comes from ahead (+X), the satellite's nose is raised by `pitch`. Returns areas along and across the flow."""
    a, b = math.radians(pitch), math.radians(yaw)
    flow = Vector((-math.cos(a) * math.cos(b), -math.sin(b), math.sin(a) * math.cos(b)))  # in body axes: the air comes from below the raised nose
    e1 = flow.cross(Vector((0, 1, 0.001))).normalized()
    e2 = flow.cross(e1)
    reach, R = R, 1.35 * R  # the beam is wider than the satellite: hot molecules also drift in from beside it
    side = 2 * R / math.sqrt(N)  # one ray in each cell of a grid: less noise than purely random places
    push, turn, hit, bounces = Vector((0, 0, 0)), Vector((0, 0, 0)), 0, 0
    wall = math.sqrt(2 * KB * WALL_K / U)
    n = int(math.sqrt(N))
    u = (np.arange(n) + rng.random((n, n))) * side - R
    w = (np.arange(n)[:, None] + rng.random((n, n))) * side - R
    heat = rng.normal(0, math.sqrt(KB * AIR_K / U) / V, (n, n, 2))
    for i in range(n):
        for k in range(n):
            if u[i, k] ** 2 + w[i, k] ** 2 > R * R:
                continue
            c = (flow + e1 * heat[i, k, 0] + e2 * heat[i, k, 1])
            at, d, speed = -flow * reach * 1.05 + e1 * u[i, k] + e2 * w[i, k], c.normalized(), 1.0
            for q in range(8):
                p, nrm, _, _ = tree.ray_cast(at, d)
                if p is None:
                    break
                if q == 0:
                    hit += 1
                bounces += 1
                if nrm.dot(d) > 0:
                    nrm = -nrm
                t = nrm.orthogonal().normalized()
                r, f = math.sqrt(rng.random()), 2 * math.pi * rng.random()
                out = (t * (r * math.cos(f)) + nrm.cross(t) * (r * math.sin(f)) + nrm * math.sqrt(max(0, 1 - r * r))).normalized()
                warm = wall * math.sqrt(-math.log(max(1e-12, rng.random() * rng.random()))) / V  # speed of a gas leaving a wall
                new = math.sqrt(ACCOMMODATION * warm * warm + (1 - ACCOMMODATION) * speed * speed)
                j = d * speed - out * new
                push += j
                turn += p.cross(j)
                at, d, speed = p + nrm * 1e-5, out, new
    cell = 2 * side * side  # two, because the reference pressure is rho v^2 / 2
    lift_dir = Vector((math.sin(a) * math.cos(b), 0, math.cos(a) * math.cos(b))).normalized() if abs(yaw) < 1 else Vector((0, 0, 1))
    return {"drag": push.dot(flow) * cell, "lift": push.dot(lift_dir) * cell, "torque": -turn.y * cell, "area": hit * side * side, "bounces": bounces / max(1, hit)}


def silhouette(tree, R, pitch, yaw=0.0, n=420):
    """Area that something fast and cold (debris) sees from this side [m^2]. The air's own heat motion plays no part here."""
    a, b = math.radians(pitch), math.radians(yaw)
    flow = Vector((-math.cos(a) * math.cos(b), -math.sin(b), math.sin(a) * math.cos(b)))
    e1 = flow.cross(Vector((0, 1, 0.001))).normalized() if abs(math.sin(b)) < 0.9 else flow.cross(Vector((0, 0, 1))).normalized()
    e2, side, hit = flow.cross(e1), 2 * R / n, 0
    g = (np.arange(n) + 0.5) * side - R
    for u in g:
        for w in g:
            if u * u + w * w < R * R and tree.ray_cast(-flow * R * 1.5 + e1 * (u + rng.random() * side / 2) + e2 * (w + rng.random() * side / 2), flow)[0] is not None:
                hit += 1
    return hit * side * side


rays, out = 0, {}
PITCH, WING = [0, 10, 20, 30, 45, 60, 75, 90], [0, 30, 60, 90]
grid = {k: [] for k in ("drag", "lift", "torque", "area")}
for wing in WING:
    tree, R = load("aegis-02.glb", wing)
    rows = [blow(tree, R, p) for p in PITCH]
    rays += N * len(PITCH)
    for r, p in zip(rows, PITCH):
        r["area"] = silhouette(tree, R, p)
    for k in grid:
        grid[k].append([round(r[k], 4) for r in rows])
    if wing == 0:
        out["around"] = [{"azimuth": z, "area": round(silhouette(tree, R, 0, z), 4)} for z in range(0, 181, 15)]
tree, R = load("aegis-01.glb", 0)
first = {**blow(tree, R, 0), "area": silhouette(tree, R, 0)}
tree, R = load("aegis-01.glb", 40)
sun = [silhouette(tree, R, 0, z) for z in (0, 45, 90)]
rays += N
tree, R = load("aegis-01.glb", 0)
duck = [silhouette(tree, R, 0, z) for z in (0, 45, 90)]  # the box with its wings edge-on
tree, R = load("aegis-02.glb", 40)
out["around_wings_to_sun"] = [{"azimuth": z, "area": round(silhouette(tree, R, 0, z), 4)} for z in (0, 30, 60, 90)]
json_out = {"rays": rays, "speed_m_s": V, "accommodation": ACCOMMODATION, "pitch": PITCH, "wing": WING, "manta": {**grid, **out}, "aegis01": {"drag": round(first["drag"], 4), "area": round(first["area"], 4), "area_wings_to_sun": [round(q, 3) for q in sun], "area_ducking": [round(q, 3) for q in duck]}}
(ROOT / "backend/app/aegis/manta_wind.json").write_text(json.dumps(json_out, indent=1), encoding="utf-8")
print("WIND", json.dumps(json_out))
