"""Does a response create a new close approach to something else, or make an existing one closer? Every trajectory is compared with every available object.

Preliminary screening only: these objects come without covariance, so distances are reported and no probability is given.
Objects are either synthetic states at TCA (flown with the same two-body + J2 model) or real catalogue elements (SGP4). For the
latter the changed path is the SGP4 path plus the change that the burn causes, so the two force models are never mixed.
"""
from __future__ import annotations

import math

import numpy as np

from app.orbital_physics.batch import advance, closest, steps_for

STEP = 60.0
CLOSER_KM = 0.05  # our choice: smaller changes of an existing approach are ignored
MARGIN_KM = 8.0  # straight-line error inside half a step is at most 0.5 * 0.0164 km/s^2 * 30^2 = 7.4 km


def _near(paths: np.ndarray, objs: np.ndarray, limit: float) -> list[tuple[int, int, float]]:
    """(path, object, time shift) for every pair whose straight-line closest approach inside +-half a step is under limit + margin."""
    d = objs[None, :, :3] - paths[:, None, :3]
    w = objs[None, :, 3:6] - paths[:, None, 3:6]
    t = np.clip(-np.einsum("pok,pok->po", d, w) / np.maximum(np.einsum("pok,pok->po", w, w), 1e-9), -STEP / 2, STEP / 2)
    q = np.linalg.norm(d + w * t[..., None], axis=2)
    return [(int(p), int(o), float(t[p, o])) for p, o in zip(*np.where(q < limit + MARGIN_KM))]


def _flown(objects: dict, ts: np.ndarray) -> np.ndarray:
    """(time, object, 6): the objects on this time grid. Kept with the objects, because one study screens the same span more than once."""
    kept = objects.get("_flown")
    if kept is None or kept[0][0] > ts[0] or kept[0][-1] < ts[-1]:
        y, out = advance(objects["states"], ts[0], steps_for(ts[0])), []
        for _ in ts:
            out.append(y)
            y = advance(y, STEP, 1)
        objects["_flown"] = kept = (ts, np.array(out))
    i = int(round((ts[0] - kept[0][0]) / STEP))
    return kept[1][i:i + len(ts)]


def screen(paths: list, objects: dict | None, t0: float, t1: float, limit_km: float, states: bool = False) -> dict:
    """paths[0] is the unchanged orbit, the others are responses (functions t -> rows of r, v; t in seconds from TCA).
    `states`: also return each object's state at its closest approach."""
    if not objects or (objects["kind"] == "states_at_tca" and not len(objects["states"])):
        return {"available": False, "objects": 0, "approaches": [[] for _ in paths], "note": "No other objects were available, so new encounters could not be checked."}
    ts = np.arange(math.floor(t0 / STEP), math.ceil(t1 / STEP) + 1) * STEP  # whole minutes, so that stored flights can be reused
    P = np.stack([np.asarray(p(ts))[:, :6] for p in paths])  # (path, time, 6)
    hits: list[tuple[int, int, float, np.ndarray, np.ndarray]] = []
    if objects["kind"] == "states_at_tca":
        n, table = len(objects["states"]), _flown(objects, ts)
        for k, t in enumerate(ts):
            for p, o, _ in _near(P[:, k], table[k], limit_km):
                hits.append((p, o, float(t), P[p, k], table[k, o]))
    else:
        states = objects["states_at"]  # function(times) -> (object, time, 6), NaN where the orbit model fails
        n, base = len(objects["names"]), np.asarray(objects["primary_at"](ts))
        P = P - P[:1] + base[None]
        for a in range(0, len(ts), 60):
            S = states(ts[a:a + 60])
            for k in range(S.shape[1]):
                for p, o, _ in _near(P[:, a + k], np.nan_to_num(S[:, k], nan=1e9), limit_km):
                    hits.append((p, o, float(ts[a + k]), P[p, a + k], S[o, k]))
    out: list[list[dict]] = [[] for _ in paths]
    if hits:
        dt, ra, rb = closest(np.array([h[3] for h in hits]), np.array([h[4] for h in hits]))
        for (p, o, t, _, _), s, x, z in zip(hits, dt, ra, rb):
            miss, when = float(np.linalg.norm(z[:3] - x[:3])), t + float(s)
            if miss <= limit_km and abs(s) <= STEP and not any(e["index"] == o and abs(e["t_s"] - when) < STEP for e in out[p]):
                out[p].append({"object": objects["names"][o], "index": o, "t_s": round(when, 1), "miss_km": round(miss, 3), "rel_speed_km_s": round(float(np.linalg.norm(z[3:6] - x[3:6])), 2), **({"state": z, "exact_s": when} if states else {})})
    for p in range(1, len(paths)):
        for e in out[p]:
            same = [b["miss_km"] for b in out[0] if b["index"] == e["index"] and abs(b["t_s"] - e["t_s"]) < 120]
            e["before_km"] = min(same) if same else None
            e["new"] = not same or e["miss_km"] < e["before_km"] - CLOSER_KM  # an approach that already existed must not be made closer
    return {"available": True, "objects": n, "approaches": out, "from_s": float(t0), "to_s": float(t1), "limit_km": limit_km, "description": objects["description"],
            "note": "Preliminary screening by distance. These objects have no covariance, so no probability is given."}
