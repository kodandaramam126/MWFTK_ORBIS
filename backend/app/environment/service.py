"""Assembles the environment state from the authoritative session time and object states. Never writes to the session."""
from __future__ import annotations

import time
from datetime import datetime, timezone

import numpy as np

from app.environment import ephemeris as eph
from app.environment import illumination as ill
from app.live.elements import jd_of
from app.orbital_physics.earth import jd_from_iso
from app.orbital_physics.sgp4_prop import precession_mod_to_j2000
from app.orbital_physics.twobody import propagate

PLANET_RADIUS_KM = {"mercury": 2439.7, "venus": 6051.8, "earth": 6371.0, "mars": 3389.5, "jupiter": 69911.0,
                    "saturn": 58232.0, "uranus": 25362.0, "neptune": 24622.0}  # IAU/JPL volumetric mean radii
MODELS = {
    "planets": "JPL approximate Keplerian elements (Standish), valid 1800-2050; approximate ephemeris, not DE440/DE441",
    "moon": "Astronomical Almanac low-precision Moon, precessed to J2000; approximate ephemeris",
    "eclipse": "Apparent solar and Earth discs (Montenbruck & Gill 3.4.2); spherical Earth, no atmosphere",
    "irradiance": "1360.8 W/m2 at 1 au (Kopp & Lean 2011) scaled by distance squared; reference value, not measured",
}
UNAVAILABLE = {
    "atmospheric_density": "no NRLMSIS model or verified space-weather input is installed",
    "space_weather": "no space-weather source is configured",
}


class Unavailable(Exception):
    pass


def session_jd(session) -> tuple[float, str]:
    """UTC Julian date of the clock the session is actually running on, and which clock that is."""
    if session.operating_mode == "live_monitoring":
        return time.time() / 86400.0 + 2440587.5, "live_utc"
    if session.scenario is None:
        raise Unavailable("no scenario is loaded")
    return jd_from_iso(session.scenario.epoch_utc, session.clock.sim_time), "simulation_clock"


def _iso(jd: float) -> str:
    return datetime.fromtimestamp((jd - 2440587.5) * 86400.0, timezone.utc).isoformat(timespec="milliseconds")


def astronomy(jd: float) -> dict:
    if not eph.valid(jd):
        raise Unavailable("the date is outside 1800-2050, the validity of the ephemeris model")
    sun, moon = eph.sun_geocentric_km(jd), eph.moon_geocentric_km(jd)
    ds, dm = float(np.linalg.norm(sun)), float(np.linalg.norm(moon))
    elong = float(np.degrees(np.arctan2(np.linalg.norm(np.cross(sun, moon)), sun @ moon)))
    planets = {}
    for b in eph.PLANETS:
        p = eph.heliocentric_au(b, jd)
        planets[b] = {"r_au": [round(float(c), 7) for c in p], "sun_distance_au": round(float(np.linalg.norm(p)), 6),
                      "radius_km": PLANET_RADIUS_KM[b], **eph.orbital_elements(b, jd)}
    return {
        "utc": _iso(jd), "frame": "heliocentric / geocentric, J2000 (ICRF-aligned) equatorial axes",
        "sun_eci_km": [round(float(c), 1) for c in sun], "earth_sun_km": round(ds, 1), "earth_sun_au": round(ds / eph.AU_KM, 6),
        "moon_eci_km": [round(float(c), 1) for c in moon], "earth_moon_km": round(dm, 1),
        "sun_earth_moon_deg": round(elong, 2), "moon_illuminated_fraction": round((1 - float(np.cos(np.radians(elong)))) / 2, 4),
        "irradiance_w_m2": round(ill.irradiance_w_m2(ds), 1), "shadow_km": {k: round(v) for k, v in ill.shadow_lengths_km(ds).items()},
        "planets": planets, "provenance": "approximate_ephemeris", "models": MODELS, "unavailable": UNAVAILABLE,
    }


def orbits(jd: float) -> dict:
    if not eph.valid(jd):
        raise Unavailable("the date is outside 1800-2050, the validity of the ephemeris model")
    return {b: np.round(eph.orbit_path_au(b, jd), 5).tolist() for b in eph.PLANETS}


def ephemeris_table(jd: float, offset_days: float, days: float, step_days: float) -> dict:
    """Positions over a span, for the solar-system views. The client only interpolates between them."""
    a, b = jd + offset_days, jd + offset_days + days
    if not (eph.valid(a) and eph.valid(b + step_days)):
        raise Unavailable("the span is outside 1800-2050, the validity of the ephemeris model")
    if days / step_days > 1000:
        raise ValueError("at most 1000 steps")
    return {"start_unix": (a - 2440587.5) * 86400.0, "step_s": step_days * 86400.0, "bodies": eph.table(a, days, step_days),
            "rotation": {k: dict(zip(("ra_deg", "dec_deg", "w0_deg", "rate_deg_day"), v)) for k, v in eph.ROTATION.items()},
            "model": MODELS["planets"]}


def moon_path_km(jd: float, n: int = 128) -> list:
    """Geocentric Moon positions over one sidereal month centred on now (not exactly closed: the real orbit precesses)."""
    return [[round(float(c)) for c in eph.moon_geocentric_km(jd + 27.3217 * (k / n - 0.5))] for k in range(n + 1)]


def _summary(r0, path, jd: float, hours: float) -> dict:
    """path(times [s]) -> geocentric J2000 positions [km]. The Sun is interpolated linearly over the window (< 0.01 deg)."""
    s0, s1 = eph.sun_geocentric_km(jd), eph.sun_geocentric_km(jd + hours / 24)
    span = hours * 3600.0

    def frac(t):
        w = (np.asarray(t, float) / span)[:, None]
        return ill.visible_fraction(path(t), s0 * (1 - w) + s1 * w)

    now = float(ill.visible_fraction(r0, s0)[0])
    if not np.isfinite(now):
        raise Unavailable("the object has no valid position above the Earth's surface")
    base = ill.irradiance_w_m2(float(np.linalg.norm(s0 - np.asarray(r0, float))))
    keys = ("penumbra_entry", "umbra_entry", "umbra_exit", "penumbra_exit")
    ev = [{**{k: None if i[k + "_s"] is None else _iso(jd + i[k + "_s"] / 86400) for k in keys}, "reaches_umbra": i["reaches_umbra"]}
          for i in ill.intervals(frac, span)]
    return {"utc": _iso(jd), "state": ill.state_name(now), "visible_sun_fraction": round(now, 4),
            "irradiance_unshadowed_w_m2": round(base, 1), "irradiance_w_m2": round(base * now, 1),
            "window_hours": hours, "eclipses": ev, "models": {k: MODELS[k] for k in ("eclipse", "irradiance")}}


def live_illumination(monitor, norad_id: int, hours: float) -> dict:
    i = monitor.index.get(norad_id) if monitor is not None else None
    if i is None:
        raise KeyError(norad_id)
    sat, t0 = monitor.sets[i].satrec, datetime.now(timezone.utc)
    jd, fr = jd_of(t0)
    m = np.array(precession_mod_to_j2000(jd + fr + eph.TT_MINUS_UTC_D))

    def path(t):
        f = fr + np.asarray(t, float) / 86400.0
        e, r, _ = sat.sgp4_array(np.full(f.shape, jd), f)
        r = np.where((e == 0)[:, None], r, np.nan)
        return r @ m.T

    out = _summary(path(np.array([0.0]))[0], path, jd + fr, hours)
    e = monitor.entries[i]
    return {"norad_id": norad_id, "name": e["name"], "provenance": "propagated_estimate", "orbit_model": "SGP4 from published elements",
            "element_set_version": e["element_set"]["version"], "epoch_age_days": e["epoch_age_days"], "freshness": e["freshness"], **out}


def practice_illumination(session, object_id: str, hours: float) -> dict:
    o = session.objects.get(object_id)
    if o is None:
        raise KeyError(object_id)
    jd, _ = session_jd(session)
    r, v = tuple(o.r), tuple(o.v)
    out = _summary(r, lambda t: np.array([propagate(r, v, float(x))[0] for x in np.atleast_1d(t)]), jd, hours)
    return {"object_id": object_id, "name": o.name, "provenance": "hypothetical_simulation", "orbit_model": "two-body", **out}
