"""Spacecraft sizing, engine physics, rocket ascent and the sling, against published data and independent formulas."""
import math

import pytest

from app.aegis import launch as L, physics as ph, spacecraft as sc
from app.aegis.catalogue import DEFAULTS, THRUSTERS


# ---- engine
def test_engine_physics_reproduces_the_flight_proven_spt_100():
    """JPL, table 9-8 and section 7.3: 300 V, 4.5 A, 80 mN, 1600 s, 50 %."""
    e = sc.hall(1350, 300)
    assert e["amps"] == pytest.approx(4.5) and e["thrust_n"] == pytest.approx(0.080, rel=0.03)
    assert e["isp_s"] == pytest.approx(1600, rel=0.08) and e["efficiency"] == pytest.approx(0.50, abs=0.02)


def test_the_laboratory_engine_is_this_physics():
    e = sc.hall(sc.HALL["power_w"], sc.operating_volts())
    lab = THRUSTERS["hall"]
    assert (sc.HALL["thrust_n"], sc.HALL["isp_s"], sc.HALL["power_w"]) == (lab["thrust_n"], lab["isp_s"], lab["power_w"])
    assert e["thrust_n"] == pytest.approx(lab["thrust_n"], rel=1e-6) and e["isp_s"] == pytest.approx(lab["isp_s"], rel=0.02)
    assert e["thrust_n"] <= 2 * lab["power_w"] / (e["isp_s"] * ph.G0)  # no more push than the energy allows


# ---- spacecraft
def test_budgets_close():
    b, z = sc.budget(), sc.sizing()
    assert sum(b["groups"].values()) == pytest.approx(sc.MASS_KG, abs=0.3) and 0.10 < b["margin_share"] < 0.25
    assert z["array_w"] > sc.HALL["power_w"] + sc.BUS_LOAD_W and z["array_w"] == pytest.approx(DEFAULTS["array_w"], rel=0.02)
    assert 2 * sc.RADIATOR[0] * sc.RADIATOR[1] >= z["radiator_m2"]
    assert z["area_front_m2"] < 0.2 * z["area_top_m2"] and z["area_top_m2"] == pytest.approx(DEFAULTS["area_max_m2"], rel=0.1)
    assert (sc.SHIELD["bumper_mm"], sc.SHIELD["wall_mm"], sc.SHIELD["gap_mm"]) == (DEFAULTS["bumper_mm"], DEFAULTS["wall_mm"], DEFAULTS["spacing_mm"])


def test_every_part_is_in_the_model_file():
    import json
    import struct
    from pathlib import Path
    d = (Path(__file__).parents[2] / "frontend/public/assets/models/aegis-01.glb").read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    names = {x.get("name") for x in json.loads(d[20:20 + n])["nodes"]}
    assert {f"part_{p['id']}" for p in sc.parts()} <= names


# ---- atmosphere and ascent
@pytest.mark.parametrize("km,pascal,rho,sound", [(0, 101325, 1.2250, 340.3), (11, 22699.9, 0.36480, 295.2), (20, 5529.3, 0.088910, 295.1), (50, 79.779, 0.0010269, 329.8), (80, 1.0524, 1.8458e-5, 282.5)])
def test_standard_atmosphere_table(km, pascal, rho, sound):
    p, r, c = L.air(km * 1000)
    assert p == pytest.approx(pascal, rel=0.01) and r == pytest.approx(rho, rel=0.01) and c == pytest.approx(sound, rel=0.01)


def test_each_motor_has_the_published_peak_and_uses_its_propellant():
    for k, s in enumerate(L.STAGES):
        dt = s["burn"] / 4000
        f = [L.thrust(k, (i + 0.5) * dt) for i in range(4000)]
        assert max(f) == pytest.approx(s["peak_kn"] * 1000, rel=0.01)
        assert sum(f) * dt / (s["isp"] * L.G0) == pytest.approx(s["propellant"], rel=1e-3)


@pytest.fixture(scope="module")
def study():
    return L.study()


def test_the_model_flies_like_the_real_sslv_d2():
    for e in L.compare()["events"]:
        assert abs(e["model_km"] - e["isro_km"]) < 5.5, e
    assert next(e for e in L.compare()["events"] if e["name"] == "SS3 ignition")["model_km"] == pytest.approx(429, abs=1)  # not used in the fit


def test_the_satellite_ends_in_a_circular_orbit(study):
    f = study["final"]
    assert f["h_km"] == pytest.approx(450, abs=1) and f["v_m_s"] == pytest.approx(f["circular_m_s"], abs=5)
    assert study["vtm_delta_v_m_s"] > 100  # the trimming module can correct twice the 56 m/s that doomed the first SSLV


def test_mass_is_accounted_for(study):
    r, last = study["rows"][0], study["rows"][-1]
    dropped = sum(s["propellant"] + s["empty"] for s in L.STAGES) + L.FAIRING_KG - L.STAGES[2]["empty"]  # the third stage is still attached at the last instant
    assert r["mass_kg"] - last["mass_kg"] == pytest.approx(dropped, abs=5) and r["mass_kg"] == pytest.approx(119000, rel=0.03)  # ISRO: about 119 t


def test_coasting_conserves_energy(study):
    from app.aegis.launch import MU, RE
    e = [x["v_m_s"] ** 2 / 2 - MU / (RE + x["h_km"] * 1000) for x in study["rows"] if 255 < x["t"] < 383]
    assert max(e) - min(e) < 1e-5 * abs(e[0])


def test_orbit_raising_matches_the_low_thrust_formula(study):
    r = study["raise"]
    assert r["xenon_kg"] == pytest.approx(250 * (1 - math.exp(-r["delta_v_m_s"] / (1500 * 9.80665))), rel=0.05)
    assert 1 < r["days"] < 5 and r["xenon_kg"] < 0.3 * sc.XENON_KG and r["drag_mn"] < 5


# ---- sling
def test_sling_load_agrees_with_the_published_ten_thousand_g(study):
    s = study["sling"]
    assert s["g"] == pytest.approx(10000, rel=0.02)
    assert not any(x["survives"] for x in s["survival"]) and all(x["survives"] for x in study["rocket_survival"])
    assert s["radius_needed_km"] * 1000 == pytest.approx(s["speed_m_s"] ** 2 / (s["tolerates_g"] * 9.80665))
    assert 0.2 < s["saved_share"] < 0.45 and s["canister"]["shell_kg"] < s["canister"]["xenon_kg"]


def test_a_shot_in_vacuum_follows_the_parabola(monkeypatch):
    monkeypatch.setattr(L, "air", lambda h: (0, 0, 300))
    s = L.shot(1500, 60)
    assert s["vx"] == pytest.approx(750) and s["vy"] == pytest.approx(math.sqrt((1500 * math.sin(math.pi / 3)) ** 2 - 2 * 9.80665 * 60e3 / (1 + 60e3 / L.RE)), rel=0.002)


def test_both_vehicles_can_be_held_steady(study):
    s = study["steadiness"]
    assert s["nozzle_deg"] < 0.5 * s["nozzle_limit_deg"] and s["momentum_per_orbit"] < 0.5 * s["wheel_momentum"]


def test_the_audit_is_complete_and_shows_its_failures():
    import json
    from pathlib import Path
    a = json.loads((Path(__file__).parents[2] / "docs/data/physics_audit.json").read_text(encoding="utf-8"))
    assert len(a["rows"]) >= 30 and len(a["gaps"]) >= 6
    assert all(r["ok"] == (r["error"] <= r["limit"]) for r in a["rows"])
    assert {r["area"] for r in a["rows"] if not r["ok"]} <= {"Debris"}  # known limits of the break-up model, listed as a gap
