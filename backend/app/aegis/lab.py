"""One laboratory experiment: the same hypothetical encounter answered by every available strategy.

1. The encounter is defined at the time of closest approach and both objects are integrated backwards to "now".
2. Each strategy is SIZED with linear relative motion (Clohessy-Wiltshire), then FLOWN by full numerical integration.
   Every number reported comes from the flown trajectory.
3. Risk is the 2-D collision probability from the assumed uncertainties and the exposed area.
4. The selector ranks only strategies that meet the target with mature technology. It may conclude that nothing works.
"""
from __future__ import annotations

import math
import time

import numpy as np

from app.aegis import physics as ph
from app.aegis.catalogue import OTHERS, SELECTABLE, THRUSTERS, TRACKABLE_M
from app.environment import ephemeris as eph
from app.environment.illumination import AU_KM, intervals, visible_fraction
from app.orbital_physics.collision_probability import collision_probability
from app.orbital_physics.twobody import MU_EARTH, R_EARTH, circular_state, orbital_summary

LAST: dict | None = None  # the latest experiment on this server, so that LLUVIA can explain it
EPOCH = "2026-12-22T00:00:00Z"
JD0 = 2461396.5
AXES = {"+T": (0, 1, 0), "-T": (0, -1, 0), "+R": (1, 0, 0), "-R": (-1, 0, 0), "+N": (0, 0, 1), "-N": (0, 0, -1)}
AXIS_WORDS = {"+T": "forwards", "-T": "backwards", "+R": "away from the Earth", "-R": "towards the Earth", "+N": "sideways (left of travel)", "-N": "sideways (right of travel)"}
EXEC_ERROR = {"thrust": 0.03, "abep": 0.25, "drag": 0.25}  # 1-sigma error of the achieved displacement, as a fraction (assumed)
MIN_PERIGEE_KM = 160.0
POST_S = 5400.0  # fly on after the encounter, so that new close approaches are seen
WEIGHTS = {"risk": 1.0, "propellant": 1.0, "energy": 1.0, "disruption": 1.0, "orbit_change": 1.0}


def costs(enc, s: dict) -> dict:
    """What a strategy costs, on fixed scales, so that a trivial difference stays trivial and adding a strategy never reorders the rest."""
    p = enc.p
    return {"risk": s["pc"] / p["target_pc"],  # share of the allowed risk that remains
            "propellant": 2 * s["propellant_g"] / 1000 * p["threats_per_year"] / p["propellant_kg"] if s["propellant_g"] else 0.0,  # share of the tank per year, out and back
            "energy": s["energy_wh"] / (0.3 * p["battery_wh"]),  # share of the usable battery
            "disruption": s["action_h"],  # hours of interrupted work
            "orbit_change": abs(s["delta_a_km"])}  # km of altitude shift


class Encounter:
    """The baseline: what happens if nothing is done."""

    def __init__(self, p: dict):
        self.p = p
        self.tca = p["warning_h"] * 3600.0
        a = R_EARTH + p["altitude_km"]
        self.n = math.sqrt(MU_EARTH / a ** 3)
        jd = JD0 + self.tca / 86400
        self.sun_km = -eph.heliocentric_au("earth", jd) * AU_KM
        raan = self._raan()
        u = 40.0
        if p["long_eclipse"]:  # the spacecraft enters the shadow at the moment a manoeuvre could first begin
            r, v = circular_state(p["altitude_km"], p["inclination_deg"], raan, 0.0)
            b, s = ph.rtn_basis(r, v), -self.sun_km
            entry = math.degrees(math.atan2(s @ b[1], s @ b[0])) - math.degrees(math.asin(R_EARTH / a))
            u = entry + math.degrees(self.n * max(0.0, self.tca - p["reaction_h"] * 3600))
        r, v = circular_state(p["altitude_km"], p["inclination_deg"], raan, u)
        self.basis = ph.rtn_basis(r, v)
        miss = np.array(p["miss_rtn_m"]) / 1000
        th = math.radians(p["crossing_angle_deg"])
        speed = np.linalg.norm(v)
        self.r_deb = np.array(r) + miss @ self.basis
        self.v_deb = speed * (math.cos(th) * self.basis[1] + math.sin(th) * self.basis[2])
        self.aom = p["area_nominal_m2"] / p["mass_kg"]
        self.aom_deb = math.pi / 4 * p["debris_diameter_m"] ** 2 / p["debris_mass_kg"]
        self.f = p["density_factor"]
        end = self.tca + POST_S
        self.sat = self._both_ways((r, v), self.aom, end)
        self.deb = self._both_ways((self.r_deb, self.v_deb), self.aom_deb, end)
        self.nominal = ph.closest(self.sat, self.deb, self.tca)
        self.tracked = p["debris_diameter_m"] >= TRACKABLE_M

    def _raan(self) -> float:
        """Node that gives the longest eclipses (Sun closest to the orbit plane) or the shortest."""
        s, i = self.sun_km / np.linalg.norm(self.sun_km), math.radians(self.p["inclination_deg"])
        O = np.radians(np.arange(0, 360, 1.0))
        beta = np.abs(np.sin(O) * math.sin(i) * s[0] - np.cos(O) * math.sin(i) * s[1] + math.cos(i) * s[2])
        return float(np.argmin(beta) if self.p["long_eclipse"] else np.argmax(beta))

    def _both_ways(self, state, aom, end):
        parts = ph.propagate(state, self.tca, end, aom, self.f).pieces
        if self.tca > 0:
            parts = ph.propagate(state, self.tca, 0.0, aom, self.f).pieces + parts
        return ph.Trajectory(parts)

    def sunlight(self, ts):
        return visible_fraction(self.sat.states(ts)[:, :3], self.sun_km)

    def sunlight_grid(self, ts):
        """The same, read from one 20 s grid: enough for the battery, and shared by every start time and thruster."""
        if not hasattr(self, "_sun"):
            t = np.arange(0.0, self.tca + 40, 20.0)
            self._sun = t, self.sunlight(t)
        return np.interp(ts, *self._sun)

    def sigma(self, displacement_km: float = 0.0, error: float = 0.0):
        s = np.array(self.p["sigma_sat_rtn_m"]) / 1000
        return tuple(np.sqrt(s ** 2 + np.array([0, (error * displacement_km) ** 2, 0])))

    def hard_body_km(self, area_m2: float) -> float:
        return (math.sqrt(area_m2 / math.pi) + self.p["debris_diameter_m"] / 2) / 1000

    def pc(self, ca: dict, area: float, displacement_km: float = 0.0, error: float = 0.0) -> float | None:
        s, d = ca["sat"], ca["deb"]
        return collision_probability(tuple(s[:3]), tuple(s[3:]), tuple(d[:3]), tuple(d[3:]), self.sigma(displacement_km, error),
                                     tuple(np.array(self.p["sigma_debris_rtn_m"]) / 1000), self.hard_body_km(area))["value"]

    # ---- fast risk for many displacements at once: uniform density over the small hard-body disc
    def plane(self):
        s, d = self.nominal["sat"], self.nominal["deb"]
        dv = d[3:] - s[3:]
        z = dv / np.linalg.norm(dv)
        x = np.cross(z, [1.0, 0, 0] if abs(z[0]) < 0.9 else [0, 1.0, 0])
        x /= np.linalg.norm(x)
        P = np.stack([x, np.cross(z, x)])
        Bs, Bd = ph.rtn_basis(s[:3], s[3:]), ph.rtn_basis(d[:3], d[3:])
        C = Bs.T @ np.diag(np.square(self.sigma())) @ Bs + Bd.T @ np.diag(np.square(np.array(self.p["sigma_debris_rtn_m"]) / 1000)) @ Bd
        return P @ Bs.T, P @ (d[:3] - s[:3]), P @ C @ P.T

    def fast_pc(self, shift_rtn: np.ndarray, area: float, error: float) -> np.ndarray:
        M, m0, C = self._plane = getattr(self, "_plane", None) or self.plane()
        m = m0 - shift_rtn @ M.T
        t = M[:, 1]
        e2 = (error * np.linalg.norm(shift_rtn, axis=-1)) ** 2
        c00, c01, c11 = C[0, 0] + e2 * t[0] ** 2, C[0, 1] + e2 * t[0] * t[1], C[1, 1] + e2 * t[1] ** 2
        det = c00 * c11 - c01 ** 2
        q = (c11 * m[..., 0] ** 2 - 2 * c01 * m[..., 0] * m[..., 1] + c00 * m[..., 1] ** 2) / det
        return np.minimum(1.0, self.hard_body_km(area) ** 2 / 2 / np.sqrt(det) * np.exp(-q / 2))


def _blank(key: str, meta: dict) -> dict:
    return {"id": key, "name": meta["name"], "maturity": meta["status"], "source": meta.get("source"), "outcome": "not_possible", "reasons": [], "pc": None, "miss_km": None,
            "delta_v_m_s": 0.0, "propellant_g": 0.0, "propellant_left_kg": None, "energy_wh": 0.0, "action_h": 0.0, "start_h": None, "direction": None, "delta_a_km": 0.0,
            "displacement_rtn_m": [0.0, 0.0, 0.0], "secondary": None, "intervals_h": [], "detail": {}}


def _outcome(pc, pc0, target) -> str:
    return "meets_target" if pc <= target else "reduces_risk" if pc < 0.9 * pc0 else "no_benefit"


def _runs(mask: np.ndarray, t0: float, dt: float, stop: float) -> list[tuple[float, float]]:
    """Intervals where mask is true, cut at time `stop`."""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], mask.astype(np.int8), [0]))))
    return [(t0 + a * dt, min(stop, t0 + b * dt)) for a, b in zip(edges[::2], edges[1::2]) if t0 + a * dt < stop - 1e-9]


def size(enc: Encounter, accel_m_s2: float, axes, starts, error: float, area: float, goal: float, max_on_s: float, mask_for=None) -> dict | None:
    """Shortest action that brings the linear-model risk to `goal`, over start times and directions; if none does, the action with
    the lowest risk. mask_for(start) -> (step, running mask) says when the thruster can run."""
    best = None
    for start in starts:
        lead = enc.tca - start
        if lead <= 0:
            continue
        dt = min(60.0, max(0.02, 0.002 / accel_m_s2))
        steps = int(min(3000, math.ceil(lead / dt)))
        if mask_for is None:
            if steps * dt > max_on_s:
                steps = max(1, math.ceil(max_on_s / dt))
            elif steps == 3000:
                dt = min(lead, max_on_s) / 3000
        else:
            dt = lead / steps
        tau = lead - dt * (np.arange(steps) + 0.5)
        on = np.ones(steps)
        if mask_for is not None:
            m_step, mask, _ = mask_for(start)
            on = mask[np.minimum((np.arange(steps) + 0.5) * dt // m_step, len(mask) - 1).astype(int)].astype(float)
        on_time = np.cumsum(on) * dt
        on = np.where(on_time <= max_on_s + dt, on, 0.0)
        pulses = np.cumsum(ph.response(enc.n, tau) * (on * accel_m_s2 / 1000 * dt)[:, None, None], axis=0)
        for name in axes:
            shift = pulses @ np.array(AXES[name], float)
            pc = enc.fast_pc(shift, area, error)
            hit = np.flatnonzero(pc <= goal)
            k = int(hit[0]) if len(hit) else int(np.argmin(pc))
            used, here, risk = min(on_time[k], max_on_s), shift[k], float(pc[k])
            if len(hit) and on[k]:  # the exact moment inside the step
                before, lo, hi = shift[k - 1] if k else np.zeros(3), 0.0, 1.0
                for _ in range(12):
                    mid = (lo + hi) / 2
                    lo, hi = (lo, mid) if enc.fast_pc(before + mid * (shift[k] - before), area, error) <= goal else (mid, hi)
                used, here = on_time[k] - dt * (1 - hi), before + hi * (shift[k] - before)
                risk = float(enc.fast_pc(here, area, error))
            cand = {"start": start, "axis": name, "on_s": float(min(used, max_on_s)), "ok": bool(len(hit)), "pc": risk, "shift": here}
            key = (not cand["ok"], cand["on_s"] if cand["ok"] else math.log(max(cand["pc"], 1e-300)), start)
            if best is None or key < best["key"]:
                best = {**cand, "key": key}
    return best


def _starts(enc: Encounter, first: float) -> list[float]:
    """Earliest moment, then eighths of the next orbit, then later chances."""
    period = 2 * math.pi / enc.n
    out = [first + period * k / 8 for k in range(8)] + [enc.tca - period * k for k in (2.0, 1.5, 1.0, 0.75, 0.5, 0.25)]
    return sorted({round(t, 3) for t in out if first <= t < enc.tca - 1})


def _measure(enc: Encounter, s: dict, traj, error: float, area: float, base_neighbours) -> None:
    """Fill in a strategy from its flown trajectory."""
    ca = ph.closest(traj, enc.deb, enc.tca)
    base = enc.sat.states([ca["t"]])[0]
    shift = ph.rtn_basis(base[:3], base[3:]) @ (ca["sat"][:3] - base[:3])
    s["displacement_rtn_m"] = [round(float(x) * 1000, 2) for x in shift]
    s["miss_km"], s["tca_shift_s"] = ca["miss_km"], ca["t"] - enc.nominal["t"]
    s["pc"] = enc.pc(ca, area, float(np.linalg.norm(shift)), error)
    a0, a1 = (orbital_summary(tuple(x[:3]), tuple(x[3:])) for x in (base, ca["sat"]))
    s["delta_a_km"] = a1["semi_major_axis_km"] - a0["semi_major_axis_km"]
    perigee = a1["semi_major_axis_km"] * (1 - a1["eccentricity"]) - R_EARTH
    s["perigee_km"] = perigee
    if perigee < MIN_PERIGEE_KM:
        s["reasons"].append(f"Perigee would fall to {perigee:.0f} km, below the {MIN_PERIGEE_KM:.0f} km limit.")
    s["secondary"] = neighbours(enc, traj, base_neighbours)
    if not hasattr(enc, "_grid"):
        ts = np.linspace(0, enc.tca, 241)
        enc._grid = ts, enc.sat.states(ts)[:, :3]
    d = traj.states(enc._grid[0])[:, :3] - enc._grid[1]
    s["separation_km"] = [round(float(x), 5) for x in np.linalg.norm(d, axis=1)]


def neighbours(enc: Encounter, traj, base=None) -> dict:
    """Close approaches to 60 synthetic neighbours (seeded, near the same altitude), over the whole flight. `new`: approaches under
    1 km that doing nothing would not have caused. Real screening would use the operator's own catalogue."""
    if not hasattr(enc, "_passes"):  # every pass within 60 km of the original path; a manoeuvre moves the spacecraft far less than that
        rng, k = np.random.default_rng(12), 60
        alt = enc.p["altitude_km"] + rng.uniform(-4, 4, k)
        n = np.sqrt(MU_EARTH / (R_EARTH + alt) ** 3)
        ts = np.arange(0.0, enc.tca + POST_S, 10.0)
        s, rows = enc.sat.states(ts), []
        for j, (h, i, O, u) in enumerate(zip(alt, rng.uniform(30, 100, k), rng.uniform(0, 360, k), rng.uniform(0, 360, k))):
            r0, v0 = map(np.array, circular_state(h, i, O, u))
            c, w = np.cos(n[j] * ts)[:, None], np.sin(n[j] * ts)[:, None]
            r, v = r0 * c + v0 / n[j] * w, v0 * c - r0 * n[j] * w
            d, dv = r - s[:, :3], v - s[:, 3:]
            lead = -np.einsum("ij,ij->i", d, dv) / np.maximum(np.einsum("ij,ij->i", dv, dv), 1e-9)
            for m in np.flatnonzero((np.abs(lead) <= 10) & (np.linalg.norm(d + dv * lead[:, None], axis=1) < 60)):
                rows.append((j, ts[m], np.concatenate((r[m], v[m]))))
        enc._passes = rows
    if not enc._passes:
        return {"nearest_km": None, "at_h": None, "new": 0, "_d": {}}
    x = np.array([q[2] for q in enc._passes]) - traj.states([q[1] for q in enc._passes])
    d, dv = x[:, :3], x[:, 3:]
    lead = np.clip(-np.einsum("ij,ij->i", d, dv) / np.maximum(np.einsum("ij,ij->i", dv, dv), 1e-9), -10, 10)
    dist = np.linalg.norm(d + dv * lead[:, None], axis=1)
    found = {}
    for (j, t, _), q in zip(enc._passes, dist):
        if q < found.get(j, (9e9,))[0]:
            found[j] = (float(q), t / 3600)
    nearest = min(found.values())
    new = 0 if base is None else sum(q < 1.0 <= base["_d"].get(j, (9e9,))[0] for j, (q, _) in found.items())
    return {"nearest_km": nearest[0], "at_h": nearest[1], "new": new, "_d": found}


def _battery(enc: Encounter, power: float):
    cache = {}

    def mask_for(start):
        if start not in cache:
            step = 60.0
            cache[start] = (step, *ph.battery_run(start, enc.tca, enc.sunlight_grid, step, power, enc.p["array_w"], enc.p["bus_w"], enc.p["battery_wh"]))
        return cache[start]
    return mask_for


def thruster(enc: Encounter, key: str, base_n, area=None, spec=None, axes=None, error=None, propellant=None) -> dict:
    """A burn (one stretch, interrupted only when power runs out). area: exposed area at the encounter."""
    p, meta = enc.p, spec or THRUSTERS[key]
    s = _blank(key, meta)
    area = area or p["area_nominal_m2"]
    propellant = p["propellant_kg"] if propellant is None else propellant
    error = error or EXEC_ERROR["thrust"]
    first = p["reaction_h"] * 3600
    if enc.tca - first < 60:
        s["reasons"].append(f"Planning a burn takes {p['reaction_h']:g} h and only {p['warning_h']:g} h remain.")
        return s
    flow = meta["thrust_n"] / (meta["isp_s"] * ph.G0) if meta["isp_s"] else 0.0
    max_on = propellant / flow if flow else math.inf
    if max_on <= 0:
        s["reasons"].append("No propellant left.")
        return s
    mask_for = _battery(enc, meta["power_w"]) if meta["power_w"] else None
    accel = meta["thrust_n"] / p["mass_kg"]
    plan = size(enc, accel, axes or tuple(AXES), _starts(enc, first), error, area, 0.7 * p["target_pc"], max_on, mask_for)
    on_s = plan["on_s"]
    for attempt in range(3):  # fly it; lengthen the burn if the full model needs a little more than the linear one
        if mask_for:
            step, mask, soc = mask_for(plan["start"])
            cum = np.concatenate(([0], np.cumsum(mask) * step))
            k = int(np.searchsorted(cum, on_s - 1e-9))
            stop = plan["start"] + (min(k, len(mask)) * step - (cum[min(k, len(cum) - 1)] - on_s if k < len(cum) else 0))
            spans = _runs(mask, plan["start"], step, min(stop, enc.tca))
        else:
            spans, soc, step = [(plan["start"], min(plan["start"] + on_s, enc.tca))], None, None
        total = sum(b - a for a, b in spans)
        burns, mass = [], p["mass_kg"]
        for a, b in spans:
            burns.append((a, b, meta["thrust_n"], AXES[plan["axis"]], mass, flow))
            mass -= flow * (b - a)
        t0 = plan["start"]
        flown = ph.propagate(enc.sat.at(t0), t0, enc.tca + POST_S, enc.aom, enc.f, burns=burns)
        before = [q for q in enc.sat.pieces if q[0] < t0]
        traj = ph.Trajectory([(a, min(b, t0), q) for a, b, q in before] + flown.pieces)
        s["reasons"], s["pc_linear"] = [], plan["pc"]
        _measure(enc, s, traj, error, area, base_n)
        if s["pc"] <= p["target_pc"] or not plan["ok"] or total * 1.15 > max_on or attempt == 2:
            break
        on_s = total * 1.12
    dv = meta["isp_s"] * ph.G0 * math.log(p["mass_kg"] / mass) if flow else accel * total
    s.update(delta_v_m_s=dv, propellant_g=flow * total * 1000, propellant_left_kg=max(0.0, propellant - flow * total), energy_wh=(meta["power_w"] or 0) * total / 3600,
             action_h=(spans[-1][1] - spans[0][0]) / 3600 if spans else 0.0, start_h=plan["start"] / 3600, direction=plan["axis"], intervals_h=[[a / 3600, b / 3600] for a, b in spans])
    s["detail"] = {"thrust_n": meta["thrust_n"], "isp_s": meta["isp_s"], "power_w": meta["power_w"], "basis": meta.get("basis"), "thrusting_s": total,
                   "initial_acceleration_m_s2": accel, "linear_displacement_rtn_m": [round(float(x) * 1000, 2) for x in plan["shift"]]}
    if soc is not None:
        s["battery"] = {"start_h": plan["start"] / 3600, "step_h": step / 3600, "soc": [round(float(x), 3) for x in soc[:max(1, math.ceil((spans[-1][1] - plan["start"]) / step)) if spans else 1]]}
        waited = s["action_h"] * 3600 - total
        if waited > 60:
            s["reasons"].append(f"Power ran short: the thruster had to pause for {waited / 60:.0f} minutes.")
    s["outcome"] = _finish(enc, s)
    if s["outcome"] != "meets_target":
        if s["propellant_left_kg"] is not None and flow and propellant - flow * total < 0.02 * propellant:
            s["reasons"].append("All remaining propellant is used and it is still not enough.")
        elif s["pc"] > p["target_pc"]:
            s["reasons"].append("The thrust is too weak to move the spacecraft far enough in the time left.")
    s["_traj"], s["_burns"] = traj, burns
    return s


def _finish(enc, s) -> str:
    if s.get("perigee_km", 1e9) < MIN_PERIGEE_KM:
        return "not_possible"
    return _outcome(s["pc"], enc.pc0, enc.p["target_pc"])


def air_breathing(enc: Encounter, base_n) -> dict:
    p, meta = enc.p, OTHERS["abep"]
    rho, v = ph.density(p["altitude_km"]) * p["density_factor"], enc.n * (R_EARTH + p["altitude_km"]) * 1000
    intake, collect, eff = 0.5 * p["area_nominal_m2"], 0.35, 0.10  # assumed: half the frontal area, collection and thruster efficiency
    power = max(0.0, 0.8 * (p["array_w"] - p["bus_w"]))
    flow = rho * v * intake * collect
    drag = 0.5 * rho * v * v * ph.CD * p["area_nominal_m2"]
    exhaust = min(40_000.0, math.sqrt(2 * eff * power / flow)) if flow > 0 else 0.0
    thrust = flow * exhaust
    info = {"thrust_mn": thrust * 1000, "drag_mn": drag * 1000, "air_collected_mg_s": flow * 1e6, "power_w": power,
            "note": "Assumed: intake is half the frontal area, 35 % collected, 10 % thruster efficiency."}
    if p["altitude_km"] > 250 or thrust < 1e-4:
        s = _blank("abep", meta)
        s["reasons"].append(f"Too little air at {p['altitude_km']:.0f} km: about {thrust * 1000:.3f} mN of thrust." if thrust < 1e-4 else "Outside the very low orbits (up to 250 km) this concept is meant for.")
    else:
        s = thruster(enc, "abep", base_n, spec={**meta, "thrust_n": thrust, "isp_s": 0.0, "power_w": power, "basis": info["note"]}, axes=("+T",), error=EXEC_ERROR["abep"])
        s["propellant_left_kg"] = None
        s["reasons"].append(f"Thrust {thrust * 1000:.1f} mN against {drag * 1000:.1f} mN of drag: it {'more than cancels' if thrust > drag else 'does not even cancel'} the air resistance.")
    s["detail"].update(info)
    return s


def differential_drag(enc: Encounter, base_n) -> dict:
    p = enc.p
    s = _blank("differential_drag", OTHERS["differential_drag"])
    first = p["reaction_h"] * 3600
    if enc.tca - first < 60:
        s["reasons"].append(f"Planning takes {p['reaction_h']:g} h and only {p['warning_h']:g} h remain.")
        return s
    rho, v = ph.density(p["altitude_km"]) * p["density_factor"], enc.n * (R_EARTH + p["altitude_km"]) * 1000
    options = []
    for area, axis in ((p["area_max_m2"], "-T"), (p["area_min_m2"], "+T")):
        accel = 0.5 * rho * v * v * ph.CD * abs(area - p["area_nominal_m2"]) / p["mass_kg"]
        if accel > 0:
            plan = size(enc, accel, (axis,), [first], EXEC_ERROR["drag"], p["area_nominal_m2"], 0.7 * p["target_pc"], math.inf)
            options.append((plan["key"], area, accel, plan))
    if not options:
        s["reasons"].append("The spacecraft cannot change its area.")
        return s
    _, area, accel, plan = min(options, key=lambda o: o[0])
    on_s = min(plan["on_s"], enc.tca - first)
    for attempt in range(3):
        flown = ph.propagate(enc.sat.at(first), first, enc.tca + POST_S, enc.aom, enc.f, area_changes=[(first, first + on_s, area / p["mass_kg"])])
        traj = ph.Trajectory([(a, min(b, first), q) for a, b, q in enc.sat.pieces if a < first] + flown.pieces)
        s["reasons"] = []
        _measure(enc, s, traj, EXEC_ERROR["drag"], p["area_nominal_m2"], base_n)
        if s["pc"] <= p["target_pc"] or not plan["ok"] or first + on_s >= enc.tca:
            break
        on_s = min(on_s * 1.12, enc.tca - first)
    s.update(action_h=on_s / 3600, start_h=first / 3600, direction=plan["axis"], intervals_h=[[first / 3600, (first + on_s) / 3600]], propellant_left_kg=p["propellant_kg"], _traj=traj)
    s["detail"] = {"area_m2": area, "acceleration_m_s2": accel, "linear_displacement_rtn_m": [round(float(x) * 1000, 2) for x in plan["shift"]],
                   "note": "Air density is assumed known to 25 %; at solar maximum it can be several times higher."}
    s["outcome"] = _finish(enc, s)
    if s["outcome"] != "meets_target":
        s["reasons"].append(f"At {p['altitude_km']:.0f} km the air is too thin to move the spacecraft far enough in time.")
    return s


def ducking(enc: Encounter) -> dict:
    p = enc.p
    s = _blank("ducking", OTHERS["ducking"])
    slew = p["slew_min"] * 60
    if enc.tca < slew:
        s["reasons"].append(f"Turning takes {p['slew_min']:g} minutes and only {enc.tca / 60:.0f} remain.")
        return s
    pc = enc.pc(enc.nominal, p["area_min_m2"])
    s.update(pc=pc, miss_km=enc.nominal["miss_km"], outcome=_outcome(pc, enc.pc0, p["target_pc"]), action_h=(slew + 600) / 3600, start_h=(enc.tca - slew) / 3600,
             intervals_h=[[(enc.tca - slew) / 3600, enc.tca / 3600]], propellant_left_kg=p["propellant_kg"], secondary={"nearest_km": None, "at_h": None, "new": 0})
    s["detail"] = {"area_from_m2": p["area_nominal_m2"], "area_to_m2": p["area_min_m2"], "risk_factor": enc.pc0 / pc if pc else None,
                   "note": "Assumes a pre-approved automatic turn that shows the debris the smallest side. The miss distance does not change."}
    if s["outcome"] != "meets_target":
        s["reasons"].append("A smaller target is hit less often, but the debris still passes just as close.")
    return s


def shield(enc: Encounter) -> dict:
    p = enc.p
    s = _blank("shield", OTHERS["shield"])
    v = float(np.linalg.norm(enc.nominal["deb"][3:] - enc.nominal["sat"][3:]))
    walls = (p["bumper_mm"] / 10, p["wall_mm"] / 10, p["spacing_mm"] / 10)
    crit = ph.critical_diameter_cm(v, *walls) * 10
    size_mm = p["debris_diameter_m"] * 1000
    stops = size_mm < crit
    s["outcome"] = "survives_impact" if stops else "not_possible"
    s["detail"] = {"critical_diameter_mm": crit, "debris_mm": size_mm, "impact_km_s": v, "impact_energy_kj": 0.5 * p["debris_mass_kg"] * v * v * 1000,
                   "curve": [[round(x, 2), round(ph.critical_diameter_cm(x, *walls) * 10, 3)] for x in np.arange(1.0, 15.01, 0.25)],
                   "note": "Aluminium sphere hitting the shield head-on. Unshielded parts such as solar panels are not protected."}
    s["reasons"].append(f"This shield stops particles up to {crit:.1f} mm at {v:.1f} km/s; the object is {size_mm:g} mm." if stops or size_mm < 1000 else f"No shield stops a {p['debris_diameter_m']:g} m object.")
    return s


def laser(enc: Encounter) -> dict:
    """Concept only: photon pressure from a ground laser, two passes a day, on a debris object it can hold in its beam."""
    p = enc.p
    s = _blank("laser", OTHERS["laser"])
    flux, dwell = 20_000.0, 300.0  # assumed W/m^2 at the target and seconds per pass
    push = flux * math.pi / 4 * p["debris_diameter_m"] ** 2 * 1.3 / 299_792_458 * dwell / p["debris_mass_kg"]  # m/s per pass
    passes = np.arange(p["reaction_h"] * 3600 + 6 * 3600, enc.tca, 12 * 3600)
    s["detail"] = {"delta_v_per_pass_mm_s": push * 1000, "passes": len(passes), "note": "Assumed 20 kW/m² on the debris for 300 s per pass, two passes a day, pushing along its path (best case)."}
    if not len(passes):
        s["reasons"].append("No laser pass over the ground station before the encounter.")
        return s
    shift = sum(ph.response(enc.n, np.array(enc.tca - t)) @ np.array([0, push / 1000, 0]) for t in passes)
    d = enc.nominal["deb"].copy()
    d[:3] += shift @ ph.rtn_basis(d[:3], d[3:])
    dv, gap = d[3:] - enc.nominal["sat"][3:], d[:3] - enc.nominal["sat"][:3]
    s["miss_km"] = float(np.linalg.norm(gap - gap @ dv / (dv @ dv) * dv))
    s["pc"] = enc.pc({"sat": enc.nominal["sat"], "deb": d}, p["area_nominal_m2"])
    s["outcome"] = "concept_only"
    s["displacement_rtn_m"] = [round(float(x) * 1000, 2) for x in shift]
    s["reasons"].append(f"In the best case the debris moves {np.linalg.norm(shift) * 1000:.0f} m. No such service exists today, so it is never recommended.")
    return s


def removal(enc: Encounter) -> dict:
    """Concept only: velocity budget of a servicing spacecraft that brings a dead object down. Impulsive transfers."""
    p = enc.p
    s = _blank("removal", OTHERS["removal"])
    if p["debris_mass_kg"] < 50:
        s["reasons"].append("Removal missions capture whole satellites and rocket bodies, not small fragments.")
        return s
    mu, a0, a1, low = MU_EARTH, R_EARTH + 500, R_EARTH + p["altitude_km"], R_EARTH + 50
    vis = lambda r, a: math.sqrt(mu * (2 / r - 1 / a)) * 1000  # noqa: E731
    at = (a0 + a1) / 2
    reach = abs(vis(a0, at) - vis(a0, a0)) + abs(vis(a1, a1) - vis(a1, at)) + 2 * vis(a1, a1) * math.sin(math.radians(0.5) / 2) + 50
    down = vis(a1, a1) - vis(a1, (a1 + low) / 2)
    ve, dry = 300 * ph.G0, 400.0
    after_capture = (dry + p["debris_mass_kg"]) * math.exp(down / ve)
    fuel = (after_capture - p["debris_mass_kg"]) * math.exp(reach / ve) - dry
    s["outcome"] = "concept_only"
    s["detail"] = {"reach_m_s": reach, "deorbit_m_s": down, "servicer_dry_kg": dry, "propellant_kg": fuel,
                   "note": "Assumed: 400 kg servicer starting at 500 km, 0.5° plane change, 50 m/s to approach, 300 s engine, controlled re-entry."}
    s["reasons"].append("A planned mission that takes months to years. It prevents future encounters; it cannot answer this one.")
    return s


def lifetime(enc: Encounter, s: dict) -> dict | None:
    """Years until the propellant is gone, if this encounter came `threats_per_year` times: each time out and back, plus drag make-up."""
    p, meta = enc.p, THRUSTERS.get(s["id"])
    if not meta or not s["propellant_g"]:
        return None
    rho, v = ph.density(p["altitude_km"]) * p["density_factor"], enc.n * (R_EARTH + p["altitude_km"]) * 1000
    keep = 0.5 * rho * v * v * ph.CD * p["area_nominal_m2"] * 365.25 * 86400 / (meta["isp_s"] * ph.G0)
    yearly = 2 * s["propellant_g"] / 1000 * p["threats_per_year"] + keep
    return {"id": s["id"], "name": s["name"], "avoidance_kg_per_year": yearly - keep, "drag_makeup_kg_per_year": keep, "years": p["propellant_kg"] / yearly}


def recover(params: dict, key: str) -> dict:
    """After the encounter: what it takes to go back to work. Two ways, both flown by the full simulation:
    stop      cancel the drift one orbit after the encounter (one burn): the spacecraft stays that far from its old place
    return    drift back equally fast, then stop (two burns): it regains its place on the original orbit"""
    enc = Encounter(params)
    enc.pc0 = enc.pc(enc.nominal, params["area_nominal_m2"])
    if key not in THRUSTERS or enc.pc0 is None:
        raise ValueError("only an avoidance manoeuvre with a thruster can be undone")
    s = thruster(enc, key, neighbours(enc, enc.sat))
    if s["direction"] not in ("+T", "-T"):
        raise ValueError("there is no along-track manoeuvre to undo")
    meta, period = THRUSTERS[key], 2 * math.pi / enc.n
    flow, on = meta["thrust_n"] / (meta["isp_s"] * ph.G0), s["detail"]["thrusting_s"]
    t0 = s["_burns"][0][0]
    t1 = t0 + period * (math.floor((enc.tca - t0) / period) + 1)  # whole orbits after the first burn, so the shape of the orbit is restored too
    back = {"+T": "-T", "-T": "+T"}[s["direction"]]
    out = {"id": key, "name": s["name"], "avoidance_g": s["propellant_g"], "avoidance_m_s": s["delta_v_m_s"], "options": []}
    for name, plan in (("stop", [(t1, 1, back)]), ("return", [(t1, 2, back), (2 * t1 - t0, 1, s["direction"])])):
        end = plan[-1][0] + plan[-1][1] * on + 2 * period
        burns, mass = list(s["_burns"]), params["mass_kg"] - flow * on
        for t, times, axis in plan:
            burns.append((t, t + times * on, meta["thrust_n"], AXES[axis], mass, flow))
            mass -= flow * times * on
        start = enc.sat.at(t0)
        flown, ghost = (ph.propagate(start, t0, end, enc.aom, enc.f, burns=b) for b in (burns, ()))
        ts = np.linspace(t0, end, 161)
        a, b = flown.states(ts), ghost.states(ts)
        offset = np.array([(ph.rtn_basis(y[:3], y[3:]) @ (x[:3] - y[:3])) for x, y in zip(a, b)])
        out["options"].append({"id": name, "propellant_g": flow * on * sum(q[1] for q in plan) * 1000, "delta_v_m_s": meta["thrust_n"] * on * sum(q[1] for q in plan) / params["mass_kg"], "done_h": (plan[-1][0] + plan[-1][1] * on - enc.tca) / 3600,
                               "t_h": np.round(ts / 3600, 3).tolist(), "offset_m": np.round(offset[:, 1] * 1000, 1).tolist(), "burns_h": [[x[0] / 3600, x[1] / 3600] for x in burns], "final_offset_m": round(float(offset[-1, 1]) * 1000, 1), "largest_offset_m": round(float(np.abs(offset[:, 1]).max()) * 1000, 1)})
    return plain({**out, "tca_h": enc.tca / 3600})


def select(enc: Encounter, strategies: list[dict], weights: dict) -> dict:
    """Lowest weighted cost among the strategies that meet the target with mature technology and cause no new close approach."""
    ok = [s for s in strategies if s["outcome"] == "meets_target" and s["maturity"] in SELECTABLE and not (s["secondary"] or {}).get("new")]
    if not enc.tracked:
        sh = next((s for s in strategies if s["id"] == "shield"), None)
        good = sh and sh["outcome"] == "survives_impact"
        return {"verdict": "protected" if good else "no_feasible_mitigation", "chosen": "shield" if good else None, "ranking": [],
                "why": ["The object is too small to track, so there is no warning and nothing to steer away from.", sh["reasons"][0] if sh else "",
                        "The shield is the only protection, and it holds." if good else "The shield is the only protection, and this particle goes through it."]}
    if enc.pc0 <= enc.p["target_pc"]:
        return {"verdict": "no_action_needed", "chosen": None, "ranking": [], "why": [f"The chance of collision, {odds(enc.pc0)}, is already below the allowed {odds(enc.p['target_pc'])}."]}
    if not ok:
        best = min((s for s in strategies if s["outcome"] == "reduces_risk" and s["maturity"] in SELECTABLE), key=lambda s: s["pc"], default=None)
        why = ["No available strategy brings the risk below the target."]
        blocked = [s["name"] for s in strategies if s["outcome"] == "meets_target"]
        if blocked:
            why.append(f"{', '.join(blocked)} would, but is not mature enough or would cause a new close approach.")
        why.append(f"The best partial measure is {best['name'].lower()}: the chance of collision falls from {odds(enc.pc0)} to {odds(best['pc'])}." if best else "Nothing reduces the risk either.")
        return {"verdict": "no_feasible_mitigation", "chosen": None, "best_partial": best and best["id"], "ranking": [], "why": why}
    w = {k: max(0.0, float(weights.get(k, 1.0))) for k in WEIGHTS}
    if not sum(w.values()):
        w = WEIGHTS
    ranked = []
    for s in ok:
        c = costs(enc, s)
        beaten = any(all(a <= b for a, b in zip(costs(enc, q).values(), c.values())) and any(a < b for a, b in zip(costs(enc, q).values(), c.values())) for q in ok)
        parts = {k: w[k] * c[k] for k in c}
        ranked.append({"id": s["id"], "name": s["name"], "cost": sum(parts.values()), "parts": parts, "pareto": not beaten})
    ranked.sort(key=lambda r: r["cost"])
    first = ranked[0]
    why = [f"{len(ok)} of {len(strategies)} strategies meet the target with mature technology."]
    if len(ranked) > 1:
        second, words = ranked[1], {"risk": "less remaining risk", "propellant": "less propellant", "energy": "less electrical energy", "disruption": "less interruption", "orbit_change": "a smaller orbit change"}
        gain = max(words, key=lambda k: second["parts"][k] - first["parts"][k])
        margin = second["cost"] - first["cost"]
        why.append(f"{first['name']} costs least overall. Next is {second['name']}" + (f"; the main difference is {words[gain]}." if margin > 0.02 else ", practically equal."))
    else:
        why.append(f"{first['name']} is the only one left.")
    return {"verdict": "strategy_found", "chosen": first["id"], "ranking": ranked, "why": why}


def odds(p: float) -> str:
    """A probability as "1 in 24,600"."""
    if p < 1e-12:
        return "practically zero"
    n = 1 / p
    step = 10 ** (math.floor(math.log10(n)) - 2)
    return f"1 in {round(round(n / step) * step):,}"


def plain(x):
    """NumPy numbers to Python numbers, for JSON."""
    if isinstance(x, dict):
        return {k: plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    return x.item() if isinstance(x, np.generic) else x


def run(params: dict, weights: dict | None = None) -> dict:
    t0 = time.perf_counter()
    enc = Encounter(params)
    enc.pc0 = enc.pc(enc.nominal, params["area_nominal_m2"])
    if enc.pc0 is None:
        raise ValueError("the relative speed is too low for the collision-probability method")
    out = []
    if enc.tracked:
        base_n = neighbours(enc, enc.sat)
        for k in params["thrusters"]:
            out.append(thruster(enc, k, base_n))
        if params["abep"]:
            out.append(air_breathing(enc, base_n))
        out += [differential_drag(enc, base_n), ducking(enc)]
        burns = [s for s in out if s["id"] in THRUSTERS and s["pc"] is not None]
        if out[-1]["pc"] is not None and burns and not any(s["outcome"] == "meets_target" for s in out):
            best = min(burns, key=lambda s: s["pc"])
            both = thruster(enc, best["id"], base_n, area=params["area_min_m2"])
            both.update(id="burn_and_duck", name=f"{best['name']} + ducking", source="ducking")
            both["detail"]["thruster"] = best["id"]
            out.append(both)
    else:
        for k in (*params["thrusters"], "differential_drag", "ducking"):
            s = _blank(k, THRUSTERS.get(k) or OTHERS[k])
            s["reasons"].append("The object is too small to be tracked, so there is no warning.")
            out.append(s)
    out.append(shield(enc))
    if enc.tracked:
        out += [laser(enc), removal(enc)]
    selection = select(enc, out, weights or WEIGHTS)
    replay = _replay(enc, out)
    for s in out:
        s.pop("_traj", None)
        s.pop("_burns", None)
        if s["secondary"]:
            s["secondary"].pop("_d", None)
    basis = ph.rtn_basis(enc.nominal["sat"][:3], enc.nominal["sat"][3:])
    rel = enc.nominal["deb"] - enc.nominal["sat"]
    return plain({
        "provenance": "hypothetical_simulation", "epoch_utc": EPOCH, "params": params, "tracked": enc.tracked,
        "baseline": {"pc": enc.pc0, "miss_km": enc.nominal["miss_km"], "tca_h": enc.tca / 3600, "relative_speed_km_s": float(np.linalg.norm(rel[3:])),
                     "debris_offset_rtn_m": (basis @ rel[:3] * 1000).tolist(), "relative_velocity_rtn_km_s": (basis @ rel[3:]).tolist(), "period_min": 2 * math.pi / enc.n / 60},
        "strategies": out, "selection": selection, "replay": replay,
        "lifetime": [x for x in (lifetime(enc, s) for s in out) if x],
        "assumptions": ["Every spacecraft, debris object, uncertainty and encounter here is hypothetical.",
                        "Forces: Earth gravity with J2, drag in an exponential atmosphere, finite thrust. No solar pressure, Moon or Sun gravity.",
                        "Collision chance: 2-D short-encounter method with the assumed position uncertainties; they stay constant during the warning time.",
                        "Achieved displacement is assumed uncertain by 3 % (thrusters) or 25 % (drag, air-breathing).",
                        "New close approaches are checked against 60 synthetic neighbours, not the real catalogue."],
        "seconds": round(time.perf_counter() - t0, 2),
    })


def _replay(enc: Encounter, strategies) -> dict:
    """Data for the picture: the last orbit of both objects, eclipses, and each strategy's distance from the original path over time."""
    period = 2 * math.pi / enc.n
    ts = np.linspace(enc.tca - min(period, enc.tca) if enc.tca else 0.0, enc.tca + (period - min(period, enc.tca)) * 0.98, 161)
    lit = intervals(enc.sunlight, enc.tca, 60.0) if enc.tca > 60 else []
    grid = np.linspace(0, enc.tca, 241)
    lead = np.linspace(0, enc.tca, max(2, int(min(720, enc.tca // 60 + 2))))
    return {"t_h": (ts / 3600).tolist(), "sat_km": np.round(enc.sat.states(ts)[:, :3], 1).tolist(), "deb_km": np.round(enc.deb.states(ts)[:, :3], 1).tolist(),
            "grid_h": np.round(grid / 3600, 4).tolist(), "sun_unit": (enc.sun_km / np.linalg.norm(enc.sun_km)).tolist(),
            "path_h": np.round(lead / 3600, 4).tolist(), "path_km": np.round(enc.sat.states(lead)[:, :3], 0).tolist(),
            "eclipses_h": [[(e["penumbra_entry_s"] or 0) / 3600, (e["penumbra_exit_s"] if e["penumbra_exit_s"] is not None else enc.tca) / 3600] for e in lit]}


def briefing(r: dict | None) -> dict:
    """The latest experiment in the few numbers needed to explain it."""
    if r is None:
        return {"available": False, "note": "No experiment has been run in the AEGIS laboratory (/simulation-lab) since the server started."}
    keep = ("name", "maturity", "outcome", "reasons", "pc", "miss_km", "delta_v_m_s", "propellant_g", "energy_wh", "start_h", "action_h")
    p = r["params"]
    return {"available": True, "hypothetical": True, "scenario": r["scenario"], "allowed_collision_probability": p["target_pc"], "do_nothing": {k: r["baseline"][k] for k in ("pc", "miss_km", "relative_speed_km_s")},
            "inputs": {k: p[k] for k in ("warning_h", "mass_kg", "propellant_kg", "altitude_km", "array_w", "battery_wh", "debris_diameter_m")},
            "strategies": [{k: s[k] for k in keep} for s in r["strategies"]], "selection": {k: r["selection"].get(k) for k in ("verdict", "chosen", "best_partial", "why")},
            "propellant_lifetime_years": {x["name"]: round(x["years"], 2) for x in r["lifetime"]}, "assumptions": r["assumptions"]}
