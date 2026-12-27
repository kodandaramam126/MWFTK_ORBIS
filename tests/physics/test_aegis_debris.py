"""Debris dynamics and decision studies against direct integration, closed forms and their own definitions."""
import math

import numpy as np
import pytest

from app.aegis import debris as d, decision, lab, physics as ph
from app.aegis.catalogue import SCENARIOS
from app.orbital_physics.twobody import MU_EARTH, R_EARTH, circular_state


# ---- break-up model
def test_fragment_numbers_follow_the_published_power_laws():
    assert d.fragment_count("collision", 0.1, 1000) == pytest.approx(0.1 * 1000 ** 0.75 * 0.1 ** -1.71)
    assert d.fragment_count("explosion", 0.1, 1000) == pytest.approx(6 * 0.1 ** -1.6)
    f = d.fragments("collision", 5000, 0.1, False, np.random.default_rng(2), 100000)
    n = len(f["size_m"])
    assert n == round(f["predicted"])
    for size in (0.15, 0.2, 0.3):  # the sample itself is distributed like that (cut at 1 m)
        want = n * (size ** -1.71 - 1) / (0.1 ** -1.71 - 1)
        assert np.sum(f["size_m"] >= size) == pytest.approx(want, abs=4 * math.sqrt(want))


def test_catastrophic_threshold():
    assert not d.collision_mass(1000, 0.7, 10)["catastrophic"] and d.collision_mass(1000, 0.9, 10)["catastrophic"]  # 40 J/g at 10 km/s is 0.8 kg per tonne
    assert d.collision_mass(1000, 0.5, 10)["mass_kg"] == pytest.approx(50)  # projectile mass x (km/s)^2


@pytest.mark.parametrize("rocket", [False, True])
def test_area_to_mass_coefficients_at_their_published_corners(rocket):
    x = np.array([-1.0, -0.5, 0.0])
    alpha, m1, s1, m2, s2 = d.area_to_mass_parameters(x, rocket)
    if rocket:
        assert alpha == pytest.approx(1 - 0.3571 * (x + 1.4), abs=1e-3) and m1 == pytest.approx([-0.45, -0.45, -0.9]) and s2 == pytest.approx([0.28, 0.28 - 0.1636 * 0.5, 0.28 - 0.1636], abs=1e-3)
        assert (s1 == 0.55).all() and (m2 == -0.9).all()
    else:
        assert alpha == pytest.approx(0.3 + 0.4 * (x + 1.2)) and m1 == pytest.approx(-0.6 - 0.318 * (x + 1.1), abs=1e-3) and s1 == pytest.approx([0.16, 0.26, 0.3])
        assert m2 == pytest.approx([-1.2, -1.2 - 1.333 * 0.2, -2.0], abs=1e-3) and s2 == pytest.approx([0.5, 0.5, 0.3])


def test_ejection_speeds_follow_the_area_to_mass_ratio():
    f = d.fragments("collision", 20000, 0.1, False, np.random.default_rng(5), 100000)
    resid = np.log10(np.linalg.norm(f["dv_m_s"], axis=1)) - (0.9 * np.log10(f["aom"]) + 2.9)
    assert np.median(resid) == pytest.approx(0, abs=0.03) and np.percentile(resid, 16) == pytest.approx(-0.4, abs=0.04)
    v = f["dv_m_s"] / np.linalg.norm(f["dv_m_s"], axis=1)[:, None]
    assert np.linalg.norm(v.mean(0)) < 0.03  # no preferred direction


# ---- many orbits at once
def test_elements_round_trip_and_j2_rates_match_direct_integration():
    r, v = circular_state(700, 65, 40, 100)
    v = tuple(1.02 * x for x in v)
    el = {k: float(x[0]) for k, x in d.elements(np.array([r]), np.array([v])).items()}
    days = 3 * 86400.0
    end = ph.propagate((r, v), 0, days, 0.0).at(days)
    got = d.elements(np.array([end[0]]), np.array([end[1]]))
    node, perigee, mean = d.j2_rates(el["a"], el["e"], el["i"])
    turn = lambda x: (x + math.pi) % (2 * math.pi) - math.pi  # noqa: E731
    assert turn(got["raan"][0] - el["raan"]) == pytest.approx(node * days, rel=0.01)
    assert turn(got["argp"][0] - el["argp"]) == pytest.approx(perigee * days, abs=0.02)


@pytest.mark.parametrize("perigee,apogee", [(350, 350), (300, 900)])
def test_averaged_drag_matches_direct_integration(perigee, apogee, monkeypatch):
    monkeypatch.setattr(ph, "J2", 0.0)  # short-period J2 terms would hide the comparison
    a = R_EARTH + (perigee + apogee) / 2
    r, v = circular_state(perigee, 50, 0, 0)
    v = tuple(x * math.sqrt(2 - (R_EARTH + perigee) / a) for x in v)
    span, aom = 3 * 86400.0, 0.02
    flown = ph.propagate((r, v), 0, span, aom).at(span)
    direct = d.elements(np.array([flown[0]]), np.array([flown[1]]))
    fast = d.evolve(d.elements(np.array([r]), np.array([v])), np.array([aom]), np.array([0, span]))
    assert fast["a"][1, 0] - a == pytest.approx(direct["a"][0] - a, rel=0.03)
    assert fast["e"][1, 0] == pytest.approx(direct["e"][0], abs=5e-4)


def test_a_cloud_spreads_into_a_ring_then_a_shell_and_low_debris_falls_first():
    p = dict(kind="collision", target_kg=900.0, projectile_kg=5.0, speed_km_s=10.0, min_size_m=0.1, rocket_body=False, altitude_km=790.0, inclination_deg=74.0, years=8.0, density_factor=1.0, watch_km=550.0, seed=3)
    high, low = d.breakup(p), d.breakup({**p, "altitude_km": 400.0})
    assert high["ring_s"] < 7 * 86400 < 180 * 86400 < high["shell_s"]  # days for the ring, years for the shell
    left = lambda x: x["stats"][-1]["in_orbit"] / x["event"]["simulated"]  # noqa: E731
    assert left(low) < 0.25 < 0.5 < left(high)
    n = [s["in_orbit"] for s in high["stats"]]
    assert n == sorted(n, reverse=True)


def test_reentry_time_scales_with_drag():
    r = d.reentry(450, 0.02)["curves"]
    assert r[0]["lifetime_days"] / r[1]["lifetime_days"] == pytest.approx(2, rel=0.02) and r[1]["lifetime_days"] / r[2]["lifetime_days"] == pytest.approx(3, rel=0.02)
    assert d.reentry(450, 0.04)["curves"][1]["lifetime_days"] == pytest.approx(r[1]["lifetime_days"] / 2, rel=0.02)
    assert all(a >= b for a, b in zip(r[1]["alt_km"], r[1]["alt_km"][1:]))


def test_cascade_without_collisions_is_simple_bookkeeping_and_more_objects_collide_more():
    p = dict(altitude_km=900.0, thickness_km=200.0, objects=100.0, fragments=0.0, mass_kg=1000.0, area_m2=0.1, launches=10.0, removed=5.0, years=50.0, density_factor=0.2)
    runs = {x["id"]: x["rows"] for x in d.cascade(p)["runs"]}
    assert runs["as_now"][-1][1] == pytest.approx(600, rel=0.02) and runs["remove"][-1][1] == pytest.approx(0, abs=1)
    a, b = (d.cascade({**p, "objects": n})["first_year_collisions"] for n in (1000.0, 2000.0))
    assert b == pytest.approx(4 * a)
    light, heavy = (d.cascade({**p, "mass_kg": m})["lethal_share"] for m in (100.0, 5000.0))
    assert 0 < heavy < light < 1  # a fragment that shatters a small satellite only dents a big one


# ---- when to act
BASE = dict(crossing_angle_deg=90.0, tracking=0.5, hard_body_m=5.0, threshold=1e-4, last_h=6.0, interruption_mm_s=5.0, seed=1)


def test_velocity_change_reaches_the_goal_exactly():
    t = decision.Timing(BASE)
    r, h = np.array([0.02]), np.array([0.1])
    for k, hours in enumerate(t.epochs):
        dv = t.dv(k, r, h)[0]
        shifted = h + 3 * dv / 1000 * hours * 3600 * t.cross
        assert dv > 0 and t.pc(k, r, shifted)[0] == pytest.approx(BASE["threshold"] * decision.GOAL, rel=1e-6)


def test_estimates_have_the_stated_error_at_every_epoch():
    t, n = decision.Timing(BASE), 100000
    est = t.estimates(np.zeros(n), np.zeros(n), np.random.default_rng(4))
    for (r, h), (a, b) in zip(est, t.s):
        assert r.std() == pytest.approx(a, rel=0.02) and h.std() == pytest.approx(b, rel=0.02)


def test_the_adaptive_rule_is_the_cheapest_and_all_rules_keep_the_guarantee():
    p = {**BASE, "alerts_per_year": 200.0, "altitude_km": 550.0, "mass_kg": 250.0, "propellant_kg": 5.0, "area_nominal_m2": 4.0, "density_factor": 1.0, "disposal_perigee_km": 300.0, "engine": "hall"}
    for interruption in (0.0, 5.0):
        r = decision.lifetime({**p, "interruption_mm_s": interruption})
        rows = {x["id"]: x for x in r["policies"]}
        never = rows.pop("never")
        cost = {k: x["dv_per_year_m_s"] / 2 + interruption / 1000 * x["manoeuvres_per_year"] for k, x in rows.items()}
        assert cost["adaptive"] <= 1.03 * min(cost.values())
        # hit chance of a blind encounter = hard-body disc over the alert box: checks the probabilities as a whole
        assert never["risk_per_year"] == pytest.approx(200 * math.pi * 0.005 ** 2 / (4 * 1 * 5), rel=0.1)
        assert all(x["risk_per_year"] < 0.1 * never["risk_per_year"] for x in rows.values())
        assert rows["48.0"]["unneeded_share"] > rows["12.0"]["unneeded_share"] > rows["last"]["unneeded_share"] == 0


def test_recovery_really_brings_the_spacecraft_back():
    r = lab.recover({**SCENARIOS["B"]["params"], "warning_h": 6.0, "mass_kg": 250.0}, "hall")
    stop, back = r["options"]
    assert abs(back["final_offset_m"]) < 0.01 * back["largest_offset_m"] and back["propellant_g"] == pytest.approx(3 * r["avoidance_g"], rel=1e-6)
    assert stop["propellant_g"] == pytest.approx(r["avoidance_g"], rel=1e-6) and abs(stop["final_offset_m"]) > 0.9 * stop["largest_offset_m"]
    assert max(stop["offset_m"][-20:]) - min(stop["offset_m"][-20:]) < 0.05 * stop["largest_offset_m"]  # it stopped drifting


def test_the_example_of_the_project_brief():
    """0.313 m/s on 250 kg: 5.3 g and 13 min with the Hall thruster (0.32 kWh), 36.3 g and 7.8 s with the chemical one."""
    for thrust, isp, grams, seconds in ((0.1, 1500, 5.3, 782), (10, 220, 36.3, 7.8)):
        need = 250 * (1 - math.exp(-0.313 / (isp * ph.G0)))
        assert need * 1000 == pytest.approx(grams, abs=0.05) and need / (thrust / (isp * ph.G0)) == pytest.approx(seconds, rel=0.01)
    assert 1470 * 782 / 3.6e6 == pytest.approx(0.32, abs=0.005)
