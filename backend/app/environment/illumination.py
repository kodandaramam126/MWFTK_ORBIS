"""Sunlight at a point near Earth: eclipse state from the apparent discs of the Sun and Earth, and solar irradiance.

Geometry (Montenbruck & Gill, Satellite Orbits, sec. 3.4.2): seen from the satellite, a = angular radius of the Sun,
b = angular radius of the Earth, c = angle between their centres.
    c >= a + b   full sunlight
    c <= b - a   umbra
    otherwise    penumbra; the visible fraction is 1 - (overlap area of two discs) / (pi a^2)
Assumptions: spherical Earth of equatorial radius (no oblateness), no atmospheric refraction or absorption, uniform solar
disc. These shift eclipse times by a few seconds in LEO. Nothing here reads the rendered scene.
"""
from __future__ import annotations

import numpy as np

R_EARTH_KM = 6378.137
R_SUN_KM = 695_700.0  # IAU 2015 nominal solar radius
S0_W_M2 = 1360.8  # total solar irradiance at 1 au, solar minimum: Kopp & Lean (2011), GRL 38, L01706
AU_KM = 149_597_870.7


def visible_fraction(r_sat, r_sun) -> np.ndarray:
    """Fraction of the solar disc visible from geocentric position(s) r_sat [km]; NaN at or below the Earth's surface."""
    r, s = np.atleast_2d(np.asarray(r_sat, float)), np.atleast_2d(np.asarray(r_sun, float))
    d = s - r
    rn, dn = np.linalg.norm(r, axis=1), np.linalg.norm(d, axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        a, b = np.arcsin(R_SUN_KM / dn), np.arcsin(np.minimum(1.0, R_EARTH_KM / rn))
        # atan2 form: accurate for small angles, unlike acos
        c = np.arctan2(np.linalg.norm(np.cross(-r, d), axis=1), np.einsum("ij,ij->i", -r, d))
        x = (c * c + a * a - b * b) / (2 * c)
        y = np.sqrt(np.maximum(0.0, a * a - x * x))
        area = a * a * np.arccos(np.clip(x / a, -1, 1)) + b * b * np.arccos(np.clip((c - x) / b, -1, 1)) - c * y
        f = 1 - area / (np.pi * a * a)
        f = np.where(c >= a + b, 1.0, np.where(c <= b - a, 0.0, np.where(c <= a - b, 1 - (b / a) ** 2, f)))
    return np.where(np.isfinite(rn) & (rn > R_EARTH_KM), np.clip(f, 0.0, 1.0), np.nan)


def state_name(fraction: float) -> str:
    if not np.isfinite(fraction):
        return "unavailable"
    return "sunlight" if fraction >= 1 else "umbra" if fraction <= 0 else "penumbra"


def irradiance_w_m2(distance_km: float) -> float:
    """Inverse-square solar irradiance. An approximate reference value, not a measurement."""
    return S0_W_M2 * (AU_KM / distance_km) ** 2


def shadow_lengths_km(sun_distance_km: float) -> dict:
    """Earth's umbra apex distance, and the apex of the penumbra cone on the sunward side."""
    return {"umbra": R_EARTH_KM * sun_distance_km / (R_SUN_KM - R_EARTH_KM),
            "penumbra_apex": R_EARTH_KM * sun_distance_km / (R_SUN_KM + R_EARTH_KM)}


def intervals(fraction_at, seconds: float, step: float = 30.0) -> list[dict]:
    """Shadow passages in [0, seconds]. fraction_at(times) -> visible fraction for an array of times [s].

    Each has penumbra entry/exit and, if reached, umbra entry/exit, refined by bisection to 0.05 s. None marks an event
    outside the window. A passage shorter than `step` can be missed (grazing penumbra only)."""
    t = np.arange(0.0, seconds + step, step)
    f = fraction_at(t)

    def refine(lo, hi, dark):  # dark(f) differs between lo and hi
        dlo = dark(fraction_at(np.array([lo]))[0])
        while hi - lo > 0.05:
            mid = (lo + hi) / 2
            if dark(fraction_at(np.array([mid]))[0]) == dlo:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2

    shaded, out, k = f < 1, [], 0
    while k < len(t):
        if not shaded[k]:
            k += 1
            continue
        j = k
        while j + 1 < len(t) and shaded[j + 1]:
            j += 1
        def lit(v): return v >= 1
        def umb(v): return v <= 0
        start = refine(t[k - 1], t[k], lit) if k else None
        end = refine(t[j], t[j + 1], lit) if j + 1 < len(t) else None
        full = [i for i in range(k, j + 1) if f[i] <= 0]
        u0 = refine(t[full[0] - 1], t[full[0]], umb) if full and full[0] else None
        u1 = refine(t[full[-1]], t[full[-1] + 1], umb) if full and full[-1] + 1 < len(t) else None
        out.append({"penumbra_entry_s": start, "umbra_entry_s": u0, "umbra_exit_s": u1, "penumbra_exit_s": end,
                    "reaches_umbra": bool(full)})
        k = j + 1
    return out
