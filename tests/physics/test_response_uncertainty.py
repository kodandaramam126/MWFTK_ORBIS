"""The uncertainty after a burn, against direct sampling: thousands of complete flights with random state and burn errors."""
import math

import numpy as np
import pytest

from app.conjunction import covariance as cov
from app.orbital_physics import batch as B
from app.response_feasibility import engine as E, scenarios as S
from app.response_feasibility.contracts import PROFILES, ExecutionError, Latency, Options, Policy
from app.response_feasibility.uncertainty import gravity_gradient, state_maps


def problem(craft="SYN-CHEM", hours=12.0):
    return E.Problem(S.synthetic(hours_to_tca=hours, population=0), PROFILES[craft], Latency(), ExecutionError(), Policy(), Options())


def sigma(pb, C):
    ax = cov.rtn_axes(pb.ya[:3], pb.ya[3:])
    return np.sqrt(np.diag(ax.T @ C @ ax)) * 1000


def fly_errors(pb, tb, dv, n, burn_errors, seed=4):
    rng, x, dv = np.random.default_rng(seed), pb.execution, np.asarray(dv, float)
    start = rng.multivariate_normal(pb.ya, pb.Ca, n, method="eigh")
    size, V, t = np.linalg.norm(dv), np.tile(dv, (n, 1)), np.full(n, tb)
    if burn_errors:
        u = dv / size
        p = np.cross(u, [1.0, 0, 0] if abs(u[0]) < 0.9 else [0, 1.0, 0])
        p /= np.linalg.norm(p)
        g = rng.normal(0, math.radians(x.pointing_deg), (n, 2))
        V = (u + g[:, :1] * p + g[:, 1:] * np.cross(u, p)) * size * (1 + rng.normal(0, x.magnitude, (n, 1)))
        t = tb + rng.normal(0, x.timing_s, n)
    y = B.advance(start, t, B.steps_for(tb))
    return np.cov(pb.to_tca(t, V, y)[0][:, :3].T)


def test_gravity_gradient_is_the_derivative():
    r = np.array([4000.0, -3500.0, 4300.0])
    num = np.column_stack([(B.gravity((r + h)[None])[0] - B.gravity((r - h)[None])[0]) / 2e-2 for h in np.eye(3) * 1e-2])
    assert np.allclose(gravity_gradient(r), num, rtol=1e-6, atol=1e-13)


@pytest.mark.parametrize("t,dv", [(-40000.0, (0, 0.05, 0)), (-20000.0, (0.05, 0, 0)), (-3000.0, (0, 0, 0.05))])
def test_sensitivity_predicts_the_displacement_of_a_small_push(t, dv):
    pb = problem()
    inst = E.Problem(pb.e, None, Latency(), ExecutionError(), Policy(), Options())
    moved = inst.to_tca(np.array([t]), np.array([dv], float))[0][0, :3] - pb.ya[:3]
    assert np.linalg.norm(pb.carrier.at(t)[0] @ np.array(dv) / 1000 - moved) < 0.01 * np.linalg.norm(moved)


def test_without_a_burn_the_uncertainty_comes_back_unchanged():
    pb = problem()
    M = state_maps(pb, [(-30000.0, np.array([0, 1e-9, 0]))])[0]
    assert np.allclose(M[:, :3], np.eye(3), atol=1e-3) and np.allclose(M[:, 3:] * 1e-4, 0, atol=1e-3)


@pytest.mark.parametrize("craft,tb,dv", [("SYN-CHEM", -40000.0, (0, 0.5, 0)), ("SYN-CHEM", -3600.0, (-0.6, 0, 0)), ("SYN-CHEM", -36000.0, (0, 0, 0.4)), ("SYN-ELEC", -40000.0, (0, 0.3, 0))])
def test_post_burn_covariance_matches_direct_sampling(craft, tb, dv):
    pb = problem(craft)
    dv = np.array(dv, float)
    M = state_maps(pb, [(tb, dv)])[0]
    state = M @ pb.Ca @ M.T
    assert sigma(pb, state) == pytest.approx(sigma(pb, fly_errors(pb, tb, dv, 3000, False)), rel=0.06)
    f = pb.fly([tb], [dv])
    total = sigma(pb, state + f["C_burn"][0])
    assert total == pytest.approx(sigma(pb, fly_errors(pb, tb, dv, 3000, True)), rel=0.06)


def test_burn_errors_matter_more_than_the_change_of_the_state_error():
    """Why this was needed: for 0.5 m/s, 10 h early, the along-track sigma grows from 100 m to more than 500 m."""
    pb = problem()
    f = pb.fly([-36000.0], [(0, 0.5, 0)])
    assert sigma(pb, pb.Ca[:3, :3])[1] == pytest.approx(100, rel=0.01)
    assert sigma(pb, pb.Ca[:3, :3] + f["C_burn"][0])[1] > 500
    assert pb.pc(f)[0] >= 0 and pb.pc(f, burn_known=True)[0] <= 1


# ------------------------------------------------------------------ robustness, slow encounters, long burns, deadlines
SMALL = {"n_times": 14, "n_sizes": 8}
CHEM = PROFILES["SYN-CHEM"]


def test_every_try_meets_every_constraint():
    """A burn close to a limit passes as planned, but its tries do not: each limit is now applied to each try."""
    pb = problem()
    size = lambda **k: E.Problem(pb.e, CHEM, Latency(), ExecutionError(), Policy(**k), Options())  # noqa: E731
    burn = [(-20000.0, np.array([0, 0.1, 0]))]
    assert E.sampled(pb, burn)[0]["fraction"] == 1.0
    capped = E.sampled(size(max_burn_dv_m_s=0.1005), burn)[0]
    assert 0.5 < capped["fraction"] < 0.85 and set(capped["failed_by"]) == {"velocity_change"}
    early = [(pb.now + pb.delay + 1.0, np.array([0, 0.1, 0]))]  # one second after the first allowed moment; timing error 2 s
    assert set(E.sampled(pb, early)[0]["failed_by"]) == {"burn_window"}
    assert {"burn_window", "engine", "burn_length", "propellant", "velocity_change", "perigee", "orbit_change", "goal"} <= set(E.sampled(pb, burn)[0]["checked"])


def test_tries_are_compared_with_other_objects():
    """An object about 1.15 km from the planned path passes the planned check (limit 1 km); some of the scattered tries come closer."""
    pb = problem()
    burn = (-36000.0, np.array([0, 0.3, 0]))
    S.plant(pb.e, E._path(pb, *burn, 6 * 3600.0), 3600.0, (0.0, 1.5, 0.0))
    planned = E.screen([E._path(pb, None, None, 21600.0), E._path(pb, *burn, 21600.0)], pb.e.other_objects, burn[0], 21600.0, 1.0)["approaches"][1]
    assert planned == []
    q = E.sampled(pb, [burn], others=pb.e.other_objects)[0]
    assert q["state_error_sampled"] and 0 < q["failed_by"]["other_objects"] < q["samples"]
    # the same share, counted directly: complete flights of every try, compared with the object at that moment
    T, V = E._draw(pb, [burn], q["samples"], q["seed"])
    x0 = pb.ya + np.random.default_rng(q["seed"] + 1).multivariate_normal(np.zeros(6), pb.Ca, q["samples"], method="eigh")
    y = B.advance(pb.to_tca(T, V, B.advance(x0, T, B.steps_for(T.min())))[0], 3600.0, 20)
    o = B.advance(pb.e.other_objects["states"], 3600.0, 20)
    _, a, b = B.closest(y, np.tile(o, (len(y), 1)))
    assert q["failed_by"]["other_objects"] == int((np.linalg.norm(b[:, :3] - a[:, :3], axis=1) < 1.0).sum())


def test_slow_encounter_is_undecided_and_a_distance_never_replaces_the_risk():
    e = S.synthetic(miss_km=0.02, hours_to_tca=8.0, population=20)
    v = np.array(e.primary["v_km_s"])
    e.secondary["v_km_s"] = (v + 0.002 * cov.rtn_axes(e.primary["r_km"], v)[:, 2]).tolist()  # 2 m/s apart instead of kilometres a second
    r = E.assess(e, CHEM, **SMALL)
    assert r["no_action"]["pc"] is not None and "Monte Carlo" in r["no_action"]["risk"]["method"] and r["level"] == "ACT"
    assert r["response_risk"] == "RESPONSE_RISK_UNSUPPORTED" and r["outcome"] == "INDETERMINATE"
    assert all(c["status"] in ("INDETERMINATE", "NOT_FEASIBLE") for c in r["candidates"]) and r["suggested"] is None
    assert any("AFTER a burn" in m for m in r["missing"])


def test_the_path_is_continuous_through_a_long_burn():
    pb = problem("SYN-ELEC")
    tb, dv = -30000.0, np.array([0, 0.4, 0])
    f, base = E._path(pb, tb, dv, 3600.0), E._path(pb, None, None, 3600.0)
    length = float(B.burn_time_s(0.4, 200.0, 0.015, 1500.0))
    t = np.linspace(tb - 30, tb + length + 30, 1600)
    y, h = f(t), t[1] - t[0]
    jump = np.linalg.norm(y[1:, :3] - y[:-1, :3] - (y[1:, 3:6] + y[:-1, 3:6]) * h / 2, axis=1)
    assert jump.max() < 1e-3  # km: no step anywhere (before: 3.3 km at the end of the burn)
    mid = np.array([tb + length / 2])
    want = B.advance(np.hstack((pb.back(np.array([tb])), [[200.0]])), length / 2, 40, 0.015, 1500.0, np.array([[0, 1.0, 0]]))
    assert np.linalg.norm(f(mid)[0, :3] - want[0, :3]) * 1e6 < 50 and np.linalg.norm(f(mid)[0, :3] - base(mid)[0, :3]) > 0.3  # mm; km


def test_an_object_met_during_a_long_burn_is_found():
    pb = problem("SYN-ELEC")
    tb, dv, end = -30000.0, np.array([0, 0.4, 0]), 3600.0
    length = float(B.burn_time_s(0.4, 200.0, 0.015, 1500.0))
    path = E._path(pb, tb, dv, end)
    S.plant(pb.e, path, tb + 0.95 * length, (0.1, 0.0, 0.0))
    got = E.screen([E._path(pb, None, None, end), path], pb.e.other_objects, tb, end, 1.0)["approaches"]
    assert got[1] and got[1][0]["new"] and got[1][0]["miss_km"] < 0.2 and got[1][0]["t_s"] < tb + length


@pytest.mark.parametrize("craft", ["SYN-CHEM", "SYN-ELEC"])
def test_planned_and_robust_deadlines_are_separate(craft):
    r = E.assess(S.synthetic(hours_to_tca=8.0, population=20), PROFILES[craft], **SMALL)
    w, good = r["window"], [c for c in r["candidates"] if c["status"] == "ROBUSTLY_FEASIBLE"]
    assert w["robust"]["last_burn_s"] == max(c["burn_start_s"] for c in good) <= w["last_burn_s"]
    assert w["robust"]["decision_by_s"] <= w["decision_by_s"]
    assert w["last_burn_s"] - w["decision_by_s"] == pytest.approx(w["robust"]["last_burn_s"] - w["robust"]["decision_by_s"])
    for c in good:
        assert c["sigma_m"]["carried"] and c["sigma_m"]["after"] >= c["sigma_m"]["before"] * 0.95


def test_position_only_covariance_can_never_be_robust():
    e = S.synthetic(hours_to_tca=8.0, population=20)
    e.primary["covariance_rtn_km"] = [row[:3] for row in e.primary["covariance_rtn_km"][:3]]
    r = E.assess(e, CHEM, **SMALL)
    assert r["goal"] == "collision probability" and r["window"]["robust"] is None
    assert not any(c["status"] == "ROBUSTLY_FEASIBLE" for c in r["candidates"]) and any(k["check"] == "Uncertainty carried through the burn" and k["passed"] is None for k in r["candidates"][0]["checks"])


def test_gcrf_states_are_turned_into_j2000():
    from app.orbital_physics.frames import GCRF_TO_J2000, to_j2000
    assert np.allclose(GCRF_TO_J2000 @ GCRF_TO_J2000.T, np.eye(3), atol=1e-15)
    # IERS Conventions 2010, eq. 5.33 area: the bias matrix to first order
    assert np.allclose(GCRF_TO_J2000, [[1, -7.078279744e-8, 8.056148940e-8], [7.078279478e-8, 1, 3.306040884e-8], [-8.056149173e-8, -3.306040316e-8, 1]], atol=1e-13)
    assert to_j2000("EME2000", [1, 2, 3]) == [[1.0, 2.0, 3.0]] and 0.1 < np.linalg.norm(np.subtract(to_j2000("GCRF", [7000, 0, 0])[0], [7000, 0, 0])) * 1000 < 1.5
    with pytest.raises(ValueError, match="ITRF"):
        to_j2000("ITRF", [1, 2, 3])
