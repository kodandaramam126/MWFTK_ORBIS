"""Response feasibility: one scenario with a known answer for each case of the specification (A-H). All scenarios are synthetic."""
import math
from functools import lru_cache

import numpy as np
import pytest

from app.orbital_physics import batch as B
from app.response_feasibility import engine as E, scenarios as S
from app.response_feasibility.contracts import PROFILES, ExecutionError, Latency, Options, Policy, Spacecraft
from app.response_feasibility.secondary import screen

CHEM = PROFILES["SYN-CHEM"]
SMALL = {"n_times": 14, "n_sizes": 8}


@lru_cache(maxsize=None)
def run(hours=8.0, craft="SYN-CHEM", covariance=True, miss=0.05, population=40):
    return E.assess(S.synthetic(hours_to_tca=hours, covariance=covariance, miss_km=miss, population=population), PROFILES.get(craft), **SMALL)


def by_label(r, text):
    return next(c for c in r["candidates"] if c["label"] == text)


def test_case_a_a_response_exists_and_is_verified_independently():
    r = run()
    assert r["outcome"] == "ROBUSTLY_FEASIBLE" and r["level"] == "ACT" and r["no_action"]["pc"] > 1e-4
    good = [c for c in r["candidates"] if c["status"] == "ROBUSTLY_FEASIBLE"]
    assert good and r["suggested"] in {c["candidate_id"] for c in good}
    for c in good:
        assert c["independent"]["passed"] and c["independent"]["difference_m"] < 0.5 and c["pc"] <= 3e-6
        assert c["execution"]["fraction_low_95"] >= 0.95 and c["new_encounters"] == []
    assert r["search"]["global_optimum"] is False and "commanded" in r["disclaimer"]


def test_case_b_an_early_burn_needs_less_than_a_late_one():
    r = run()
    cells = {}
    for c in r["envelope"]["cells"]:
        if c["ok"]:
            cells.setdefault(c["t_s"], []).append(c["dv_m_s"])
    smallest = [min(cells[t]) for t in sorted(cells)]
    assert smallest[0] < smallest[-1]
    assert by_label(r, "Smallest burn")["hours_before"] > 1 > by_label(r, "Latest burn")["hours_before"]
    assert by_label(r, "Smallest burn")["dv_m_s"] < by_label(r, "Latest burn")["dv_m_s"] / 5  # hours before against minutes before
    assert r["window"]["last_burn_s"] > max(t for t, c in cells.items()) - 1 and 0 < r["window"]["resolution_s"] < 60


def test_the_last_moment_is_found_by_the_search_and_fails_just_after():
    r, pol = run(), Policy()
    e = S.synthetic(hours_to_tca=8.0, population=0)
    pb = E.Problem(e, CHEM, Latency(), ExecutionError(), pol, Options())
    w = r["window"]
    sizes = r["envelope"]["sizes_m_s"]
    assert (E._grid(pb, np.array([w["last_burn_s"]]), sizes)[1] == -1).any()
    assert not (E._grid(pb, np.array([w["last_burn_s"] + 1.5 * w["resolution_s"]]), sizes)[1] == -1).any()


def test_delays_are_counted_back_step_by_step():
    r = run()
    w, lat = r["window"], Latency()
    steps = {s["step"]: s["latest_start_s"] for s in w["steps"]}
    turn = w["last_burn_s"] - lat.reserve_min * 60 - CHEM.slew_s
    assert steps["Turn the spacecraft"] == pytest.approx(turn)
    assert steps["Send them to the spacecraft"] == pytest.approx(turn - lat.uplink_min * 60)
    assert w["decision_by_s"] == pytest.approx(turn - (lat.uplink_min + lat.command_min) * 60)
    assert steps["Assess the encounter"] == pytest.approx(w["decision_by_s"] - (lat.review_min + lat.assessment_min) * 60)
    assert all(c["t_s"] >= w["earliest_burn_s"] for c in r["envelope"]["cells"] if c["ok"])


def test_case_c_waiting_changes_nothing_by_itself():
    e = S.synthetic(hours_to_tca=8.0, miss_km=0.4, population=0)
    ask = lambda **w: E.assess(e, CHEM, wait={"hours": 3, **w}, **SMALL)["wait"]  # noqa: E731
    same, better, worse = ask(), ask(sigma_factor=0.3, miss_km=0.4), ask(sigma_factor=0.3, miss_km=0.02)
    assert same["pc_then"] == pytest.approx(same["pc_now"], rel=1e-9) and "HYPOTHETICAL" in same["assumption"]
    assert better["pc_then"] < better["pc_now"] < worse["pc_then"]  # sharper data can lower OR raise the risk
    with pytest.raises(ValueError):
        ask(hours=9)


def test_case_d_missing_information_is_reported_not_invented():
    r = run(covariance=False)
    assert r["no_action"]["pc"] is None and r["level"] == "UNKNOWN" and r["goal"] == "distance" and r["missing"]
    assert r["outcome"] == "NOMINALLY_FEASIBLE" and all(c["status"] != "ROBUSTLY_FEASIBLE" and c["pc"] is None for c in r["candidates"])
    r = run(craft=None)
    assert r["outcome"] == "INDETERMINATE" and all(c["status"] in ("INDETERMINATE", "NOT_FEASIBLE") for c in r["candidates"])
    assert all(c["burn_model"] == "instant" and c["propellant_g"] is None for c in r["candidates"])
    r = run(covariance=False, miss=10.0)
    assert r["outcome"] == "INSUFFICIENT_INFORMATION"


def test_case_e_a_spacecraft_that_cannot_do_it():
    assert run(craft="SYN-NONE")["counts"]["worked"] == 0 and run(craft="SYN-NONE")["outcome"] == "NO_FEASIBLE_RESPONSE"
    e = S.synthetic(hours_to_tca=4.0, population=0)
    dry = E.assess(e, Spacecraft("X", "dry", 500, 490, 20, 220, reserve_propellant_kg=9.9999), **SMALL)
    assert dry["counts"]["failed_by"]["propellant"] > 0 and dry["outcome"] == "NO_FEASIBLE_RESPONSE"
    weak = E.assess(e, Spacecraft("X", "weak", 500, 400, 0.001, 1500, max_burn_s=600), **SMALL)
    assert weak["outcome"] == "NO_FEASIBLE_RESPONSE" and weak["counts"]["failed_by"]["burn_limit"] > 0
    side = E.assess(e, Spacecraft("X", "side", 500, 400, 20, 220, directions=("+N",)), **SMALL)
    assert side["envelope"]["directions"] == ["+N"]


def test_case_f_a_new_encounter_rejects_the_response():
    e = S.synthetic(hours_to_tca=8.0, population=40)
    before = E.assess(e, CHEM, **SMALL)
    c = next(c for c in before["candidates"] if c["candidate_id"] == before["suggested"])
    pb = E.Problem(e, CHEM, Latency(), ExecutionError(), Policy(), Options())
    S.plant(e, E._path(pb, c["burn_start_s"], np.array(c["dv_rtn_m_s"]), 6 * 3600), 5400.0, (0.15, 0.0, 0.0))
    after = E.assess(e, CHEM, manual={"hours_before": c["hours_before"], "dv_rtn_m_s": c["dv_rtn_m_s"]}, **SMALL)
    hit = by_label(after, "Your own burn")
    assert hit["status"] == "NOT_FEASIBLE" and "no new encounter" in hit["why"]
    n = hit["new_encounters"][0]
    assert n["object"].startswith("Planted") and n["miss_km"] == pytest.approx(0.15, abs=0.01) and n["t_s"] == pytest.approx(5400, abs=2)
    assert not any("Planted" in a["object"] for a in after["secondary"]["unchanged_orbit"])  # the unchanged orbit would have been clear
    assert after["suggested"] != hit["candidate_id"]
    # the other first choices lead close to the same place; the engine must still find a way out that is clear of the planted object
    clear = [c for c in after["candidates"] if c["status"] == "ROBUSTLY_FEASIBLE"]
    assert after["outcome"] == "ROBUSTLY_FEASIBLE" and clear and all(not any(n["new"] for n in c["new_encounters"]) for c in clear)


def test_an_existing_approach_must_not_be_made_closer():
    """An object that already passes at 0.6 km is no reason to refuse, unless the response brings it closer."""
    e = S.synthetic(hours_to_tca=8.0, population=0)
    pb = E.Problem(e, CHEM, Latency(), ExecutionError(), Policy(), Options())
    base, other = E._path(pb, None, None, 7200), E._path(pb, -5 * 3600.0, np.array([0.0, 0.01, 0.0]), 7200)
    S.plant(e, base, 3000.0, (0.6, 0.0, 0.0), name="Known")
    same = screen([base, base], e.other_objects, -3600, 7200, 1.0)["approaches"][1]
    assert same[0]["miss_km"] == pytest.approx(0.6, abs=0.01) and same[0]["new"] is False
    S.plant(e, other, 3000.0, (0.05, 0.0, 0.0), name="Worse")
    got = {a["object"]: a for a in screen([base, other], e.other_objects, -3600, 7200, 5.0)["approaches"][1]}["Worse"]
    assert got["before_km"] > got["miss_km"] + 0.05 and got["new"] is True


def test_case_g_burn_errors_separate_robust_from_nominal():
    r = run()
    small, margin = by_label(r, "Smallest burn"), by_label(r, "Smallest burn, with margin")
    assert small["status"] == "NOMINALLY_FEASIBLE" and small["execution"]["fraction"] < 0.95
    assert margin["status"] == "ROBUSTLY_FEASIBLE" and margin["dv_m_s"] > small["dv_m_s"]
    assert abs(margin["execution"]["fraction"] - margin["execution"]["fraction_first_half"]) < 0.03  # the sample is large enough
    e = S.synthetic(hours_to_tca=8.0, population=0)
    wild = E.assess(e, CHEM, execution=ExecutionError(magnitude=0.8, pointing_deg=40, timing_s=300), **SMALL)
    assert not any(c["status"] == "ROBUSTLY_FEASIBLE" for c in wild["candidates"])


def test_case_h_no_response_works_and_none_is_made_up():
    r = run(hours=1.0)  # the delays alone take longer than this
    assert r["outcome"] == "NO_FEASIBLE_RESPONSE" and r["suggested"] is None and not r["window"]["found"] and r["counts"]["worked"] == 0
    assert [c["label"] for c in r["candidates"]] == ["Best try"] and r["candidates"][0]["status"] == "NOT_FEASIBLE"


def test_a_low_risk_encounter_needs_no_response():
    r = run(miss=8.0)
    assert r["outcome"] == "NO_RESPONSE_NEEDED" and r["level"] == "LOW" and r["candidates"] == []


def test_results_repeat_exactly():
    a, b = (E.assess(S.synthetic(hours_to_tca=4.0, population=20), CHEM, **SMALL) for _ in range(2))
    for d in (a, b):
        d["search"].pop("runtime_s")
    assert a == b


def test_the_screening_finds_what_a_fine_search_finds():
    """Every approach under 600 km found by the fast screening is compared with a search at 2 s steps."""
    e = S.synthetic(hours_to_tca=2.0, population=150, seed=5)
    pb = E.Problem(e, None, Latency(), ExecutionError(), Policy(), Options())
    base = E._path(pb, None, None, 3600)
    got = screen([base], e.other_objects, -7200, 3600, 600.0)["approaches"][0]
    ts = np.arange(-7200, 3601, 2.0)
    P, y, want = base(ts)[:, :3], B.advance(e.other_objects["states"], -7200, 60), []
    D = np.empty((len(ts), 150))
    for k in range(len(ts)):
        D[k] = np.linalg.norm(y[:, :3] - P[k], axis=1)
        y = B.advance(y, 2.0, 1)
    for o in range(150):
        for k in range(1, len(ts) - 1):
            if D[k, o] <= min(D[k - 1, o], D[k + 1, o]) and D[k, o] < 590:
                want.append((f"Synthetic object {o + 1}", ts[k], D[k, o]))
    assert len(want) >= 3
    for name, t, d in want:
        assert any(g["object"] == name and abs(g["t_s"] - t) < 3 and g["miss_km"] <= d + 0.01 for g in got), (name, t, d)


def test_wilson_interval():
    assert E.wilson_low(400, 400) == pytest.approx(400 / (400 + 1.959964**2), rel=1e-6)
    assert E.wilson_low(50, 100) == pytest.approx(0.4038, abs=1e-4)


def test_every_limit_names_its_source():
    p = Policy().to_dict()
    assert all(v["source"] and v["purpose"] for v in p.values())
    assert "nasa.gov" in p["pc_target"]["source"] and "demonstration" in p["separation_km"]["source"]
    assert all("synthetic" in s.provenance for s in PROFILES.values())
    assert math.isclose(CHEM.usable_propellant_kg, 30.0)
