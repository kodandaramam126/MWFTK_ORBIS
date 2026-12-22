"""Environment service against independent references: JPL Horizons vectors, analytic eclipse geometry."""
import json
import math
from pathlib import Path

import numpy as np
import pytest

from app.environment import ephemeris as eph
from app.environment import illumination as ill
from app.orbital_physics.earth import sun_unit_eci

H = json.loads((Path(__file__).parent / "data" / "horizons_de441.json").read_text())  # geometric, ICRF, km, TDB
UTC = [t - eph.TT_MINUS_UTC_D for t in H["jd_tdb"]]
AU = eph.AU_KM


def angle(a, b):
    return math.degrees(math.atan2(np.linalg.norm(np.cross(a, b)), np.dot(a, b)))


@pytest.mark.parametrize("i", range(len(UTC)))
def test_sun_and_moon_match_horizons(i):
    s, m = eph.sun_geocentric_km(UTC[i]), eph.moon_geocentric_km(UTC[i])
    assert angle(s, H["sun_geo"][i]) < 0.005
    assert np.linalg.norm(s) == pytest.approx(np.linalg.norm(H["sun_geo"][i]), rel=1e-4)
    assert angle(m, H["moon_geo"][i]) < 0.21
    assert abs(np.linalg.norm(m) - np.linalg.norm(H["moon_geo"][i])) < 700


@pytest.mark.parametrize("body", eph.PLANETS)
def test_heliocentric_planets_match_horizons(body):
    for jd, ref in zip(UTC, H[body]):
        p = eph.heliocentric_au(body, jd) * AU
        assert angle(p, ref) < 0.08
        assert np.linalg.norm(p) == pytest.approx(np.linalg.norm(ref), rel=0.0013)


def test_existing_sun_vector_is_of_date_not_j2000():
    """Documents why this service does not reuse sun_unit_eci: it is ~0.37 deg from the J2000 Sun in 2026."""
    assert 0.3 < angle(sun_unit_eci(UTC[1]), H["sun_geo"][1]) < 0.45


@pytest.mark.parametrize("body", eph.PLANETS)
def test_orbit_path_is_closed_and_passes_through_the_planet(body):
    path, p = eph.orbit_path_au(body, UTC[1], 2048), eph.heliocentric_au(body, UTC[1])
    assert np.allclose(path[0], path[-1])
    assert np.min(np.linalg.norm(path - p, axis=1)) < 0.004 * np.linalg.norm(p)


SUN = np.array([AU, 0.0, 0.0])


@pytest.mark.parametrize("r,expected", [
    ((7000, 0, 0), 1.0), ((0, 7000, 0), 1.0), ((-7000, 0, 0), 0.0), ((-42164, 0, 0), 0.0), ((-7000, 6500, 0), 1.0)])
def test_sunlight_and_umbra(r, expected):
    assert ill.visible_fraction(r, SUN)[0] == expected


def test_penumbra_is_half_when_the_limb_bisects_the_sun():
    d = 7000.0
    y = ill.R_EARTH_KM  # on this line the Earth's limb passes (to first order) through the Sun's centre
    b = math.asin(ill.R_EARTH_KM / math.hypot(d, y))
    r = math.hypot(d, y) * np.array([-math.cos(b), math.sin(b), 0])
    f = ill.visible_fraction(r, SUN)[0]
    assert 0.49 < f < 0.51


def test_overlap_formula_matches_monte_carlo():
    rng = np.random.default_rng(1)
    a = math.asin(ill.R_SUN_KM / AU)
    for k in (-0.6, 0.0, 0.7):
        rn = 42164.0
        b = math.asin(ill.R_EARTH_KM / rn)
        c = b + k * a
        r = rn * np.array([-math.cos(c), math.sin(c), 0])
        d = SUN - r
        aa, cc = math.asin(ill.R_SUN_KM / np.linalg.norm(d)), angle(-r, d) * math.pi / 180
        p = rng.uniform(-aa, aa, (400_000, 2))
        p = p[np.hypot(*p.T) <= aa]
        assert ill.visible_fraction(r, SUN)[0] == pytest.approx(np.mean(np.hypot(p[:, 0] - cc, p[:, 1]) > b), abs=0.004)


def test_annular_and_invalid_positions():
    assert 0 < ill.visible_fraction((-1.6e6, 0, 0), SUN)[0] < 1  # beyond the umbra apex: the Earth no longer covers the Sun
    assert np.isnan(ill.visible_fraction((-6000, 0, 0), SUN)[0]) and np.isnan(ill.visible_fraction((np.nan, 0, 0), SUN)[0])


def test_umbra_length():
    assert ill.shadow_lengths_km(AU)["umbra"] == pytest.approx(1.3843e6, rel=1e-3)


@pytest.mark.parametrize("radius,beta_deg", [(6778.137, 0), (6778.137, 45), (26560.0, 5), (42164.0, 0)])
def test_eclipse_duration_matches_circular_orbit_theory(radius, beta_deg):
    """Mid-penumbra to mid-penumbra equals the cylindrical-shadow arc: cos(half angle) = sqrt(1-(R/r)^2)/cos(beta)."""
    n, beta = math.sqrt(398600.4418 / radius**3), math.radians(beta_deg)
    period = 2 * math.pi / n

    def frac(t):
        th = n * np.asarray(t)
        r = radius * np.stack([np.cos(th) * math.cos(beta), np.sin(th), np.cos(th) * math.sin(beta)], axis=1)
        return ill.visible_fraction(r, SUN)

    ev = ill.intervals(frac, period)
    assert len(ev) == 1 and ev[0]["reaches_umbra"]
    e = ev[0]
    assert e["penumbra_entry_s"] < e["umbra_entry_s"] < e["umbra_exit_s"] < e["penumbra_exit_s"]
    got = (e["penumbra_exit_s"] + e["umbra_exit_s"] - e["penumbra_entry_s"] - e["umbra_entry_s"]) / 2
    want = period / math.pi * math.acos(math.sqrt(1 - (ill.R_EARTH_KM / radius) ** 2) / math.cos(beta))
    assert got == pytest.approx(want, rel=0.003)


def test_window_edges_are_open_and_high_beta_has_no_eclipse():
    ev = ill.intervals(lambda t: np.zeros(len(t)), 600)
    assert ev == [{"penumbra_entry_s": None, "umbra_entry_s": None, "umbra_exit_s": None, "penumbra_exit_s": None, "reaches_umbra": True}]
    assert ill.intervals(lambda t: np.ones(len(t)), 600) == []


def test_irradiance_inverse_square():
    assert ill.irradiance_w_m2(AU) == pytest.approx(1360.8)
    assert ill.irradiance_w_m2(2 * AU) == pytest.approx(340.2)
