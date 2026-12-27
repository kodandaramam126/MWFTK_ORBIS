"""AEGIS-02: the boomerang jump against an integrated orbit, the futures against the exact integral, the design against its 3D model."""
import json
import math
import struct
from pathlib import Path

import numpy as np
import pytest
from scipy.integrate import solve_ivp

from app.aegis import manta as m

ROOT = Path(__file__).resolve().parents[2]
D = {"minutes": 40, "azimuth_deg": 45, "miss_up_m": 10, "miss_side_m": 40, "data_age_h": 8, "debris_m": 0.5, "altitude_km": 550, "target": 1e-6, "second": False, "second_up_m": 150}


def fly(state, t):
    return solve_ivp(lambda _, y: [y[2], y[3], *(-m.MU * y[:2] / np.hypot(*y[:2]) ** 3)], (0, t), state, rtol=1e-12, atol=1e-7, method="DOP853").y[:, -1]


def gap(a, b):
    """Up and ahead of b, seen from a."""
    u = a[:2] / np.linalg.norm(a[:2])
    d = b[:2] - a[:2]
    return float(d @ u), float(d @ np.array([-u[1], u[0]]))


@pytest.mark.parametrize("distance, warning", [(100, 1200), (200, 2400), (-150, 700)])
def test_boomerang_on_a_real_orbit(distance, warning):
    a = m.RE + 550e3
    v = math.sqrt(m.MU / a)
    j = m.jump(abs(distance), warning)
    dv = math.copysign(j["dv_m_s"], distance)
    home, away = [a, 0, 0, v], [a, 0, dv, v]
    up, _ = gap(fly(home, j["start_s"]), fly(away, j["start_s"]))
    assert up == pytest.approx(distance, abs=1.0)
    h, b = fly(home, j["return_s"]), fly(away, j["return_s"])
    up, ahead = gap(h, b)
    assert abs(up) < 0.1 and abs(ahead) < 0.5  # back in its old place without steering
    b[2:] -= dv * b[:2] / np.linalg.norm(b[:2])  # the second push
    up, ahead = gap(fly(h, 86400), fly(b, 86400))
    assert abs(up) < 1 and abs(ahead) < 3  # and it stays there for a day


def test_short_warnings():
    a = m.JUMP["thrust_n"] * m.JUMP["count"] / m.MASS_KG
    assert not m.jump(100, 30)["possible"]
    assert m.jump(100, 30)["needs_s"] == pytest.approx(math.sqrt(200 / a), rel=0.001)
    j = m.jump(100, 40)
    assert a * j["burn_s"] * (40 - j["burn_s"] / 2) == pytest.approx(100, rel=0.001)
    assert m.jump(0, 5)["fuel_g"] == 0


def test_fourteen_million_futures_match_the_exact_integral():
    from math import erf, sqrt
    f = m.futures(D)
    phi = lambda lo, hi, mu, s: 0.5 * (erf((hi - mu) / s / sqrt(2)) - erf((lo - mu) / s / sqrt(2)))  # noqa: E731
    exact = m.FUTURES * sum(k * phi(-w / 2, w / 2, 40, f["sigma_side_m"]) * phi(-h / 2, h / 2, 10, f["sigma_up_m"]) for k, w, h in m.turned(45, 0.5))
    assert f["count"] == 14_000_605
    assert f["stay"] == pytest.approx(exact, abs=4 * math.sqrt(exact))
    assert f["nothing"] > f["stay"] and f["turn_deg"] == 45
    assert f["best_m"] < 0 and f["best_hits"] <= 14 < f["stay"]  # expected above, so it jumps down
    assert f["jump"]["possible"] and f["path"][0]["up"] == 0 and abs(f["path"][-1]["up"]) < 1e-6


def test_two_objects_leave_a_smaller_choice():
    f = m.futures({**D, "miss_up_m": -20, "second": True, "second_up_m": 120})
    tries = {q["d"]: q["hits"] for q in f["tries"]}
    assert f["count"] == 2 * m.FUTURES and tries[120] > 100 and tries[f["best_m"]] <= f["limit"]


def test_silhouette_of_the_model_is_that_of_the_design():
    t = m.wind_table()
    for q in t["manta"]["around"]:
        assert q["area"] == pytest.approx(sum(k * w * h for k, w, h in m.shape(q["azimuth"], 0)), rel=0.13), q
    for q in t["manta"]["around_wings_to_sun"]:
        assert q["area"] == pytest.approx(sum(k * w * h for k, w, h in m.shape(q["azimuth"], 0, "sun")), rel=0.14), q
    assert m.sizing()["duck_m2"] == pytest.approx(min(t["aegis01"]["area_ducking"]), rel=0.01)
    for z, area in zip((0, 45, 90), t["aegis01"]["area_wings_to_sun"]):
        assert m.boxy(z, 0)[0][1] ** 2 == pytest.approx(area, rel=0.05)


def test_wind_measurement_is_physical():
    t = m.wind_table()["manta"]
    assert t["drag"][0][-1] / t["area"][0][-1] == pytest.approx(2.33, rel=0.04)  # flat plate across the flow, diffuse re-emission
    assert abs(t["lift"][0][0]) < 0.05 and abs(t["torque"][0][0]) < 0.05  # flying straight: no lift, no turning
    knife, brake = m.wind(0, 0, 400), m.wind(0, 90, 400)
    assert brake["drag_mn"] > 4 * knife["drag_mn"] and knife["drag_mn"] < 0.6 * knife["aegis01_drag_mn"]
    assert m.wind(-20, 0, 300)["lift_mn"] == -m.wind(20, 0, 300)["lift_mn"]


def test_real_warnings_support_the_design():
    w = m.warnings()
    assert w["events"] == 13154 and w["arrival_deg"]["50"] < 0.2 and w["within_5_deg"] > 0.95
    assert all(e["up_m"] < e["along_m"] / 5 for e in w["errors"])
    t = w["threats"]
    assert t["count"] == 33 and max(t["jumps"]) <= 200 and t["total"]["flat"] < t["total"]["boxy"]
    assert 0.7 < t["total"]["turned"] / t["total"]["ducking"] < 1  # fair comparison: hardly better than a box that ducks


def test_blind_test_rewards_waiting():
    b = m.warnings()["blind"]
    rows = {r["h"]: r for r in b["rows"]}
    assert b["events"] > 4000 and rows[8]["jumps"] < rows[24]["jumps"] < rows[72]["jumps"]
    assert rows[8]["needless"] < rows[24]["needless"] and rows[8]["held"] >= rows[24]["held"]
    assert rows[8]["held"] + rows[8]["missed"] == b["needed"]


def test_own_error_and_short_warnings():
    f = m.futures(D)
    assert f["sigma_up_m"] == pytest.approx(math.hypot(f["debris_up_m"], f["own_up_m"])) and f["own_up_m"] < 5
    assert m.futures({**D, "data_age_h": 96})["sigma_side_m"] > 5 * f["sigma_side_m"]  # old tracking data blur the picture
    late, soon = m.futures({**D, "azimuth_deg": 10, "minutes": 0.25}), m.futures({**D, "azimuth_deg": 10})
    assert late["turn_deg"] == 0 and soon["turn_deg"] == 80 and late["stay"] > soon["stay"]  # no time to turn


def test_budget_and_parts_match_the_model():
    b = m.budget()
    assert sum(b["groups"].values()) == pytest.approx(m.MASS_KG, abs=0.3) and b["margin_share"] > 0.05
    raw = (ROOT / "frontend/public/assets/models/aegis-02.glb").read_bytes()
    names = {n.get("name", "") for n in json.loads(raw[20:20 + struct.unpack("<I", raw[12:16])[0]])["nodes"]}
    assert {f"part_{p['id']}" for p in m.parts()} <= names and {"wing_L", "wing_R"} <= names
    z = m.sizing()
    assert z["radiator_m2"] < z["belly_m2"] and z["wing_w"] > m.HALL["power_w"] + m.BUS_W
