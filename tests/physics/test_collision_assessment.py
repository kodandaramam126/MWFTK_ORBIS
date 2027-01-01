"""Conjunction Data Message reading, covariance handling and collision probability, checked against outside references."""
import math
from pathlib import Path

import numpy as np
import pytest
from scipy.stats import ncx2

from app.conjunction import assessment as A, covariance as C
from app.conjunction.cdm import COV6, CdmError, parse_cdm, parse_time
from app.orbital_physics.collision_probability import collision_probability
from app.orbital_physics.twobody import circular_state

KVN = (Path(__file__).parent / "data" / "cdm" / "ccsds-508-example.kvn").read_text()  # CCSDS 508.0-B-1, section 3.6.2


def _xml(kvn: str) -> str:
    """The same message written as XML with the standard's structure (section 4)."""
    rows = [[p.strip() for p in line.split("=", 1)] for line in kvn.splitlines() if "=" in line]
    def el(k, v):
        v, _, u = v.partition(" [")
        return f'<{k} units="{u[:-1]}">{v}</{k}>' if u else f"<{k}>{v}</{k}>"
    i, j = [n for n, r in enumerate(rows) if r[0] == "OBJECT"]
    seg = lambda part: "<segment><metadata>" + "".join(el(*r) for r in part[:9]) + "</metadata><data><stateVector>" + "".join(  # noqa: E731
        el(*r) for r in part[9:15]) + "</stateVector><covarianceMatrix>" + "".join(el(*r) for r in part[15:]) + "</covarianceMatrix></data></segment>"
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<cdm id="CCSDS_CDM_VERS" version="1.0"><header>' + "".join(el(*r) for r in rows[1:4]) + "</header><body>"
            "<relativeMetadataData>" + "".join(el(*r) for r in rows[4:i]) + "</relativeMetadataData>" + seg(rows[i:j]) + seg(rows[j:]) + "</body></cdm>")


# ------------------------------------------------------------------ reading messages
def test_the_standards_own_example_is_read_and_agrees_with_itself():
    m = parse_cdm(KVN)
    a, b = m["objects"]
    d = np.array(b["r_km"]) - np.array(a["r_km"])
    assert np.linalg.norm(d) == pytest.approx(m["provider_miss_km"], abs=0.001)  # states reproduce MISS_DISTANCE = 715 m
    rtn = C.rtn_axes(a["r_km"], a["v_km_s"]).T @ d * 1000
    # The longer example (section 3.6.3) prints RTN = 27.4, -70.2, 711.8 m. The radial part agrees with the printed states; the other
    # two are turned by 1.9 deg against the standard's own axis definition (annex E: N along the angular momentum), which VYOMA follows.
    assert rtn[0] == pytest.approx(27.4, abs=0.1) and math.hypot(rtn[1], rtn[2]) == pytest.approx(math.hypot(70.2, 711.8), abs=0.2)
    assert m["raw"] == KVN and len(m["raw_sha256"]) == 64 and m["provider_pc"] is None and m["hard_body_radius_km"] is None
    assert a["covariance_rtn_km"][1][1] == pytest.approx(2.533e-3) and b["catalogue_id"] == "30337"


def test_kvn_and_xml_give_the_same_record():
    a, b = parse_cdm(KVN), parse_cdm(_xml(KVN))
    assert b["format"] == "XML"
    for k in ("tca_utc", "created_utc", "provider", "provider_event_id", "provider_miss_km"):
        assert a[k] == b[k]
    for x, y in zip(a["objects"], b["objects"]):
        assert {k: v for k, v in x.items() if k != "fields"} == {k: v for k, v in y.items() if k != "fields"}


def test_times_calendar_and_day_of_year():
    assert parse_time("2010-071T22:31:12.5") == parse_time("2010-03-12T22:31:12.500Z")
    with pytest.raises(ValueError):
        parse_time("12/03/2010 22:31")


@pytest.mark.parametrize("old,new,says", [
    ("= 715 [m]", "= 0.715 [km]", "standard requires [m]"), ("TCA                       = 2010", "TCA = tomorrow 2010", "TCA"),
    ("MESSAGE_ID                = 201113719185\n", "", "MESSAGE_ID is missing"), ("X                         = 2570.097065", "X = abc", "not a number"),
    ("OBJECT                    = OBJECT2", "OBJECT = OBJECT1", "OBJECT1 then OBJECT2"), ("CCSDS_CDM_VERS            = 1.0\n", "", "first line"),
    ("X                         = 2570.097065", "X = nan", "not a number"), ("ORIGINATOR                = JSPOC", "ORIGINATOR = JSPOC\nORIGINATOR = ESA", "twice")])
def test_untrustworthy_messages_are_refused_with_the_reason(old, new, says):
    assert old in KVN
    with pytest.raises(CdmError, match=says.replace("[", r"\[")):
        parse_cdm(KVN.replace(old, new, 1))


def test_frames_entities_and_wrong_shapes_are_refused():
    with pytest.raises(CdmError, match="same REF_FRAME"):
        parse_cdm(KVN.replace("EME2000", "GCRF", 1))
    with pytest.raises(CdmError, match="not one of"):
        parse_cdm(KVN.replace("EME2000", "TEME"))
    with pytest.raises(CdmError, match="DOCTYPE"):
        parse_cdm('<!DOCTYPE x [<!ENTITY a "b">]><cdm/>')
    for bad in ("", "hello", "<cdm>", "<a/>"):
        with pytest.raises(CdmError):
            parse_cdm(bad)


def test_unknown_fields_are_kept_and_missing_covariance_is_not_filled_in():
    m = parse_cdm(KVN.replace("MANEUVERABLE              = YES", "MANEUVERABLE              = YES\nUSER_DEFINED_X = 42", 1))
    assert m["objects"][0]["fields"]["USER_DEFINED_X"]["value"] == "42" and any("USER_DEFINED_X" in w for w in m["warnings"])
    m = parse_cdm("\n".join(line for line in KVN.splitlines() if not line.startswith("CN_N")))
    assert m["objects"][0]["covariance_rtn_km"] is None and any("covariance" in w for w in m["warnings"])
    r = A.assess(*m["objects"], 0.02, "test")
    assert r["status"] == "UNAVAILABLE" and r["value"] is None


# ------------------------------------------------------------------ covariance
def test_the_standards_printed_covariance_is_not_a_valid_one_and_that_is_reported():
    """Object 1 in the published example has CRDOT_T = -5.476 with CT_T = 2533 and CRDOT_RDOT = 0.005744: a correlation of -1.4."""
    c = C.check(parse_cdm(KVN)["objects"][0]["covariance_rtn_km"])
    assert c["usable"] and c["matrix"].shape == (3, 3) and "not positive semidefinite" in c["warnings"][0]


def test_covariance_checks():
    good = np.diag([1e-4, 4e-2, 1e-4])
    assert C.check(good)["usable"] and not C.check(None)["usable"]
    for bad, why in ((np.diag([1, -1, 1]), "zero or negative"), ([[1, 2, 0], [2, 1, 0], [0, 0, 1]], "semidefinite"), ([[1, 0.5, 0], [0, 1, 0], [0, 0, 1]], "symmetric"),
                     (np.diag([1, np.nan, 1]), "finite"), (np.eye(4), "3x3 or 6x6"), (np.diag([0, 1, 1]), "zero or negative")):
        c = C.check(bad)
        assert not c["usable"] and why in c["problems"][0]
    near = np.array([[1, 1 - 1e-12, 0], [1 - 1e-12, 1, 0], [0, 0, 1.0]])
    assert any("singular" in w for w in C.check(near)["warnings"])
    assert any("DEFAULT" in w for w in C.check(good, "DEFAULT")["warnings"])


def test_rotation_keeps_size_and_points_the_long_axis_along_track():
    r, v = circular_state(550, 53, 40, 75)
    c = C.to_inertial(np.diag([1e-4, 4e-2, 1e-4]), r, v)
    along = np.array(v) / np.linalg.norm(v)
    assert along @ c @ along == pytest.approx(4e-2) and np.trace(c) == pytest.approx(4.02e-2)


# ------------------------------------------------------------------ probability
def test_nasa_cara_reference_case():
    """NASA CARA Analysis Tools, Pc2D_Foster_UnitTest.m (Omitron case, circular area, 20 m): published value 2.70601573490125e-05."""
    r1, v1 = [378.39559, 4305.721887, 5752.767554], [2.360800244, 5.580331936, -4.322349039]
    r2, v2 = [374.5180598, 4307.560983, 5751.130418], [-5.388125081, -3.946827739, 3.322820358]
    c1 = [[44.5757544811362, 81.6751751052616, -67.8687662707124], [81.6751751052616, 158.453402956163, -128.616921644857],
          [-67.8687662707124, -128.616921644858, 105.490542562701]]
    c2 = [[2.31067077720423, 1.69905293875632, -1.4170164577661], [1.69905293875632, 1.24957388457206, -1.04174164279599],
          [-1.4170164577661, -1.04174164279599, 0.869260558223714]]
    pc = A.pc_short(np.subtract(r2, r1), np.subtract(v2, v1), np.add(c1, c2), 0.020)[0]
    assert pc == pytest.approx(2.70601573490125e-05, rel=1e-5)  # NASA's own test allows 1e-3; its integration tolerance is 1e-9
    assert pc == pytest.approx(2.706023527355508e-05, rel=1e-10)  # SciPy dblquad on the plain 2-D Gaussian, epsrel 1e-11


@pytest.mark.parametrize("miss,sigma,radius", [(0, 0.1, 0.02), (0.3, 0.1, 0.02), (1.0, 0.1, 0.02), (0.05, 0.01, 0.02), (0.2, 1.0, 0.5)])
def test_equal_uncertainty_matches_the_exact_formula(miss, sigma, radius):
    """Round uncertainty: the probability is a non-central chi-square distribution."""
    pc = A.pc_short([miss, 0, 0], [0, 0, 10], np.eye(3) * sigma**2, radius)[0]
    assert pc == pytest.approx(ncx2.cdf((radius / sigma) ** 2, 2, (miss / sigma) ** 2), rel=1e-5)


def test_agrees_with_the_existing_polar_method_over_many_geometries():
    rng = np.random.default_rng(3)
    for _ in range(25):
        rp, vp = circular_state(550, rng.uniform(0, 100), rng.uniform(0, 360), rng.uniform(0, 360))
        rs = np.array(rp) + rng.normal(0, 0.15, 3)
        vs = np.array(vp) + rng.normal(0, 5, 3)
        sp, ss = rng.uniform(0.03, 0.5, 3), rng.uniform(0.03, 0.5, 3)
        old = collision_probability(rp, vp, tuple(rs), tuple(vs), sp, ss, 0.015)["value"]
        cc = C.to_inertial(np.diag(sp**2), rp, vp) + C.to_inertial(np.diag(ss**2), rs, vs)
        new = A.pc_short(rs - rp, vs - vp, cc, 0.015)[0]
        assert new == pytest.approx(old, rel=2e-3, abs=1e-14)


def _pair(miss=0.05, crossing=60.0, sig=(0.04, 0.2, 0.04), slow=None):
    r, v = circular_state(550, 53, 40, 75)
    ax = C.rtn_axes(r, v)
    th = math.radians(crossing)
    v2 = ax @ np.array([0, math.cos(th), math.sin(th)]) * np.linalg.norm(v) if slow is None else np.array(v) + ax @ np.array(slow)
    c = np.diag([*np.square(sig), *([1e-10] * 3)]).tolist()
    mk = lambda r_, v_: {"r_km": list(r_), "v_km_s": list(v_), "covariance_rtn_km": c, "frame": "EME2000"}  # noqa: E731
    return mk(r, v), mk(np.array(r) + ax[:, 0] * miss, v2)


def test_short_method_agrees_with_monte_carlo():
    a, b = _pair(miss=0.03)
    s = A.assess(a, b, 0.03, "test value")
    assert s["status"] == "COMPUTED" and s["method"] == A.SHORT
    cs = [C.to_inertial(np.array(o["covariance_rtn_km"]), o["r_km"], o["v_km_s"]) for o in (a, b)]
    runs = [A.pc_monte_carlo([*a["r_km"], *a["v_km_s"]], [*b["r_km"], *b["v_km_s"]], *cs, 0.03, samples=40_000, seed=k) for k in range(5)]
    n, hits = 200_000, sum(r["hits"] for r in runs)  # pooled, so that no single seed decides
    assert abs(hits / n - s["value"]) < 3.5 * math.sqrt(s["value"] / n)


def test_slow_encounter_is_not_given_to_the_short_method():
    a, b = _pair(miss=0.02, slow=[0, 0, 0.002], sig=(0.02, 0.02, 0.02))
    r = A.assess(a, b, 0.02, "test value", samples=4000)
    assert r["method"] == A.MONTE and r["status"] == "COMPUTED" and r["monte_carlo"]["samples"] == 4000
    lo, hi = r["monte_carlo"]["interval_95"]
    assert lo < r["value"] < hi
    b["covariance_rtn_km"] = [row[:3] for row in b["covariance_rtn_km"][:3]]
    assert A.assess(a, b, 0.02, "test value")["status"] == "UNAVAILABLE"


def test_too_few_hits_is_unresolved_not_zero():
    a, b = _pair(miss=3.0, slow=[0, 0, 0.002], sig=(0.02, 0.02, 0.02))
    r = A.assess(a, b, 0.005, "test value", samples=2000)
    assert r["status"] == "UNRESOLVED" and r["value"] is None and 0 < r["monte_carlo"]["interval_95"][1] < 0.01


def test_missing_inputs_never_become_a_number():
    a, b = _pair()
    for kw in ({"radius_km": None, "radius_source": "x"}, {"radius_km": 0.02, "radius_source": None}):
        r = A.assess(a, b, **kw)
        assert r["status"] == "UNAVAILABLE" and r["value"] is None and "size" in r["reason"]
    assert A.assess({**a, "covariance_rtn_km": None}, b, 0.02, "x")["status"] == "UNAVAILABLE"
    assert A.assess({**a, "frame": "ITRF"}, {**b, "frame": "ITRF"}, 0.02, "x")["status"] == "UNAVAILABLE"
