"""The sling flight against independent formulas."""
import math

import pytest

from app.aegis import sling


@pytest.fixture(scope="module")
def study():
    return sling.study()


def test_ends_in_a_circular_orbit_with_propellant_left(study):
    f = study["final"]
    assert f["h_km"] == pytest.approx(450, abs=1)
    assert f["v_m_s"] == pytest.approx(math.sqrt(3.986004418e14 / (6378137 + f["h_km"] * 1000)), abs=5)
    assert abs(f["vr_m_s"]) < 3
    assert 0 < study["propellant_left_kg"] < sling.STAGES[1]["propellant"]


def test_masses_add_up(study):
    assert study["rows"][0]["mass_kg"] == pytest.approx(10000)
    c = study["cargo"]
    assert c["count"] * c["each_kg"] + c["rack_kg"] == pytest.approx(200)
    end = 200 + sling.STAGES[1]["empty"] + study["propellant_left_kg"]
    assert study["rows"][-1]["mass_kg"] == pytest.approx(end, abs=1)


def test_arm_load_speed_and_balance(study):
    m = study["machine"]
    assert m["g"] == pytest.approx((8000 / 3.6) ** 2 / 50 / 9.80665)
    assert m["rpm"] == pytest.approx(8000 / 3.6 / (2 * math.pi * 50) * 60)
    assert m["counter_release_kg"] * 12 == pytest.approx(10000 * 50)
    assert sling.spin(-1800)["g"] == pytest.approx(m["g"] / 2)


def test_satellite_breaks_long_before_release(study):
    b = study["breaking"]
    assert [x["g"] for x in b] == sorted(x["g"] for x in b)
    assert b[0]["part"] == "Telescope mirror" and b[-1]["g"] < study["machine"]["g"] / 5


def test_time_step_does_not_matter():
    a, b = (sling.fly(45, sling.STEERING, dt) for dt in (0.05, 0.025))
    assert abs(a["h_km"] - b["h_km"]) < 0.05
