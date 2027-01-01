"""The response-feasibility calculation.

  1. Assess the encounter without a response.
  2. Try a grid of burn times, sizes and directions (two-body + J2, finite burns with changing mass).
  3. Judge every grid point against the constraints. Each failure keeps its reason.
  4. Find the last moment at which any point still works, with its search resolution, and count the delays back from it.
  5. Take a short list, check each independently, sample its execution errors, and look for new encounters.
Only step 5 can make a response "robust"; the coloured map shows step 3 for every point.
The search is a grid: the smallest burn found is the smallest ON THIS GRID (then refined), not a proven global optimum.
"""
from __future__ import annotations

import math
import time
from dataclasses import asdict, replace

import numpy as np

from app.conjunction import assessment as A, covariance as cov
from app.orbital_physics import batch as B
from app.response_feasibility.contracts import DIRECTION_NAMES, DIRECTIONS, Encounter, ExecutionError, Latency, Options, Policy, Spacecraft
from app.response_feasibility.secondary import screen

MODEL_VERSION = "orfe-1.0"
ROBUST, NOMINAL, NOT, UNKNOWN = "ROBUSTLY_FEASIBLE", "NOMINALLY_FEASIBLE", "NOT_FEASIBLE", "INDETERMINATE"
BURN_STEPS = 6
SIGMAS = (0.5, 1.0, 2.0)
SAMPLES, SEED = 400, 2027
# why a point fails, in the order in which the map shows it
REASONS = ("too_late", "no_engine", "propellant", "burn_limit", "orbit_limit", "goal_not_met")


def wilson_low(passed: int, n: int, z: float = 1.959964) -> float:
    p = passed / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


class Problem:
    """One encounter with one spacecraft. Everything is measured in seconds from TCA."""

    def __init__(self, e: Encounter, craft: Spacecraft | None, latency: Latency, execution: ExecutionError, policy: Policy, options: Options):
        self.e, self.craft, self.latency, self.execution, self.policy, self.o = e, craft, latency, execution, policy, options
        self.now = -e.seconds_to_tca
        self.ya = np.array([*e.primary["r_km"], *e.primary["v_km_s"]], float)
        self.yb = np.array([*e.secondary["r_km"], *e.secondary["v_km_s"]], float)
        self.back = B.path(self.ya[:3], self.ya[3:], 0.0, self.now - 60.0)
        self.slew = craft.slew_s if craft else 0.0
        self.delay = sum(s for _, s in latency.stages(self.slew)) if options.latency else 0.0
        self.mass = craft.wet_mass_kg if craft else 1.0
        self.a0 = B.orbit(self.ya[None])[0][0]
        self.C = self.radius = None
        if options.covariance and e.radius_km:
            ca, cb = (cov.check(o.get("covariance_rtn_km"), o.get("covariance_method")) for o in (e.primary, e.secondary))
            if ca["usable"] and cb["usable"]:
                self.C = (cov.to_inertial(ca["matrix"], self.ya[:3], self.ya[3:])[:3, :3] + cov.to_inertial(cb["matrix"], self.yb[:3], self.yb[3:])[:3, :3])
                self.radius = e.radius_km

    # ------------------------------------------------------------- flying
    def finite(self) -> bool:
        return bool(self.o.finite_burn and self.craft and self.craft.thrust_n > 0)

    def fly(self, tb, dv_m_s: np.ndarray, duration=None) -> dict:
        """Fly burns (start tb, RTN velocity change) to the encounter. Returns closest approach, orbit change and mass used."""
        tb, dv_m_s = np.asarray(tb, float), np.atleast_2d(np.asarray(dv_m_s, float))
        size = np.linalg.norm(dv_m_s, axis=1)
        y = np.hstack((np.atleast_2d(self.back(tb)), np.full((len(tb), 1), self.mass)))
        if self.finite():
            u = dv_m_s / np.maximum(size, 1e-15)[:, None]
            length = B.burn_time_s(size, self.mass, self.craft.thrust_n, self.craft.isp_s) if duration is None else duration
            length = np.minimum(length, -tb - 1.0)  # a burn that would outlast the encounter is cut there (and fails its time limit)
            y = B.advance(y, length, BURN_STEPS if length.max() < 900 else 24, self.craft.thrust_n, self.craft.isp_s, u)
        else:
            y[:, 3:6] += B.rtn(y[:, :3], y[:, 3:6], dv_m_s / 1000)
            length = np.zeros(len(tb))
            if self.craft:
                y[:, 6] = self.mass * np.exp(-size / (self.craft.isp_s * B.G0))
        sma, perigee = B.orbit(y)
        left = -(tb + length)
        y = B.advance(y[:, :6], left, B.steps_for(left.max()))
        t, a, b = B.closest(y, np.broadcast_to(self.yb, y.shape))
        d, w = b[:, :3] - a[:, :3], b[:, 3:] - a[:, 3:]
        a_ref = B.orbit(np.atleast_2d(self.back(tb + length)))[0]
        return {"tb": tb, "dv": dv_m_s, "size": size, "length": length, "miss": np.linalg.norm(d, axis=1), "d": d, "w": w, "tca_shift": t, "perigee": perigee,
                "da": sma - a_ref, "used": self.propellant(size)}

    def propellant(self, size):
        return self.mass * (1 - np.exp(-size / (self.craft.isp_s * B.G0))) if self.craft else np.zeros_like(size)

    def pc(self, f: dict, scale: float = 1.0) -> np.ndarray | None:
        return None if self.C is None else A.pc_short(f["d"], f["w"], self.C * scale * scale, self.radius)

    # ------------------------------------------------------------- judging
    def goal(self, f: dict) -> np.ndarray:
        if self.C is None:
            return f["miss"] >= self.policy.separation_km
        return np.all([self.pc(f, s) <= self.policy.pc_target for s in (SIGMAS if self.o.sigma_check else (1.0,))], axis=0)

    def judge(self, f: dict) -> dict[str, np.ndarray]:
        """Constraint name -> passed, for every row."""
        p, c, n = self.policy, self.craft, len(f["tb"])
        yes = np.ones(n, bool)
        out = {"burn_window": (f["tb"] >= self.now + self.delay - 1e-6) & (f["tb"] + f["length"] <= -p.last_burn_end_s)}
        if self.o.resources and c:
            dirs = np.array([any(np.allclose(v / max(s, 1e-15), DIRECTIONS[d], atol=0.2) for d in c.directions) for v, s in zip(f["dv"], f["size"])], bool)
            out["engine"] = yes & (c.thrust_n > 0) & dirs & (self.mass * f["size"] >= c.min_impulse_ns)
            full = B.burn_time_s(f["size"], self.mass, c.thrust_n, c.isp_s) if c.thrust_n > 0 else np.zeros(n)
            out["burn_length"] = full <= c.max_burn_s
            out["propellant"] = f["used"] <= c.usable_propellant_kg
        out["velocity_change"] = f["size"] <= min(p.max_burn_dv_m_s, p.total_dv_m_s) + 1e-9
        out["perigee"] = f["perigee"] >= p.min_perigee_km
        out["orbit_change"] = np.abs(f["da"]) <= p.max_sma_change_km
        out["goal"] = self.goal(f)
        return out


def _reason(c: dict[str, np.ndarray]) -> np.ndarray:
    """-1 where everything passes, else the index in REASONS of the first failure."""
    n = len(c["goal"])
    yes = np.ones(n, bool)
    groups = [c["burn_window"], c.get("engine", yes), c.get("propellant", yes), c.get("burn_length", yes) & c["velocity_change"], c["perigee"] & c["orbit_change"], c["goal"]]
    out = np.full(n, -1)
    for k in range(len(groups) - 1, -1, -1):
        out[~groups[k]] = k
    return out


def _grid(pb: Problem, times, sizes) -> tuple[dict, np.ndarray, list[str]]:
    dirs = [d for d in DIRECTIONS if not (pb.o.resources and pb.craft and pb.craft.directions) or d in pb.craft.directions]
    T, S, D = np.meshgrid(times, sizes, np.arange(len(dirs)), indexing="ij")
    vec = np.array([DIRECTIONS[d] for d in dirs], float)
    f = pb.fly(T.ravel(), vec[D.ravel()] * S.ravel()[:, None])
    return f, _reason(pb.judge(f)).reshape(T.shape), dirs


def independent(pb: Problem, tb: float, dv_m_s) -> dict:
    """The same burn flown again by other code: SciPy's adaptive integrator, the full mass equation in one state vector, and a
    bounded search for the closest approach. Nothing is shared with the batch integrator except the physical constants."""
    from scipy.integrate import solve_ivp
    from scipy.optimize import minimize_scalar

    from app.orbital_physics.numerical import _rhs
    g, size = _rhs(True), float(np.linalg.norm(dv_m_s))
    y = np.asarray(pb.back(np.array([tb])))[0]
    kw = {"method": "DOP853", "rtol": 1e-12, "atol": 1e-11}
    t1 = tb

    def frame(s):
        R, h = s[:3] / math.dist(s[:3], (0, 0, 0)), np.cross(s[:3], s[3:6])
        N = h / math.dist(h, (0, 0, 0))
        return R, np.cross(N, R), N
    if pb.finite():
        c = pb.craft
        u, t1 = np.asarray(dv_m_s) / size, tb + float(B.burn_time_s(size, pb.mass, c.thrust_n, c.isp_s))
        if t1 >= 0:
            return {"ok": False, "detail": "the burn does not end before the encounter"}

        def f(t, s):
            R, T, N = frame(s)
            m = pb.mass - c.thrust_n / (c.isp_s * B.G0) * (t - tb)
            out = g(t, s)
            out[3:6] += (u[0] * R + u[1] * T + u[2] * N) * c.thrust_n / m / 1000
            return out
        y = solve_ivp(f, (tb, t1), y, max_step=60.0, **kw).y[:, -1]
    else:
        R, T, N = frame(y)
        y = np.concatenate((y[:3], y[3:] + (dv_m_s[0] * R + dv_m_s[1] * T + dv_m_s[2] * N) / 1000))
    a = solve_ivp(g, (t1, 120.0), y, dense_output=True, **kw)
    b = solve_ivp(g, (0.0, -120.0), pb.yb, dense_output=True, **kw), solve_ivp(g, (0.0, 120.0), pb.yb, dense_output=True, **kw)
    if not (a.success and b[0].success and b[1].success):
        return {"ok": False, "detail": "the independent integration failed"}
    dist = lambda t: float(np.linalg.norm(a.sol(t)[:3] - b[int(t > 0)].sol(t)[:3]))  # noqa: E731
    r = minimize_scalar(dist, bounds=(-60, 60), method="bounded", options={"xatol": 1e-7})
    return {"ok": True, "miss_km": float(r.fun), "tca_shift_s": float(r.x)}


def sampled(pb: Problem, burns: list[tuple[float, np.ndarray]], samples: int = SAMPLES, seed: int = SEED) -> list[dict]:
    """Repeat each burn with random execution errors, all in one flight. Every burn gets the same random numbers."""
    x, T, V = pb.execution, [], []
    for tb, dv in burns:
        rng, dv = np.random.default_rng(seed), np.asarray(dv, float)
        size = float(np.linalg.norm(dv))
        u = dv / size
        p = np.cross(u, [1.0, 0, 0] if abs(u[0]) < 0.9 else [0, 1.0, 0])
        p /= np.linalg.norm(p)
        tilt = rng.normal(0, math.radians(x.pointing_deg), (samples, 2))
        dirs = u + tilt[:, :1] * p + tilt[:, 1:] * np.cross(u, p)
        dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
        T.append(np.clip(tb + rng.normal(0, x.timing_s, samples), pb.now - 50, -61.0))
        V.append(dirs * (size * np.maximum(1e-6, 1 + rng.normal(0, x.magnitude, samples)))[:, None])
    if not burns:
        return []
    f = pb.fly(np.concatenate(T), np.vstack(V))
    c, pc, out = pb.judge(f), pb.pc(f), []
    ok = c["goal"] & c["perigee"] & c["orbit_change"] & c.get("propellant", True)
    for i in range(len(burns)):
        q = slice(i * samples, (i + 1) * samples)
        k = int(ok[q].sum())
        out.append({"samples": samples, "seed": seed, "passed": k, "fraction": k / samples, "fraction_low_95": wilson_low(k, samples), "fraction_first_half": float(ok[q][:samples // 2].mean()),
                    "miss_km_5_50_95": [float(v) for v in np.percentile(f["miss"][q], (5, 50, 95))],
                    "pc_50_95_max": None if pc is None else [float(v) for v in (*np.percentile(pc[q], (50, 95)), pc[q].max())], "errors": asdict(x)})
    return out


def _stamp(pb: Problem, t: float) -> str:
    from datetime import datetime, timedelta
    return (datetime.fromisoformat(pb.e.tca_utc) + timedelta(seconds=float(t))).isoformat()


def _candidates(pb: Problem, picks: list, near: list, screened: dict | None) -> list[dict]:
    """Judge the short list: all burns fly together, then each is checked on its own, then the survivors are sampled together."""
    if not picks:
        return []
    f = pb.fly([tb for _, tb, _ in picks], [dv for *_, dv in picks])
    judged, pcs = pb.judge(f), [pb.pc(f, s) for s in SIGMAS]
    inds = [independent(pb, tb, dv) for _, tb, dv in picks]
    agree = [i["ok"] and abs(i["miss_km"] - m) * 1000 < max(5.0, 10 * m) for i, m in zip(inds, f["miss"])]
    good = [k for k in range(len(picks)) if agree[k] and all(v[k] for v in judged.values())] if pb.o.execution else []
    mcs = dict(zip(good, sampled(pb, [picks[k][1:] for k in good])))
    return [_candidate(pb, f"R{k + 1}", lab, tb, dv, {n: v[k] for n, v in f.items()}, {n: bool(v[k]) for n, v in judged.items()},
                       None if pb.C is None else [float(p[k]) for p in pcs], inds[k], bool(agree[k]), mcs.get(k), near[k], screened) for k, (lab, tb, dv) in enumerate(picks)]


def _candidate(pb: Problem, cid: str, label: str, tb: float, dv, f: dict, c: dict, pcs, ind: dict, good: bool, mc: dict | None, near: list[dict] | None, screened: dict | None) -> dict:
    pol, craft, get = pb.policy, pb.craft, lambda k: float(f[k])
    size, d = get("size"), max(DIRECTIONS, key=lambda k: float(np.dot(DIRECTIONS[k], dv)))
    length = float(B.burn_time_s(size, pb.mass, craft.thrust_n, craft.isp_s)) if craft and craft.thrust_n > 0 else None
    rows = []

    def row(name, ok, text):
        rows.append({"check": name, "passed": ok, "detail": text})
    row("Enough time", c["burn_window"], f"burn starts {-tb / 3600:.2f} h before the encounter; the delays allow {max(0.0, -(pb.now + pb.delay)) / 3600:.2f} h at the earliest")
    if "engine" in c:
        row("Engine can do it", c["engine"] and c["burn_length"], "no usable engine" if not craft.thrust_n else f"{length:.1f} s of thrust at {craft.thrust_n:g} N (limit {craft.max_burn_s:g} s), {DIRECTION_NAMES[d]}")
        row("Enough propellant", c["propellant"], f"{get('used') * 1000:.1f} g of {craft.usable_propellant_kg * 1000:.0f} g usable")
    row("Burn size", c["velocity_change"], f"{size:.4f} m/s (limit {min(pol.max_burn_dv_m_s, pol.total_dv_m_s):g} m/s)")
    row("Orbit stays usable", c["perigee"] and c["orbit_change"], f"lowest point {get('perigee'):.0f} km (limit {pol.min_perigee_km:g}), orbit height changes {get('da'):+.3f} km (limit {pol.max_sma_change_km:g})")
    if pcs:
        row("Risk low enough", c["goal"], f"collision probability {pcs[1]:.1e} (goal {pol.pc_target:.0e}); {pcs[0]:.1e} and {pcs[2]:.1e} if the uncertainty is half or double")
    else:
        row("Distance large enough", c["goal"], f"{get('miss'):.3f} km (goal {pol.separation_km:g} km); no valid probability can be calculated")
    err = abs(ind["miss_km"] - get("miss")) * 1000 if ind["ok"] else None
    row("Second calculation agrees", good, f"independent integration differs by {err:.3f} m" if ind["ok"] else ind["detail"])
    new = None if near is None else [e for e in near if e.get("new")]
    if pb.o.secondary:
        if new is None:
            row("No new encounter", None, screened["note"] if screened else "not checked")
        else:
            row("No new encounter", not new, "; ".join(f"{e['object']}: {e['miss_km']:.2f} km" + (f" (was {e['before_km']:.2f} km)" if e.get("before_km") else "") for e in new) or f"none under {pol.secondary_km:g} km among {screened['objects']} objects")
    unknown = []
    if craft is None:
        unknown.append("the spacecraft's engine, mass and propellant are not known: only the mathematics of an instant push was tested")
    if pb.o.secondary and new is None:
        unknown.append("new encounters could not be checked")
    if any(r["passed"] is False for r in rows):
        status = NOT
    elif unknown:
        status = UNKNOWN
    elif mc and pb.C is not None and mc["fraction_low_95"] >= pol.robust_fraction:
        status = ROBUST
    else:
        status = NOMINAL
    why = {NOT: "Fails: " + ", ".join(r["check"].lower() for r in rows if r["passed"] is False), UNKNOWN: "Cannot be decided: " + "; ".join(unknown),
           ROBUST: f"Passes every check, and {mc['passed']} of {mc['samples']} tries with burn errors still met the goal" if mc else "",
           NOMINAL: "Passes the checks as calculated" + ("" if not mc else f", but only {mc['fraction'] * 100:.0f} % of tries with burn errors met the goal (need {pol.robust_fraction * 100:.0f} %)"
                    if mc["fraction_low_95"] < pol.robust_fraction else ", but the objects' uncertainty is not known")}[status]
    return {"candidate_id": cid, "label": label, "status": status, "why": why, "burn_start_s": tb, "burn_start_utc": _stamp(pb, tb), "hours_before": -tb / 3600,
            "direction": d, "direction_text": DIRECTION_NAMES[d], "dv_rtn_m_s": [float(v) for v in dv], "dv_m_s": size, "burn_model": "finite" if pb.finite() else "instant",
            "burn_length_s": length if pb.finite() else None, "propellant_g": get("used") * 1000 if craft else None, "miss_km": get("miss"), "tca_shift_s": get("tca_shift"),
            "pc": pcs[1] if pcs else None, "pc_method": A.SHORT if pcs else None, "pc_if_sigma_half_double": [pcs[0], pcs[2]] if pcs else None, "orbit_change_km": get("da"),
            "checks": rows, "independent": {**ind, "difference_m": err, "passed": good}, "execution": mc, "new_encounters": new, "other_encounters": near}


def _smallest(pb: Problem, times: list[float], sizes) -> dict[float, np.ndarray]:
    """Smallest working burn at each time, refined between it and the next smaller (failing) size in the same direction."""
    f, why, dirs = _grid(pb, np.array(times), sizes)
    miss, u, lo, hi = f["miss"].reshape(why.shape), {}, {}, {}
    for k, t in enumerate(times):
        idx = np.argwhere(why[k] == -1)
        if len(idx):
            i, j = min(idx, key=lambda q: (q[0], -miss[k, q[0], q[1]]))
            u[t], lo[t], hi[t] = np.array(DIRECTIONS[dirs[j]], float), sizes[i - 1] if i else sizes[0] * 0.5, sizes[i]
    for _ in range(2 if u else 0):
        s = {t: np.linspace(lo[t], hi[t], 9) for t in u}
        g = (_reason(pb.judge(pb.fly(np.repeat(list(u), 9), np.vstack([u[t] * s[t][:, None] for t in u])))) == -1).reshape(-1, 9)
        for t, good in zip(u, g):
            m = next((m for m in range(9) if good[m:].all()), 8)
            lo[t], hi[t] = s[t][max(0, m - 1)], s[t][m]
    return {t: u[t] * hi[t] for t in u}


def _different(f: dict, ok: np.ndarray, count: int = 14, apart_km: float = 1.5) -> list[int]:
    """Working grid burns, smallest first, whose passing positions lie at least `apart_km` from each other."""
    out: list[int] = []
    for k in np.where(ok)[0][np.argsort(f["size"][ok], kind="stable")]:
        if all(np.linalg.norm(f["d"][k] - f["d"][j]) >= apart_km for j in out):
            out.append(int(k))
            if len(out) == count:
                break
    return out


def assess(e: Encounter, craft: Spacecraft | None, latency: Latency = Latency(), execution: ExecutionError = ExecutionError(), policy: Policy = Policy(),
           options: Options = Options(), n_times: int = 40, n_sizes: int = 12, manual: dict | None = None, wait: dict | None = None) -> dict:
    """The full assessment. `manual`: {"hours_before", "dv_rtn_m_s"} adds one burn of the operator's own. `wait`: {"hours", "sigma_factor", "miss_km"}
    is an explicitly hypothetical new measurement; nothing improves just because time passes."""
    began = time.perf_counter()
    if craft and craft.problems():
        raise ValueError("; ".join(craft.problems()))
    risk = A.assess(e.primary, e.secondary, e.radius_km, e.radius_source) if options.covariance else {"status": "UNAVAILABLE", "value": None, "reason": "uncertainty is switched off"}
    if risk.get("method") == A.MONTE or (risk["status"] == "UNRESOLVED"):  # a slow encounter: the map's fast method does not apply
        options = replace(options, covariance=False)
    pb = Problem(e, craft, latency, execution, policy, options)
    none = pb.fly([-60.0], [[0.0, 0.0, 0.0]]) if not pb.finite() else {"miss": [float(np.linalg.norm(pb.yb[:3] - pb.ya[:3]))]}
    base = {"miss_km": float(none["miss"][0]), "pc": risk["value"], "risk": risk}
    valid_pc = pb.C is not None
    if not valid_pc:
        level, need = "UNKNOWN", base["miss_km"] < policy.separation_km
    else:
        level = "ACT" if risk["value"] > policy.pc_act else "WATCH" if risk["value"] > policy.pc_watch else "LOW"
        need = level == "ACT"
    times = np.linspace(pb.now + 1.0, -max(policy.last_burn_end_s, 60.0) - 60.0, n_times)
    sizes = np.geomspace(0.005, policy.max_burn_dv_m_s, n_sizes)
    f, why, dirs = _grid(pb, times, sizes)
    ok = why == -1
    miss, da = f["miss"].reshape(why.shape), np.abs(f["da"]).reshape(why.shape)
    pc = pb.pc(f).reshape(why.shape) if valid_pc else None
    cells = []
    for i in range(n_times):
        for j in range(n_sizes):
            good = np.where(ok[i, j])[0]
            score = pc[i, j] if valid_pc else -miss[i, j]
            k = int(good[np.argmin(score[good])] if len(good) else np.lexsort((score, -why[i, j]))[0])  # else the direction that got furthest
            cells.append({"t_s": round(float(times[i]), 1), "dv_m_s": float(sizes[j]), "ok": bool(len(good)), "reason": None if len(good) else REASONS[why[i, j, k]], "direction": dirs[k],
                          "miss_km": round(float(miss[i, j, k]), 4), "pc": None if pc is None else float(pc[i, j, k])})
    any_t = ok.any(axis=(1, 2))
    evaluations = f["tb"].size

    # the last workable burn: refine between the last grid time that works and the next one
    window: dict = {"found": bool(any_t.any())}
    if any_t.any():
        k = int(np.where(any_t)[0].max())
        last, res = float(times[k]), 0.0
        if last < -policy.last_burn_end_s:
            lo, hi = times[k], times[k + 1] if k + 1 < n_times else -policy.last_burn_end_s
            for _ in range(2):
                tt = np.linspace(lo, hi, 12)
                g, w, _ = _grid(pb, tt, sizes)
                evaluations += g["tb"].size
                m = int(np.where((w == -1).any(axis=(1, 2)))[0].max(initial=0))
                last, res = float(tt[m]), float(tt[1] - tt[0])
                lo, hi = tt[m], tt[min(m + 1, 11)]
        t, marks = last, []
        stages = latency.stages(pb.slew) if options.latency else []
        for name, sec in reversed(stages):  # back from the burn: turn, send, prepare, [decision], review, assess; the reserve comes off first
            if name == "Reserve":
                t -= sec
        for name, sec in reversed([s for s in stages if s[0] != "Reserve"]):
            t -= sec
            marks.append({"step": name, "latest_start_s": t, "latest_start_utc": _stamp(pb, t), "minutes": sec / 60})
        marks.reverse()
        dec = next((m for m in marks if m["step"] == "Prepare the commands"), None)
        window.update(last_burn_s=last, last_burn_utc=_stamp(pb, last), resolution_s=res, steps=marks, decision_by_s=dec["latest_start_s"] if dec else last,
                      decision_by_utc=_stamp(pb, dec["latest_start_s"] if dec else last), earliest_burn_s=pb.now + pb.delay, time_left_to_decide_s=(dec["latest_start_s"] if dec else last) - pb.now,
                      gaps=bool((~any_t[int(np.where(any_t)[0].min()):k]).any()),
                      meaning="The last moment that works under this model, on this search grid. Not a promise about a real spacecraft.")

    # a short list: smallest at several times, then larger versions so that burn errors are covered
    picks: list[tuple[str, float, np.ndarray]] = []
    good_t = np.where(any_t)[0]
    if not need:
        good_t = good_t[:0]  # nothing to avoid: only the operator's own burn, if any, is examined
    if len(good_t):
        effort = [int(np.where(ok[q].any(axis=1))[0][0]) for q in good_t]
        at = {float(times[q]) for q in (good_t[0], good_t[len(good_t) // 2], good_t[int(np.argmin(effort))])} | {window["last_burn_s"]}
        small = _smallest(pb, sorted(at), sizes)
        order = sorted(small, key=lambda t: float(np.linalg.norm(small[t])))
        labels = {max(small): "Latest burn", min(small): "Earliest burn"}
        labels[order[0]] = "Smallest burn"
        cap, larger = min(policy.max_burn_dv_m_s, policy.total_dv_m_s), {}
        tries = [(t, small[t] * m) for t in order for m in (1.1, 1.25, 1.5, 2.0) if np.linalg.norm(small[t]) * m <= cap] if options.execution else []
        if tries:
            fine = np.all(list(pb.judge(pb.fly([t for t, _ in tries], [v for _, v in tries])).values()), axis=0)
            for (t, v), q, ok_ in zip(tries, sampled(pb, tries, samples=120), fine):
                if ok_ and q["passed"] == q["samples"]:
                    larger.setdefault(t, v)
        for t in order:
            picks.append((labels.get(t, "Middle option"), t, small[t]))
            if t in larger:
                picks.append((f"{labels.get(t, 'Middle option')}, with margin", t, larger[t]))
    elif not need:
        pass
    else:  # show the best try, so that the reasons can be read
        k = int(np.argmin(f["miss"] * 0 + (pc.ravel() if valid_pc else -f["miss"])))
        picks.append(("Best try", float(f["tb"][k]), f["dv"][k]))
    if manual:
        tb = -float(manual["hours_before"]) * 3600
        dv = np.array([float(x) for x in manual["dv_rtn_m_s"]])
        if not (pb.now <= tb <= -60) or not np.isfinite(dv).all() or not 1e-6 < np.linalg.norm(dv) <= 50:
            raise ValueError("your burn must start between now and one minute before the encounter, with a size above 0 and up to 50 m/s")
        picks.append(("Your own burn", tb, dv))
    screened, near = None, [None] * len(picks)
    if options.secondary and picks:
        ends = policy.secondary_hours_after * 3600
        paths = [_path(pb, None, None, ends)] + [_path(pb, tb, dv, ends) for _, tb, dv in picks]
        screened = screen(paths, e.other_objects, min(tb for _, tb, _ in picks), ends, policy.secondary_km)
        if screened["available"]:
            near = screened["approaches"][1:]
            if len(good_t) and all(any(a["new"] for a in n) for n in near):
                # every first choice runs into something else: look for escape routes that lead somewhere different before giving up
                other = _different(f, why.ravel() == -1)
                more = [("Another way out", float(f["tb"][k]), f["dv"][k]) for k in other]
                if more:
                    s2 = screen([paths[0]] + [_path(pb, tb, dv, ends) for _, tb, dv in more], e.other_objects, min(tb for _, tb, _ in more), ends, policy.secondary_km)
                    clear = [(q, n) for q, n in zip(more, s2["approaches"][1:]) if not any(a["new"] for a in n)][:4]
                    screened["second_search"] = {"tried": len(more), "clear": sum(not any(a["new"] for a in n) for n in s2["approaches"][1:])}
                    picks, near = picks + [q for q, _ in clear], near + [n for _, n in clear]
    cands = _candidates(pb, picks, near, screened)
    robust_t = [c["burn_start_s"] for c in cands if c["status"] == ROBUST]
    window["last_robust_s"] = max(robust_t) if robust_t else None  # among the listed responses
    ranked = [c for c in cands if c["status"] == ROBUST] or [c for c in cands if c["status"] == NOMINAL]
    suggested = min(ranked, key=lambda c: c["dv_m_s"])["candidate_id"] if ranked else None  # the smallest push that passes everything
    if not need and valid_pc:
        outcome, text = "NO_RESPONSE_NEEDED", f"The collision probability is {risk['value']:.1e}, below the level that calls for a response ({policy.pc_act:.0e})."
    elif not need:
        outcome, text = "INSUFFICIENT_INFORMATION", f"The objects pass {base['miss_km']:.1f} km apart, but no valid collision probability can be calculated: {risk.get('reason', '')}"
    elif any(c["status"] == ROBUST for c in cands):
        outcome, text = ROBUST, "At least one response passes every check, including burn errors. It needs operator review."
    elif any(c["status"] == NOMINAL for c in cands):
        outcome, text = NOMINAL, "A response works as calculated, but it is not shown to hold up under every uncertainty. It needs operator review."
    elif any(c["status"] == UNKNOWN for c in cands):
        outcome, text = UNKNOWN, next(c["why"] for c in cands if c["status"] == UNKNOWN) + "."
    else:
        outcome, text = "NO_FEASIBLE_RESPONSE", "No response that passes the checks was found under these assumptions." + (
            f" {int(ok.sum())} of the tried burns avoid this object, but those examined closely lead to another encounter." if ok.any() and screened and screened["available"] and all(any(a["new"] for a in n or []) for n in near) else "")
    missing = [] if risk["status"] == "COMPUTED" else [risk.get("reason", "no valid collision probability")]
    if craft is None:
        missing.append("Spacecraft mass, engine and propellant")
    if options.secondary and picks and not (screened and screened["available"]):
        missing.append("Orbits of other objects")
    counts = {r: int((why == i).sum()) for i, r in enumerate(REASONS)}
    return {"model_version": MODEL_VERSION, "outcome": outcome, "summary": text, "encounter": {
                "source_id": e.source_id, "provenance": e.provenance, "tca_utc": e.tca_utc, "reference_epoch": "TCA; every time is seconds from it", "seconds_to_tca": e.seconds_to_tca,
                "primary": {k: v for k, v in e.primary.items()}, "secondary": {k: v for k, v in e.secondary.items()}, "provider_pc": e.provider_pc, "hard_body_radius_km": e.radius_km,
                "hard_body_radius_source": e.radius_source, "data_age_h": e.data_age_h, "notes": e.notes},
            "level": level, "response_needed": need, "no_action": base, "wait": _wait(pb, wait, base) if wait else None, "goal": "collision probability" if valid_pc else "distance",
            "envelope": {"times_s": [round(float(t), 1) for t in times], "sizes_m_s": [float(s) for s in sizes], "cells": cells, "directions": dirs,
                         "note": "Each square shows the best direction at that time and size. The map tests the nominal burn"
                                 + (" and half and double uncertainty" if valid_pc and options.sigma_check else "") + "; burn errors and new encounters are tested for the listed responses only."},
            "counts": {"tried": int(why.size), "worked": int(ok.sum()), "failed_by": counts}, "window": window, "candidates": cands, "suggested": suggested,
            "secondary": None if screened is None else {k: v for k, v in screened.items() if k != "approaches"} | {"unchanged_orbit": screened["approaches"][0]},
            "missing": missing, "spacecraft": None if craft is None else {**asdict(craft), "usable_propellant_kg": craft.usable_propellant_kg},
            "latency": {**asdict(latency), "total_min": pb.delay / 60}, "execution_error": asdict(execution), "policy": policy.to_dict(), "options": asdict(options),
            "search": {"method": "grid, then subdivision of time and size", "global_optimum": False, "evaluations": evaluations, "seed": SEED, "runtime_s": round(time.perf_counter() - began, 2)},
            "force_model": B.FORCE_MODEL, "disclaimer": "Research simulation for operator review. Not a flight recommendation; no spacecraft is commanded."}


def _path(pb: Problem, tb: float | None, dv, end: float):
    """One trajectory as a function of time, unchanged before the burn."""
    if getattr(pb, "after", None) is None:
        pb.after = B.path(pb.ya[:3], pb.ya[3:], 0.0, end + 120)
    after = pb.after
    base = lambda t: np.where((np.asarray(t) > 0)[:, None], after(np.maximum(t, 0)), pb.back(np.minimum(t, 0)))  # noqa: E731
    if tb is None:
        return base
    size = float(np.linalg.norm(dv))
    y = np.hstack((pb.back(np.array([tb])), [[pb.mass]]))
    t1 = tb
    if pb.finite():
        sec = float(B.burn_time_s(size, pb.mass, pb.craft.thrust_n, pb.craft.isp_s))
        y, t1 = B.advance(y, sec, 48, pb.craft.thrust_n, pb.craft.isp_s, np.array([dv]) / size), tb + sec
    else:
        y[:, 3:6] += B.rtn(y[:, :3], y[:, 3:6], np.array([dv]) / 1000)
    new = B.path(y[0, :3], y[0, 3:6], t1, end + 120)
    # during a long burn the unchanged path is used: the difference there is still metres to a few hundred metres
    return lambda t: np.where((np.asarray(t) >= t1)[:, None], new(np.maximum(t, t1)), base(np.asarray(t)))


def _wait(pb: Problem, w: dict, base: dict) -> dict:
    """What a hypothetical new measurement would say. The new miss distance and uncertainty are the user's assumptions."""
    hours, k, miss = float(w.get("hours", 0)), float(w.get("sigma_factor", 1)), w.get("miss_km")
    if not 0 <= hours * 3600 < pb.e.seconds_to_tca or not 0.05 <= k <= 20:
        raise ValueError("waiting must end before the encounter, and the uncertainty factor must lie between 0.05 and 20")
    d = pb.yb[:3] - pb.ya[:3]
    if miss is not None and np.linalg.norm(d) > 1e-9:
        d = d / np.linalg.norm(d) * float(miss)
    elif miss is not None:
        n = np.cross(pb.yb[3:] - pb.ya[3:], pb.ya[:3])
        d = n / np.linalg.norm(n) * float(miss)
    pc = None if pb.C is None else float(A.pc_short(d, pb.yb[3:] - pb.ya[3:], pb.C * k * k, pb.radius)[0])
    return {"hours": hours, "sigma_factor": k, "assumed_miss_km": float(np.linalg.norm(d)), "pc_now": base["pc"], "pc_then": pc,
            "text": "Without a valid covariance the value of waiting cannot be calculated." if pc is None else
            ("If the new data looked like this, the risk would be lower." if pc < (base["pc"] or 0) else "If the new data looked like this, the risk would be higher."),
            "assumption": "HYPOTHETICAL: you chose the new distance and uncertainty. Time alone improves nothing."}
