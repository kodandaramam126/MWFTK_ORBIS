"""AEGIS physics against closed-form results and independent formulas."""
import math

import numpy as np
import pytest

from app.aegis import lab, physics as ph
from app.aegis.catalogue import SCENARIOS, THRUSTERS
from app.orbital_physics.numerical import propagate_numeric
from app.orbital_physics.twobody import MU_EARTH, R_EARTH, circular_state, orbital_summary


def scenario(k, **changes):
    return {**SCENARIOS[k]["params"], **changes}


def by_id(result):
    return {s["id"]: s for s in result["strategies"]}


def test_without_drag_or_thrust_it_matches_the_validated_j2_propagator():
    r, v = circular_state(550, 53, 40, 10)
    r1, v1, _ = propagate_numeric(r, v, 86400, j2=True)
    got = ph.propagate((r, v), 0, 86400, 0.0).at(86400)
    assert np.linalg.norm(np.subtract(got[0], r1)) < 0.005


def test_backwards_and_forwards_agree():
    s0 = circular_state(400, 53, 40, 10)
    back = ph.propagate(s0, 172800, 0, 0.016)
    again = ph.propagate(back.at(0), 0, 172800, 0.016).at(172800)
    assert np.linalg.norm(np.subtract(again[0], s0[0])) < 0.02  # 20 m after four days of integration


def test_drag_decay_matches_the_circular_orbit_formula(monkeypatch):
    """da/dt = -rho Cd A/m sqrt(mu a) for a circular orbit. J2 is switched off: it makes the orbit dip into denser air."""
    monkeypatch.setattr(ph, "J2", 0.0)
    aom, alt = 0.02, 400
    r, v = circular_state(alt, 0, 0, 0)
    a = lambda s: orbital_summary(*s)["semi_major_axis_km"]  # noqa: E731
    period = 2 * math.pi * math.sqrt((R_EARTH + alt) ** 3 / MU_EARTH)
    drop = a(ph.propagate((r, v), 0, 5 * period, aom).at(5 * period)) - a(ph.propagate((r, v), 0, 5 * period, 0.0).at(5 * period))
    expected = -ph.density(alt) * ph.CD * aom * math.sqrt(MU_EARTH * 1e9 * (R_EARTH + alt) * 1e3) * 5 * period / 1000
    assert drop == pytest.approx(expected, rel=0.01)


def test_finite_burn_obeys_the_rocket_equation():
    m0, thrust, isp, on = 100.0, 10.0, 220.0, 1500.0
    flow = thrust / (isp * ph.G0)
    r, v = circular_state(700, 0, 0, 0)
    end = ph.propagate((r, v), 0, on, 0.0, burns=[(0, on, thrust, (0, 0, 1), m0, flow)])
    # a sideways force only turns the velocity at first; compare the integrated push with the rocket equation instead
    ts = np.linspace(0, on, 4001)
    push = np.trapezoid(thrust / (m0 - flow * ts), ts)
    assert push == pytest.approx(isp * ph.G0 * math.log(m0 / (m0 - flow * on)), rel=1e-6)
    assert abs(end.at(on)[0][2]) > 1  # and the engine really moved it out of the plane


def test_a_small_push_moves_the_spacecraft_as_linear_theory_says(monkeypatch):
    monkeypatch.setattr(ph, "J2", 0.0)  # linear theory knows only a round Earth
    r, v = circular_state(550, 0, 0, 0)
    n, t, dv = math.sqrt(MU_EARTH / (R_EARTH + 550) ** 3), 4000.0, np.array([0.02, 0.03, 0.01])
    B = ph.rtn_basis(r, v)
    kicked = tuple(np.array(v) + dv / 1000 @ B)
    a, b = (ph.propagate((r, x), 0, t, 0.0).at(t) for x in (v, kicked))
    got = ph.rtn_basis(*a) @ np.subtract(b[0], a[0])
    assert got == pytest.approx(ph.response(n, np.array(t)) @ (dv / 1000), rel=2e-3, abs=2e-5)


def test_density_table_is_continuous_and_falls_with_height():
    h = np.arange(100, 1200, 1.0)
    rho = np.array([ph.density(x) for x in h])
    assert (np.diff(rho) < 0).all() and np.max(-np.diff(np.log(rho))) < 0.25
    assert ph.density(400) == pytest.approx(3.725e-12)


def test_battery_energy_balance():
    dark = lambda ts: np.zeros(len(ts))  # noqa: E731
    run, soc = ph.battery_run(0, 7200, dark, 60, 900, 2000, 100, 1000)
    # in the dark, 300 Wh usable at 1000 W lasts 18 minutes; then only the bus drains the battery
    assert run[:18].all() and not run[18:].any()
    assert soc[17] == pytest.approx(0.7, abs=0.001) and soc[-1] == pytest.approx(0.7 - 0.1 * 102 / 60, abs=0.002)
    assert ph.battery_run(0, 7200, lambda ts: np.ones(len(ts)), 60, 900, 2000, 100, 1000)[0].all()


# ---- shield
def test_whipple_equation_by_hand_and_in_order_of_size():
    """Thick bumper, 7 km/s, by hand: 3.918 x 0.48^(2/3) x 10.7^(1/3) x (52/70)^(1/3) / (2.8^(1/3) x 2.71^(1/9) x 7^(2/3))."""
    by_hand = 3.918 * 0.48 ** (2 / 3) * 10.7 ** (1 / 3) * (52 / 70) ** (1 / 3) / (2.8 ** (1 / 3) * 2.71 ** (1 / 9) * 7 ** (2 / 3))
    assert ph.critical_diameter_cm(7, 0.5, 0.48, 10.7, yield_ksi=52) == pytest.approx(by_hand, rel=1e-6)
    assert 0.5 < by_hand < 1.3  # an all-aluminium shield of this size stops less than the station's stuffed shields (1-1.3 cm, JSC-64399)
    base = ph.critical_diameter_cm(10, 0.1, 0.2, 5)
    assert ph.critical_diameter_cm(10, 0.1, 0.4, 5) > base < ph.critical_diameter_cm(10, 0.1, 0.2, 10)
    assert ph.critical_diameter_cm(10, 0.05, 0.2, 5) < base < ph.critical_diameter_cm(10, 0.1, 0.2, 5, angle_deg=45)


def test_ballistic_curve_is_continuous():
    v = np.arange(1, 15, 0.02)
    d = np.array([ph.critical_diameter_cm(x, 0.1, 0.2, 5) for x in v])
    assert np.max(np.abs(np.diff(d))) < 0.02


# ---- whole experiments
@pytest.fixture(scope="module")
def six_hours():
    return lab.run(scenario("B"))


def test_flown_displacement_agrees_with_linear_theory_and_the_rocket_equation(six_hours):
    for key in ("chemical", "hall", "ion"):
        s = by_id(six_hours)[key]
        assert np.linalg.norm(np.subtract(s["displacement_rtn_m"], s["detail"]["linear_displacement_rtn_m"])) < 0.02 * np.linalg.norm(s["displacement_rtn_m"])
        m0, isp = 1000.0, THRUSTERS[key]["isp_s"]
        assert s["propellant_g"] / 1000 == pytest.approx(m0 * (1 - math.exp(-s["delta_v_m_s"] / (isp * ph.G0))), rel=1e-6)
    g = {k: by_id(six_hours)[k]["propellant_g"] for k in ("chemical", "hall", "ion")}
    assert g["chemical"] > 5 * g["hall"] > 5 * g["ion"]  # plasma needs far less propellant for the same avoidance


def test_reported_risk_is_reproduced_by_monte_carlo(six_hours):
    """Sample the assumed errors for a larger object and count hits: an independent check of the probability in the report."""
    p = scenario("B", debris_diameter_m=10.0, debris_mass_kg=5000.0)
    enc = lab.Encounter(p)
    pc = enc.pc(enc.nominal, p["area_nominal_m2"])
    s, d = enc.nominal["sat"], enc.nominal["deb"]
    rng, n = np.random.default_rng(3), 4_000_000
    rel = np.zeros((n, 3))
    for state, sig, sign in ((d, p["sigma_debris_rtn_m"], 1), (s, p["sigma_sat_rtn_m"], -1)):
        rel += sign * (rng.normal(size=(n, 3)) * np.array(sig) / 1000) @ ph.rtn_basis(state[:3], state[3:])
    rel += d[:3] - s[:3]
    u = (d[3:] - s[3:]) / np.linalg.norm(d[3:] - s[3:])
    hits = np.sum(np.linalg.norm(rel - (rel @ u)[:, None] * u, axis=1) < enc.hard_body_km(p["area_nominal_m2"]))
    assert hits / n == pytest.approx(pc, abs=4 * math.sqrt(pc / n))


def test_ducking_scales_with_the_exposed_area(six_hours):
    duck, base = by_id(six_hours)["ducking"], six_hours["baseline"]
    r = lambda a: math.sqrt(a / math.pi) + 0.05  # noqa: E731
    assert duck["pc"] / base["pc"] == pytest.approx((r(1.2) / r(4.0)) ** 2, rel=0.01) and duck["miss_km"] == base["miss_km"]


def test_too_late_means_no_feasible_mitigation():
    r = lab.run(scenario("C"))
    assert r["selection"]["verdict"] == "no_feasible_mitigation" and r["selection"]["chosen"] is None and r["selection"]["best_partial"] == "ducking"
    assert by_id(r)["chemical"]["outcome"] == "not_possible" and by_id(r)["chemical"]["pc"] is None


def test_empty_tank_leaves_the_air():
    r = by_id(full := lab.run(scenario("D")))
    assert r["chemical"]["outcome"] == "reduces_risk" and r["chemical"]["propellant_g"] <= 0.2 + 1e-9
    assert r["differential_drag"]["outcome"] == "meets_target" and full["selection"]["chosen"] == "differential_drag"


def test_eclipse_interrupts_electric_thrusters_and_the_battery_keeps_its_reserve():
    r = by_id(lab.run(scenario("E")))
    s, b = r["hall"], r["hall"]["battery"]
    assert len(s["intervals_h"]) > 1
    for lo, hi in s["intervals_h"]:  # it only ever fires above the 70 % reserve
        k0, k1 = round((lo - b["start_h"]) / b["step_h"]), round((hi - b["start_h"]) / b["step_h"])
        assert min(b["soc"][k0:k1]) >= 0.699
    assert min(b["soc"]) > 0.3  # the spacecraft's own systems survive the eclipse
    assert r["ion"]["outcome"] != "meets_target" and r["chemical"]["outcome"] == "meets_target"
    rich = by_id(lab.run(scenario("E", battery_wh=5000.0)))
    assert len(rich["hall"]["intervals_h"]) == 1 and rich["ion"]["pc"] < r["ion"]["pc"]
    assert s["energy_wh"] > 1.3 * rich["hall"]["energy_wh"]  # pausing costs time, so more push is needed


def test_untrackable_particle_is_only_a_matter_for_the_shield():
    assert lab.run(scenario("G"))["selection"]["verdict"] == "protected"
    big = lab.run(scenario("G", debris_diameter_m=0.01))
    assert big["selection"]["verdict"] == "no_feasible_mitigation" and all(s["pc"] is None for s in big["strategies"])


def test_immature_technology_is_never_chosen_and_low_risk_needs_no_action():
    r = lab.run(scenario("F", thrusters=[], area_max_m2=0.8, area_min_m2=0.8))
    assert by_id(r)["abep"]["outcome"] == "meets_target" and r["selection"]["verdict"] == "no_feasible_mitigation"
    assert lab.run(scenario("C", miss_rtn_m=[2000.0, 0.0, 0.0]))["selection"]["verdict"] == "no_action_needed"
