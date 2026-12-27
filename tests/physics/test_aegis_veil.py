"""The xenon veil against closed forms, a published case, and a numerically integrated orbit."""
import math

import numpy as np
import pytest

from app.aegis import physics as ph, sling, veil as v
from app.orbital_physics.twobody import MU_EARTH

P = {"case": "pair", "xenon_kg": 1.5, "distance_m": 200.0, "angle_deg": 90.0, "hours": 24.0, "sigma_m": 15.0}


def test_all_the_gas_is_in_the_jet():
    q = np.linspace(0, math.pi / 2, 20001)
    flow = (v.K + 1) / (2 * math.pi) * np.cos(q) ** v.K * 2 * math.pi * np.sin(q)
    assert np.trapezoid(flow, q) == pytest.approx(1, abs=1e-6)
    assert math.cos(math.radians(14.6)) ** (v.K + 1) == pytest.approx(0.5, abs=0.01)


def test_gas_on_the_path_matches_the_closed_form():
    wallis = math.sqrt(math.pi) * math.gamma((v.K + 1) / 2) / math.gamma(v.K / 2 + 1)
    exact = 1.5 / v.OPEN_S * (v.K + 1) / (2 * math.pi * v.U * 200) * wallis
    assert v.column(200, 1e4, 1.5)[0][0] == pytest.approx(exact, rel=0.005)
    assert v.column(400, 1e4, 1.5)[0][0] == pytest.approx(exact / 2, rel=0.03)  # 2.4 % less: the valve closes before the far edges are filled


def test_the_push_never_exceeds_what_the_gas_carries():
    r = v.study(P)
    o = v.CASES["pair"]["nudged"]
    given = r["dv_mm_s"] / 1000 * o["mass_kg"]
    assert given == pytest.approx(v.CD / 2 * r["touched_g"] / 1000 * r["speed_m_s"], rel=1e-9)
    assert r["touched_g"] / 1000 < 0.01 * P["xenon_kg"]  # nearly all of the gas flies past


def test_published_case_of_the_cloud_study():
    """Dupont et al. 2019, figure 5: braking by 7.7 mm/s moves the object by almost 1,000 m in 12 hours."""
    a = v.RE + 800e3
    n = math.sqrt(v.MU / a ** 3)
    assert abs(float(ph.response(n, np.array(7 * 2 * math.pi / n))[1, 1]) * 0.0077) == pytest.approx(1000, rel=0.03)


def test_drift_matches_an_integrated_orbit():
    from scipy.integrate import solve_ivp
    a, dv, t = 6931e3, 0.0125, 24 * 3600.0
    s = math.sqrt(MU_EARTH * (1e9 if MU_EARTH < 1e6 else 1) / a)
    mu = s * s * a

    def end(k):
        f = solve_ivp(lambda _, y: [y[2], y[3], *(-mu * y[:2] / np.hypot(*y[:2]) ** 3)], (0, t), [a, 0, 0, s - k], rtol=1e-12, atol=1e-6, method="DOP853")
        return f.y[:, -1]
    x, y = end(0), end(dv)
    d = y[:2] - x[:2]
    R = x[:2] / np.linalg.norm(x[:2])
    T = np.array([-R[1], R[0]])
    cw = ph.response(math.sqrt(mu / a ** 3), np.array(t))[:, 1] * -dv
    assert d @ T == pytest.approx(cw[1], rel=0.003)
    assert d @ R == pytest.approx(cw[0], abs=5)


def test_head_on_encounters_gain_far_less():
    side, front = v.study(P), v.study({**P, "case": "cosmos"})
    assert front["head_on_share"] < 0.2 < side["head_on_share"]
    assert front["gap_after_m"] < 0.2 * front["shift_m"]
    assert front["gap_low_m"] < front["gap_after_m"] < front["gap_high_m"]


def test_a_badly_seen_object_is_missed():
    assert v.study(P)["missed_share"] < 0.01
    assert v.study({**P, "sigma_m": 80.0})["missed_share"] > 0.1


def test_the_spacecraft_gives_what_it_gets():
    a = v.study(P)["aegis"]
    assert a["kick_m_s"] * 250 == pytest.approx(1.5 * v.U * 21 / 22, rel=1e-9)
    assert a["undo_g"] / 1000 * 14710 == pytest.approx(a["kick_m_s"] * 250, rel=0.01)


def test_the_wheel_stands_by_itself():
    s = sling.stand()
    assert s["air_on_lid_tonnes"] == pytest.approx(91_200, rel=0.01)
    assert s["tipping_safety"] > 2
