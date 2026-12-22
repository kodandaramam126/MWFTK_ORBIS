"""Sun, Moon and planet positions in ECI/heliocentric J2000 (ICRF-aligned) axes. Units: km or au. Input: UTC Julian date.

Built on the existing models in orbital_physics/earth.py, with one difference: the Almanac Moon there is referred to the
mean equinox of DATE, so it is precessed to J2000 here before being combined with satellite states (which are J2000).
Errors measured against JPL Horizons (DE441) at five epochs 2023-2030 (tests/physics/test_environment.py):
Sun < 0.005 deg, Moon < 0.21 deg and < 700 km, planets < 0.08 deg and < 0.13 % in distance.
TDB is taken as TT (difference < 2 ms). TT - UTC = 69.184 s, correct since 2017 until the next leap second.
"""
from __future__ import annotations

import math

import numpy as np

from app.orbital_physics.earth import _ELEMENTS, JD_J2000, _heliocentric_au, moon_eci_km
from app.orbital_physics.sgp4_prop import precession_mod_to_j2000

AU_KM = 149_597_870.7  # IAU 2012
TT_MINUS_UTC_D = 69.184 / 86400.0
OBLIQUITY = math.radians(23.43928)  # J2000, the value used by _heliocentric_au
VALID_JD = (2378497.0, 2470173.0)  # 1800-01-01 .. 2050-01-01, validity of the JPL approximate elements
PLANETS = tuple(_ELEMENTS)


def valid(jd: float) -> bool:
    return math.isfinite(jd) and VALID_JD[0] <= jd <= VALID_JD[1]


def heliocentric_au(body: str, jd_utc: float) -> np.ndarray:
    """Heliocentric position. "earth" is the Earth-Moon barycentre (within 4,700 km of the Earth's centre)."""
    return np.array(_heliocentric_au(body, jd_utc + TT_MINUS_UTC_D))


def sun_geocentric_km(jd_utc: float) -> np.ndarray:
    return -heliocentric_au("earth", jd_utc) * AU_KM


def moon_geocentric_km(jd_utc: float) -> np.ndarray:
    return np.array(precession_mod_to_j2000(jd_utc + TT_MINUS_UTC_D)) @ np.array(moon_eci_km(jd_utc))


def orbit_path_au(body: str, jd_utc: float, n: int = 256) -> np.ndarray:
    """The osculating ellipse of the approximate elements at this date, closed, equally spaced in eccentric anomaly."""
    t = (jd_utc + TT_MINUS_UTC_D - JD_J2000) / 36525.0
    a, e, inc, _, peri, node = (x + rate * t for x, rate in zip(*_ELEMENTS[body]))
    w, N, i = math.radians(peri - node), math.radians(node), math.radians(inc)
    E = np.linspace(0, 2 * math.pi, n + 1)
    xp, yp = a * (np.cos(E) - e), a * math.sqrt(1 - e * e) * np.sin(E)
    cw, sw, cn, sn, ci, si = math.cos(w), math.sin(w), math.cos(N), math.sin(N), math.cos(i), math.sin(i)
    x = (cw * cn - sw * sn * ci) * xp + (-sw * cn - cw * sn * ci) * yp
    y = (cw * sn + sw * cn * ci) * xp + (-sw * sn + cw * cn * ci) * yp
    z = sw * si * xp + cw * si * yp
    c, s = math.cos(OBLIQUITY), math.sin(OBLIQUITY)
    return np.stack([x, c * y - s * z, s * y + c * z], axis=1)


def orbital_elements(body: str, jd_utc: float) -> dict:
    t = (jd_utc + TT_MINUS_UTC_D - JD_J2000) / 36525.0
    a, e, inc = (x + r * t for x, r in list(zip(*_ELEMENTS[body]))[:3])
    return {"a_au": round(a, 6), "e": round(e, 6), "i_deg": round(abs(inc), 4), "period_days": round(365.25636 * a**1.5, 2)}


# IAU rotation models (NAIF pck00011.tpc, main terms): north pole right ascension and declination, prime meridian W at
# J2000 and its rate [deg, deg/day]. Small periodic terms (< 0.7 deg) are left out. Mars uses pck00010 (IAU 2009): the pck00011
# values are only valid together with a 1.6 deg periodic term. Jupiter: System III; Saturn: radio period.
ROTATION = {
    "sun": (286.13, 63.87, 84.176, 14.1844), "mercury": (281.0103, 61.4155, 329.5988, 6.1385108),
    "venus": (272.76, 67.16, 160.20, -1.4813688), "mars": (317.68143, 52.88650, 176.630, 350.89198226),
    "jupiter": (268.056595, 64.495303, 284.95, 870.5360000), "saturn": (40.589, 83.537, 38.90, 810.7939024),
    "uranus": (257.311, -15.175, 203.81, -501.1600928), "neptune": (299.36, 43.46, 249.978, 541.1397757),
}


def table(jd_utc: float, days: float, step: float) -> dict:
    """Positions at equal steps, for smooth display between them: heliocentric planets [au] and geocentric Moon [km], flat lists."""
    ts = [jd_utc + step * k for k in range(int(math.ceil(days / step)) + 1)]
    out = {b: np.round(np.array([heliocentric_au(b, t) for t in ts]), 9).ravel().tolist() for b in PLANETS}
    out["moon"] = np.round(np.array([moon_geocentric_km(t) for t in ts]), 3).ravel().tolist()
    return out
