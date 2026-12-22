import math
from datetime import timedelta
from types import SimpleNamespace

import pytest

from app.live.elements import parse_tle_text
from app.live.uncertainty import half_widths_km, region

# ISS-like public TLE (Vallado test style): low orbit with noticeable drag; second object: the same with no drag term
L1 = "1 25544U 98067A   26354.50000000  .00020000  00000-0  36000-3 0  9990"
L1_QUIET = "1 25545U 98067B   26354.50000000  .00000000  00000-0  00000-0 0  9990"
L2 = "2 25544  51.6400 208.9163 0006317  69.9862  25.2906 15.50000000    10"


def monitor():
    sets = parse_tle_text(f"A\n{L1}\n{L2}\nB\n{L1_QUIET}\n{L2.replace('25544', '25545')}", "t")
    return SimpleNamespace(sets=sets, index={s.norad_id: i for i, s in enumerate(sets)}, entries=[{"name": s.name, "class": "debris"} for s in sets])


def test_region_grows_with_time_and_is_longest_along_the_path():
    m = monitor()
    t0 = m.sets[0].epoch_utc + timedelta(days=1)
    w = [region(m, 25544, h, t0)["half_width_km"] for h in (0, 24, 72, 120)]
    for k in ("along", "height", "sideways"):
        assert [x[k] for x in w] == sorted(x[k] for x in w)
    assert all(x["along"] > 2 * x["sideways"] > x["height"] for x in w)


def test_drag_lengthens_the_region_and_lowers_the_orbit():
    m = monitor()
    t0 = m.sets[0].epoch_utc + timedelta(days=4)
    drag, quiet = region(m, 25544, 0, t0), region(m, 25545, 0, t0)
    assert drag["half_width_km"]["along"] > 5 * quiet["half_width_km"]["along"]
    assert drag["drag_share"] > 0.9 and quiet["drag_share"] == 0
    a, n = 6796.0, 15.5  # da/dt = -(2/3)(a/n)(dn/dt), dn/dt = 2 x 0.0002 rev/day^2
    assert drag["height_change_m_per_day"] == pytest.approx(-(2 / 3) * a / n * 0.0004 * 1000, rel=0.01)
    assert drag["timing_s"] == pytest.approx(drag["half_width_km"]["along"] / 7.66, rel=0.02)


def test_formula_and_refusals():
    w = half_widths_km(2.0, 3.0, True)
    assert w["along"] == pytest.approx(math.sqrt(0.453**2 + 1.046**2 + 1.338**2))
    m = monitor()
    with pytest.raises(ValueError, match="only measured up to"):
        region(m, 25544, 120, m.sets[0].epoch_utc + timedelta(days=6))
    with pytest.raises(KeyError):
        region(m, 1, 0)
