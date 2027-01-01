"""Hypothetical what-if for a REAL inspected pair (Mode 03 — orbital digital twin, clearly separated from monitoring).

Both objects' current SGP4 states (TEME -> J2000) initialise a numerical twin: Cowell DOP853 with J2 (no drag/SRP).
The twin's own closest approach is compared with the SGP4 reference; if they differ by more than 2 km the twin is
flagged NOT representative (force-model mismatch) and the result is shown only as an illustration.
SLSQP finds the smallest delta-v (RTN at the burn time) that raises the twin's separation to the target.
Nothing here changes live state or contacts any spacecraft: a hypothetical branch only.
"""
from __future__ import annotations

import math
import time
import uuid
from datetime import datetime, timedelta, timezone

import numpy as np
from scipy.optimize import minimize

from app.digital_twin.twin import rtn_to_eci
from app.live.elements import jd_of
from app.live.proximity import co_located, pair_tca
from app.orbital_physics.conjunction import find_tca
from app.orbital_physics.numerical import integrate
from app.orbital_physics.sgp4_prop import precession_mod_to_j2000
from app.orbital_physics.twobody import R_EARTH, add, orbital_summary

MAX_WINDOW_H = 12.0
SCREEN_TARGET_KM = 5.0  # default separation target (a screening-style threshold); operator may override
REPRESENTATIVE_KM = 2.0
SECONDARY_KM = 1.0  # a new approach closer than this to another catalogued object rejects the burn (our demonstration value)
MAX_ELEMENT_AGE_D = 7.0  # older published elements are treated as stale (our demonstration value; SGP4 error grows by km per day)


def _others_after(monitor, revised, original, t_burn: float, end: float, t0: datetime, pair, step: float = 20.0) -> list[dict] | None:
    """Approaches of the revised path to every other catalogued object, from the burn to the end of the window. The
    revised path is the SGP4 path plus the twin's burn effect, so the two force models never mix. None if not possible."""
    from sgp4.api import SatrecArray
    i0 = monitor.index[pair[0]]
    joined = co_located(monitor, pair[0], t0)
    others = [i for i in range(len(monitor.sets)) if monitor.entries[i].get("norad_id") not in {*pair, *joined} and i not in (i0, monitor.index[pair[1]])]
    if not others:
        return []
    jd, fr = jd_of(t0)
    ts = np.arange(t_burn, end, step)
    frs, m = fr + ts / 86400.0, np.array(precession_mod_to_j2000(jd + fr + 69.184 / 86400.0))
    e0, r0, v0 = monitor.sets[i0].satrec.sgp4_array(np.full(ts.shape, jd), frs)
    if (e0 != 0).any():
        return None
    a, b = [np.array([np.concatenate(f(t)) for t in ts]) for f in (revised, original)]
    base = np.hstack((r0 @ m.T, v0 @ m.T))
    rev, out = base + a - b, []
    for k in range(0, len(others), 64):
        ids = others[k:k + 64]
        e, r, v = SatrecArray([monitor.sets[i].satrec for i in ids]).sgp4(np.full(ts.shape, jd), frs)
        r, v = r @ m.T, v @ m.T
        miss = []
        for path in (rev, base):  # straight-line closest approach inside each step
            d, w = r - path[None, :, :3], v - path[None, :, 3:]
            tau = np.clip(-np.einsum("ijk,ijk->ij", d, w) / np.maximum(np.einsum("ijk,ijk->ij", w, w), 1e-12), -step / 2, step / 2)
            q = np.linalg.norm(d + w * tau[..., None], axis=2)
            q[e != 0] = np.inf
            miss.append(q)
        for j, i in enumerate(ids):
            n = int(np.argmin(miss[0][j]))
            if miss[0][j, n] < SECONDARY_KM:
                before = float(miss[1][j, max(0, n - 2):n + 3].min())
                out.append({"norad_id": monitor.entries[i].get("norad_id"), "name": monitor.entries[i]["name"], "miss_km": round(float(miss[0][j, n]), 3),
                            "before_km": round(before, 3), "tca_utc": (t0 + timedelta(seconds=float(ts[n]))).isoformat(), "new": before >= SECONDARY_KM or float(miss[0][j, n]) < before - 0.05})
    return out


def _state_j2000(sat, t0: datetime):
    jd, fr = jd_of(t0)
    e, r, v = sat.sgp4(jd, fr)
    if e != 0:
        raise ValueError("SGP4 failed at the current epoch")
    m = np.array(precession_mod_to_j2000(jd + fr + 69.184 / 86400.0))
    return tuple(m @ np.array(r)), tuple(m @ np.array(v))


def whatif(monitor, a: int, b: int, lead_s: float = 600.0, target_km: float | None = None, epoch: datetime | None = None) -> dict:
    t_start = time.perf_counter()
    # ONE reference epoch for everything below: the SGP4 states, the TCA search, the burn time and every reported UTC time.
    t0 = epoch or datetime.now(timezone.utc)
    ref = pair_tca(monitor, a, b, hours=MAX_WINDOW_H, epoch=t0)
    if ref is None:
        raise ValueError("pair not available")
    tca = ref["tca_offset_s"]
    if tca < lead_s + 300:
        raise ValueError(f"next closest approach is in {tca:.0f} s — too soon for a burn {lead_s:.0f} s from now")
    ra, va = _state_j2000(monitor.sets[monitor.index[a]].satrec, t0)
    rb, vb = _state_j2000(monitor.sets[monitor.index[b]].satrec, t0)
    end = min(MAX_WINDOW_H * 3600, tca + 1800)
    prim = integrate(ra, va, 0.0, end, "j2")
    sec = integrate(rb, vb, 0.0, end, "j2")
    orig = find_tca(prim, sec, 0.0, end, step=20.0)
    gap = abs(orig["miss_km"] - ref["miss_km"])
    representative = gap <= REPRESENTATIVE_KM and abs(orig["tca_s"] - tca) < 120
    target = target_km if target_km else SCREEN_TARGET_KM
    if orig["miss_km"] >= target:  # no hypothetical burn is justified: report that instead of inventing one
        return {"id": f"WI-{uuid.uuid4().hex[:6].upper()}", "primary": a, "secondary": b, "name_primary": ref["name_a"], "name_secondary": ref["name_b"],
                "reference_epoch_utc": t0.isoformat(), "status": "NO_BURN_NEEDED" if representative else "INSUFFICIENT_INFORMATION",
                "burn_utc": None, "dv_rtn_m_s": [0.0, 0.0, 0.0], "dv_m_s": 0.0,
                "original": {"miss_km": round(orig["miss_km"], 3), "tca_utc": (t0 + timedelta(seconds=orig["tca_s"])).isoformat(),
                             "r_a_tca_km": list(orig["r_primary_km"]), "r_b_tca_km": list(orig["r_secondary_km"])}, "revised": None,
                "sgp4_reference": {"miss_km": ref["miss_km"], "tca_utc": ref["tca_utc"]}, "twin_vs_sgp4_km": round(gap, 3),
                "representative": representative, "trajectory_original": [], "trajectory_revised": [],
                "constraints": [{"constraint": "manoeuvre_needed", "passed": True,
                                 "detail": f"twin separation {orig['miss_km']:.2f} km already >= target {target:.1f} km: no hypothetical burn required"}],
                "optimizer": None, "method": "SGP4 state -> Cowell DOP853 + J2 twin", "target_km": target,
                "disclaimer": "HYPOTHETICAL branch from public catalogue estimates (no covariance, no Pc). No real spacecraft is commanded.",
                "seconds": round(time.perf_counter() - t_start, 2)}
    rb_, vb_ = prim(lead_s)
    cache: dict = {}

    def revised_of(dv):
        key = tuple(np.round(dv, 6))
        if key not in cache:
            post = integrate(rb_, add(vb_, rtn_to_eci(rb_, vb_, tuple(x / 1000 for x in dv))), lead_s, end, "j2")
            f = lambda t, post=post: prim(t) if t < lead_s else post(t)  # noqa: E731
            cache[key] = (f, find_tca(f, sec, 0.0, end, step=20.0))
        return cache[key]
    r = minimize(lambda v: float(np.dot(v, v)), np.array([0.0, 0.05, 0.0]), method="SLSQP",
                 bounds=[(-1, 1), (-1, 1), (-0.5, 0.5)],
                 constraints=[{"type": "ineq", "fun": lambda v: revised_of(v)[1]["miss_km"] - target}],
                 options={"maxiter": 60, "ftol": 1e-9, "eps": 1e-3})
    f_rev, res = revised_of(r.x)
    dv = [float(x) for x in r.x]
    s1 = orbital_summary(*f_rev(lead_s + 1))
    hp = s1["semi_major_axis_km"] * (1 - s1["eccentricity"]) - R_EARTH
    dvm = math.sqrt(sum(x * x for x in dv))
    cons = [{"constraint": "feasible_within_limits", "passed": bool(r.success),
             "detail": "SLSQP converged" if r.success else f"no burn within the bounds reaches the target ({r.message})"},
            {"constraint": "separation_target", "passed": res["miss_km"] >= target - 1e-3, "detail": f"{res['miss_km']:.3f} km vs target {target:.3f} km"},
            {"constraint": "delta_v_limit", "passed": dvm <= 1.0, "detail": f"|dv| {dvm:.4f} m/s (limit 1 m/s per burn)"},
            {"constraint": "perigee_altitude", "passed": hp >= 200.0, "detail": f"perigee {hp:.1f} km (min 200 km)"},
            {"constraint": "twin_representative", "passed": representative, "detail": f"twin vs SGP4 miss differ by {gap:.3f} km (limit {REPRESENTATIVE_KM} km)"}]
    cons.append({"constraint": "burn_window", "passed": lead_s < min(orig["tca_s"], res["tca_s"]),
                 "detail": f"burn {lead_s:.0f} s after the reference epoch; closest approach at {orig['tca_s']:.0f} s"})
    age = max(float(monitor.entries[monitor.index[n]].get("epoch_age_days") or 0.0) for n in (a, b))
    cons.append({"constraint": "orbit_data_fresh", "passed": age <= MAX_ELEMENT_AGE_D, "detail": f"oldest published elements are {age:.1f} days old (limit {MAX_ELEMENT_AGE_D:g})"})
    near = _others_after(monitor, f_rev, prim, lead_s, end, t0, (a, b))
    cons.append({"constraint": "no_new_close_approach", "passed": near is not None and not [e for e in near if e["new"]],
                 "detail": "not checked" if near is None else "; ".join(f"{e['name']} {e['miss_km']:.2f} km" for e in near if e["new"])
                 or f"no new approach under {SECONDARY_KM:g} km to {len(monitor.sets) - 2} other catalogued objects up to {end / 3600:.1f} h"})
    # Solver convergence alone accepts nothing: every check must pass.
    status = "INSUFFICIENT_INFORMATION" if not representative else "PASSED_CHECKS" if all(c["passed"] for c in cons) else "REJECTED"
    period = s1["period_s"] or 5700.0
    span = min(period, end)
    track = lambda f: [[round(float(c), 2) for c in f(span * i / 180)[0]] for i in range(181)]  # noqa: E731
    out = {"id": f"WI-{uuid.uuid4().hex[:6].upper()}", "primary": a, "secondary": b, "name_primary": ref["name_a"], "name_secondary": ref["name_b"],
           "reference_epoch_utc": t0.isoformat(), "status": status, "other_approaches": near,
           "burn_utc": (t0 + timedelta(seconds=lead_s)).isoformat(), "dv_rtn_m_s": dv, "dv_m_s": round(dvm, 4),
           "original": {"miss_km": round(orig["miss_km"], 3), "tca_utc": (t0 + timedelta(seconds=orig["tca_s"])).isoformat(),
                        "r_a_tca_km": list(orig["r_primary_km"]), "r_b_tca_km": list(orig["r_secondary_km"])},
           "revised": {"miss_km": round(res["miss_km"], 3), "tca_utc": (t0 + timedelta(seconds=res["tca_s"])).isoformat(),
                       "r_a_tca_km": list(res["r_primary_km"]), "r_b_tca_km": list(res["r_secondary_km"])} if status == "PASSED_CHECKS" else None,
           "rejected_result": None if status == "PASSED_CHECKS" else {"miss_km": round(res["miss_km"], 3)},
           "sgp4_reference": {"miss_km": ref["miss_km"], "tca_utc": ref["tca_utc"]}, "twin_vs_sgp4_km": round(gap, 3),
           "representative": representative, "trajectory_original": track(prim), "trajectory_revised": track(f_rev) if status == "PASSED_CHECKS" else [],
           "constraints": cons, "optimizer": {"success": bool(r.success), "message": str(r.message), "evaluations": len(cache)},
           "method": "SGP4 state -> Cowell DOP853 + J2 twin; SLSQP minimum |dv| for the separation target",
           "disclaimer": "HYPOTHETICAL branch from public catalogue estimates (no covariance, no Pc). Not an operational "
                         "manoeuvre recommendation; no real spacecraft is commanded.",
           "target_km": target, "seconds": round(time.perf_counter() - t_start, 2)}
    return out
