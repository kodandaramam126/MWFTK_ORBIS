"""Synthetic encounters with known answers. Nothing here is a real satellite or a real warning."""
from __future__ import annotations

import math

import numpy as np

from app.conjunction.covariance import rtn_axes
from app.orbital_physics.batch import advance, steps_for
from app.orbital_physics.twobody import MU_EARTH, circular_state
from app.response_feasibility.contracts import Encounter

LIMITS = {"miss_km": (0.0, 20.0), "crossing_deg": (5.0, 175.0), "hours_to_tca": (0.5, 72.0), "altitude_km": (350.0, 1500.0), "sigma_scale": (0.1, 10.0),
          "radius_m": (0.5, 100.0)}
SIGMA_A, SIGMA_B = (0.02, 0.10, 0.02), (0.04, 0.25, 0.04)  # km, one sigma, each object's radial / in-track / cross-track
RATE = 1e-5  # velocity sigma in km/s per km of position sigma: small, so that it does not matter during a fast encounter


def _cov(sig) -> list[list[float]]:
    s = np.array([*sig, *(np.array(sig) * RATE)])
    return np.diag(s * s).tolist()


def crossing_state(r, v, offset_rtn_km, crossing_deg: float):
    """A circular-speed object that passes the point r + offset, its path turned by crossing_deg from the primary's."""
    ax = rtn_axes(r, v)
    rs = np.asarray(r, float) + ax @ np.asarray(offset_rtn_km, float)
    th = math.radians(crossing_deg)
    u = ax @ np.array([0.0, math.cos(th), math.sin(th)])
    u -= (u @ rs) * rs / (rs @ rs)
    return rs, u / np.linalg.norm(u) * math.sqrt(MU_EARTH / np.linalg.norm(rs))


def synthetic(miss_km: float = 0.05, crossing_deg: float = 60.0, hours_to_tca: float = 24.0, altitude_km: float = 550.0, sigma_scale: float = 1.0,
              radius_m: float = 10.0, covariance: bool = True, population: int = 300, seed: int = 7, tca_utc: str = "2027-01-15T12:00:00+00:00") -> Encounter:
    given = dict(miss_km=miss_km, crossing_deg=crossing_deg, hours_to_tca=hours_to_tca, altitude_km=altitude_km, sigma_scale=sigma_scale, radius_m=radius_m)
    for k, v in given.items():
        lo, hi = LIMITS[k]
        if not (isinstance(v, (int, float)) and math.isfinite(v) and lo <= v <= hi):
            raise ValueError(f"{k} must be between {lo:g} and {hi:g}")
    r, v = circular_state(altitude_km, 53.0, 40.0, 75.0)
    # the offset is split between radial and across the relative velocity, so it is a true closest approach
    rs, vs = crossing_state(r, v, (miss_km, 0.0, 0.0), crossing_deg)
    mk = lambda n, i, a, b, s: {"name": n, "catalogue_id": i, "r_km": [float(c) for c in a], "v_km_s": [float(c) for c in b],  # noqa: E731
                                "covariance_rtn_km": _cov(np.array(s) * sigma_scale) if covariance else None, "frame": "J2000", "covariance_method": "synthetic"}
    return Encounter(source_id=f"SYN-{seed}-{miss_km:g}-{crossing_deg:g}-{hours_to_tca:g}", provenance="synthetic_scenario",
                     primary=mk("Your satellite (synthetic)", "SYN-A", r, v, SIGMA_A), secondary=mk("Debris object (synthetic)", "SYN-B", rs, vs, SIGMA_B), tca_utc=tca_utc,
                     seconds_to_tca=hours_to_tca * 3600, radius_km=radius_m / 1000, radius_source="synthetic scenario input",
                     notes=["A made-up encounter for studying responses. Not a real satellite, object or warning."],
                     other_objects=synthetic_population(population, seed, altitude_km) if population else None)


def synthetic_population(n: int, seed: int, altitude_km: float) -> dict:
    """Random circular orbits within 60 km of the primary's height, as states at TCA."""
    rng = np.random.default_rng(seed)
    s = [circular_state(float(altitude_km + rng.uniform(-60, 60)), float(rng.uniform(0, 100)), float(rng.uniform(0, 360)), float(rng.uniform(0, 360))) for _ in range(n)]
    return {"kind": "states_at_tca", "names": [f"Synthetic object {i + 1}" for i in range(n)], "states": np.array([[*r, *v] for r, v in s]),
            "description": f"{n} synthetic objects on random orbits near the same height"}


def plant(e: Encounter, path, t_s: float, offset_rtn_km, crossing_deg: float = 80.0, name: str = "Planted object (synthetic)") -> None:
    """Add an object that meets `path` (a function t -> state) at t_s with the given offset: a test with a known answer."""
    y = np.asarray(path(np.array([t_s])))[0]
    rs, vs = crossing_state(y[:3], y[3:6], offset_rtn_km, crossing_deg)
    s = advance(np.array([[*rs, *vs]]), -t_s, steps_for(t_s))[0]
    o = e.other_objects or {"kind": "states_at_tca", "names": [], "states": np.zeros((0, 6)), "description": "planted objects only"}
    e.other_objects = {**{k: v for k, v in o.items() if k != "_flown"}, "names": [*o["names"], name], "states": np.vstack((o["states"], s))}
