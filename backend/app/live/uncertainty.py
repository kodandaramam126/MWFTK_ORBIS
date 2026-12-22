"""How far a catalogued object may be from its predicted position, and why.

Public orbital elements carry no uncertainty. This estimate is EMPIRICAL: element sets published around 2026-12-20 were
propagated to the epoch of the sets published two days later and compared (scripts/calibrate-uncertainty.py, 1,425 objects,
gaps mostly 0.5 to 5 days). Each half-width below is meant to contain 95 % of those differences; on the half of the objects not
used for fitting it contained 95.3 % along the path, 95.0 % in height and 96.3 % sideways (403 low-orbit objects).

    t = age of the elements at the target time [days];  D = drag displacement [km] = MEAN_MOTION_DOT * t^2 * 2 pi a
    low orbit:   along = sqrt(0.453^2 + (0.523 t)^2 + (0.446 D)^2),  height = sqrt(0.020^2 + (0.118 t)^2),
                 sideways = sqrt(0.037^2 + (0.161 t)^2)
Limits: it is the difference between two published orbits, so errors common to both are not included; it comes from one
two-day period of solar activity; manoeuvres are only covered statistically. It is NOT a covariance and gives no
collision probability.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import numpy as np

from app.live.elements import jd_of
from app.orbital_physics.sgp4_prop import precession_mod_to_j2000

MU_WGS72 = 398600.8
MAX_AGE_DAYS = 9.0  # too few longer gaps in the calibration data
# (constant, per day, fraction of the drag displacement) for each direction, 95 %
LOW = {"along": (0.453, 0.523, 0.446), "height": (0.020, 0.118, 0.0), "sideways": (0.037, 0.161, 0.0)}
HIGH = {"along": (12.7, 10.7, 0.0), "height": (0.545, 0.903, 0.0), "sideways": (0.1, 7.6, 0.0)}  # GPS and GEO: mostly manoeuvres


def half_widths_km(age_days: float, drag_km: float, low_orbit: bool) -> dict[str, float]:
    return {k: math.sqrt(a * a + (b * age_days) ** 2 + (c * drag_km) ** 2) for k, (a, b, c) in (LOW if low_orbit else HIGH).items()}


def region(monitor, norad_id: int, hours: float, now: datetime | None = None) -> dict:
    """Raises KeyError for an unknown object and ValueError when no honest estimate is possible."""
    i = monitor.index[norad_id]
    s, now = monitor.sets[i], now or datetime.now(timezone.utc)
    target = now + timedelta(hours=hours)
    age = (target - s.epoch_utc).total_seconds() / 86400
    if age > MAX_AGE_DAYS:
        raise ValueError(f"the elements would be {age:.1f} days old; the estimate is only measured up to {MAX_AGE_DAYS:g} days")
    jd, fr = jd_of(target)
    err, r, v = s.satrec.sgp4(jd, fr)
    if err:
        raise ValueError("SGP4 has no state for this time (the object may have re-entered)")
    n = s.mean_motion_rev_day
    a_km = (MU_WGS72 / (n * 2 * math.pi / 86400) ** 2) ** (1 / 3)
    rate = s.satrec.ndot * 1440.0**2 / (2 * math.pi)  # the published field: half the mean-motion rate [rev/day^2]
    low = n > 11
    drag = abs(rate) * age**2 * 2 * math.pi * a_km if low else 0.0
    w = half_widths_km(max(age, 0.0), drag, low)
    speed = math.dist(v, (0, 0, 0))
    m = np.array(precession_mod_to_j2000(jd + fr + 69.184 / 86400))
    e = monitor.entries[i]
    return {
        "norad_id": norad_id, "name": e["name"], "class": e["class"], "hours": hours, "utc": target.isoformat(), "unix": target.timestamp(),
        "r_km": [round(float(c), 3) for c in m @ np.array(r)], "v_km_s": [round(float(c), 6) for c in m @ np.array(v)],
        "half_width_km": {k: round(x, 3) for k, x in w.items()}, "timing_s": round(w["along"] / speed, 2), "confidence": 0.95,
        "age_days": round(age, 2), "low_orbit": low,
        "height_change_m_per_day": round(-4000 / 3 * a_km * rate / n, 1) if low else None,  # da/dt = -(2/3)(a/n)(dn/dt), dn/dt = 2 rate
        "drag_share": round((0.446 * drag / w["along"]) ** 2, 3) if low else 0.0,
        "perigee_km": round(s.satrec.altp * 6378.135), "provenance": "empirical_estimate",
        "basis": "95 % of differences between orbits published about two days apart, December 2026. Not a covariance; no collision probability.",
    }
