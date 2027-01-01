"""Collision probability: which method applies, and an honest refusal when none does.

METHOD 1, short encounter (Foster-Estes integral): the two paths are straight and the covariance constant while the objects are
    close, so the relative position uncertainty is projected on the plane across the relative velocity and integrated over the
    combined disc. Used only when the relative motion really is short (checked below).
METHOD 2, Monte Carlo from TCA: both 6-D states are sampled and flown with two-body + J2. Used for slow encounters. Reports the
    sample count and an exact 95 % interval, and says UNRESOLVED when there are too few hits to support a number.
Missing covariance, object size or an unsupported frame gives UNAVAILABLE. Miss distance alone never becomes a probability, and
the empirical region of app/live/uncertainty.py is not a covariance and must not be passed in.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.special import erfc
from scipy.stats import beta

from app.conjunction import covariance as cov
from app.orbital_physics.batch import advance
from app.orbital_physics.twobody import MU_EARTH

MAX_ANGLE_RAD = 0.05  # our limit: the objects may move through at most this orbital angle while they are close (about 47 s in LEO)
MIN_HITS = 10  # our limit: fewer Monte Carlo hits than this give only an upper bound
_X, _W = np.polynomial.legendre.leggauss(64)
SHORT = "2-D short encounter (Foster-Estes integral, 64-point Gauss-Legendre)"
MONTE = "Monte Carlo from TCA (6-D states, two-body + J2)"


def pc_short(d, w, c3, radius_km) -> np.ndarray:
    """Short-encounter probability for rows of relative position d, relative velocity w and position covariance(s) c3 (km)."""
    d, w, c3 = np.atleast_2d(np.asarray(d, float)), np.atleast_2d(np.asarray(w, float)), np.asarray(c3, float)
    c3 = np.broadcast_to(c3, (len(d), 3, 3))
    z = w / np.linalg.norm(w, axis=1, keepdims=True)
    ref = np.where(np.abs(z[:, :1]) < 0.9, [[1.0, 0, 0]], [[0, 1.0, 0]])
    x = np.cross(z, ref)
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    P = np.stack((x, np.cross(z, x)), axis=1)
    val, vec = np.linalg.eigh(P @ c3 @ P.transpose(0, 2, 1))
    m = np.abs(np.einsum("nji,nj->ni", vec, np.einsum("nij,nj->ni", P, d)))
    s = np.sqrt(np.maximum(val, 1e-18))  # eigenvalues ascending: s[:, 0] is the thin direction
    R = np.broadcast_to(np.asarray(radius_km, float), (len(d),))[:, None]
    # Outer integral along the wide axis (smooth there), inner one exactly with erfc, which keeps tiny tails accurate.
    # x = R sin(th) removes the square-root edge of the disc.
    th = _X[None, :] * math.pi / 2
    xs, half = R * np.sin(th), R * np.cos(th)
    q = np.sqrt(2) * s[:, :1]
    inner = 0.5 * (erfc((m[:, :1] - half) / q) - erfc((m[:, :1] + half) / q))
    dens = np.exp(-0.5 * ((xs - m[:, 1:]) / s[:, 1:]) ** 2) / (math.sqrt(2 * math.pi) * s[:, 1:])
    return np.clip(np.sum(_W * inner * dens * half, axis=1) * math.pi / 2, 0.0, 1.0)


def pc_monte_carlo(ya, yb, ca6, cb6, radius_km: float, samples: int = 20_000, seed: int = 2027, window_s: float | None = None) -> dict:
    """Sampled probability with an exact (Clopper-Pearson) 95 % interval."""
    ya, yb = np.asarray(ya, float), np.asarray(yb, float)
    d, w = yb[:3] - ya[:3], yb[3:] - ya[3:]
    speed = float(np.linalg.norm(w))
    spread = math.sqrt(float(np.trace(ca6[:3, :3] + cb6[:3, :3])))
    period = 2 * math.pi * math.sqrt(np.linalg.norm(ya[:3]) ** 3 / MU_EARTH)
    win = window_s or min(period / 2, max(20.0, 6 * spread / max(speed, 1e-9)))
    h, hits, left = 10.0, 0, samples
    rng = np.random.default_rng(seed)
    steps = max(2, math.ceil(2 * win / h))
    while left > 0:
        n = min(left, 20_000)
        left -= n
        a = advance(rng.multivariate_normal(ya, ca6, n, method="eigh"), -win, max(1, math.ceil(win / 60)))
        b = advance(rng.multivariate_normal(yb, cb6, n, method="eigh"), -win, max(1, math.ceil(win / 60)))
        dt = 2 * win / steps
        hit = np.zeros(n, bool)
        for _ in range(steps):  # closest approach inside each step, straight line first
            q, u = b[:, :3] - a[:, :3], b[:, 3:] - a[:, 3:]
            t = np.clip(-np.einsum("ij,ij->i", q, u) / np.maximum(np.einsum("ij,ij->i", u, u), 1e-18), 0, dt)
            near = np.where(np.linalg.norm(q + u * t[:, None], axis=1) < radius_km + 0.05)[0]
            if len(near):  # fly those to the approximate moment and measure again: a fast pair is tens of km apart at the step's start
                an, bn = advance(a[near], t[near], 1), advance(b[near], t[near], 1)
                q, u = bn[:, :3] - an[:, :3], bn[:, 3:] - an[:, 3:]
                t = -np.einsum("ij,ij->i", q, u) / np.maximum(np.einsum("ij,ij->i", u, u), 1e-18)
                hit[near] |= np.linalg.norm(q + u * np.clip(t, -1, 1)[:, None], axis=1) < radius_km
            a, b = advance(a, dt, 1), advance(b, dt, 1)
        hits += int(hit.sum())
    lo = 0.0 if hits == 0 else float(beta.ppf(0.025, hits, samples - hits + 1))
    hi = 1.0 if hits == samples else float(beta.ppf(0.975, hits + 1, samples - hits))
    return {"value": hits / samples if hits >= MIN_HITS else None, "hits": hits, "samples": samples, "seed": seed, "interval_95": [lo, hi],
            "window_s": [-win, win], "resolved": hits >= MIN_HITS}


def assess(a: dict, b: dict, radius_km: float | None, radius_source: str | None, samples: int = 20_000) -> dict:
    """a, b: {"r_km", "v_km_s", "covariance_rtn_km", "frame", "covariance_method"} at the same epoch (TCA)."""
    checks: list[dict] = []

    def add(name, ok, detail):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        return ok

    out = {"status": "UNAVAILABLE", "value": None, "method": None, "provenance": "independently_calculated", "checks": checks, "warnings": [],
           "assumptions": [], "hard_body_radius_km": radius_km, "hard_body_radius_source": radius_source}
    ca, cb = cov.check(a.get("covariance_rtn_km"), a.get("covariance_method")), cov.check(b.get("covariance_rtn_km"), b.get("covariance_method"))
    ok = True
    for name, c in (("object 1", ca), ("object 2", cb)):
        ok &= add(f"covariance, {name}", c["usable"], "; ".join(c["problems"]) or f"usable; condition number {c['condition_number']:.1e}")
        out["warnings"] += [f"{name}: {w}" for w in c["warnings"]]
    frames = {a.get("frame"), b.get("frame")}
    ok &= add("reference frame", len(frames) == 1 and frames <= {"GCRF", "EME2000", "J2000"},
              f"{', '.join(map(str, frames))}" + ("" if frames <= {"GCRF", "EME2000", "J2000"} else ": rotating or unknown frames are not supported"))
    ok &= add("object size", bool(radius_km and radius_km > 0 and radius_source),
              f"combined radius {radius_km * 1000:.1f} m ({radius_source})" if radius_km and radius_source else "the combined size and its source are not known")
    if not ok:
        out["reason"] = "Not enough information: " + "; ".join(dict.fromkeys(c["detail"] for c in checks if not c["passed"])) + "."
        return out
    ya, yb = np.array([*a["r_km"], *a["v_km_s"]], float), np.array([*b["r_km"], *b["v_km_s"]], float)
    Ca, Cb = cov.to_inertial(ca["matrix"], ya[:3], ya[3:]), cov.to_inertial(cb["matrix"], yb[:3], yb[3:])
    d, w = yb[:3] - ya[:3], yb[3:] - ya[3:]
    C = Ca[:3, :3] + Cb[:3, :3]
    speed = float(np.linalg.norm(w))
    z = w / max(speed, 1e-12)
    close_s = (10 * math.sqrt(float(z @ C @ z)) + 2 * radius_km + 2 * abs(float(d @ z))) / max(speed, 1e-9)
    rate = math.sqrt(MU_EARTH / np.linalg.norm(ya[:3]) ** 3)
    add("short encounter", close_s * rate <= MAX_ANGLE_RAD, f"relative speed {speed:.3f} km/s: close for about {close_s:.1f} s, {math.degrees(close_s * rate):.2f} deg of orbit "
        f"(limit {math.degrees(MAX_ANGLE_RAD):.1f} deg)")
    out["assumptions"] = ["Position errors are Gaussian", "The two objects' errors are independent (no cross-correlation was supplied)", "Both objects are spheres"]
    out["relative_speed_km_s"], out["miss_km"] = speed, float(np.linalg.norm(d))
    if checks[-1]["passed"]:
        scales = (0.25, 0.5, 1.0, 2.0, 4.0)
        v = [float(pc_short(d, w, C * k * k, radius_km)[0]) for k in scales]
        out.update(status="COMPUTED", value=v[2], method=SHORT, sensitivity={"sigma_scale": scales, "pc": v},
                   reason="The short-encounter conditions hold.")
        out["assumptions"].append("Straight relative motion and constant covariance during the encounter")
        if max(v) > 10 * max(v[2], 1e-30):
            out["warnings"].append("The probability rises more than ten times if the true uncertainty differs from the stated one by up to four times")
        return out
    if len(ca["matrix"]) < 6 or len(cb["matrix"]) < 6:
        out["reason"] = "The encounter is too slow for the 2-D method, and the Monte Carlo method needs full 6x6 covariances."
        return out
    mc = pc_monte_carlo(ya, yb, Ca, Cb, radius_km, samples)
    out.update(status="COMPUTED" if mc["resolved"] else "UNRESOLVED", value=mc["value"], method=MONTE, monte_carlo=mc,
               reason="Slow encounter: sampled instead." if mc["resolved"] else
               f"Slow encounter: only {mc['hits']} of {mc['samples']} samples hit, too few to state a probability (95 % upper bound {mc['interval_95'][1]:.1e}).")
    return out
