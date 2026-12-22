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
