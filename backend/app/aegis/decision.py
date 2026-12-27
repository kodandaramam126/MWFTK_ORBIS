"""When to act: watching longer sharpens the forecast but makes the manoeuvre harder. Hypothetical, statistical, no real spacecraft.

An encounter is a miss vector in the encounter plane (height, horizontal). At each epoch before closest approach there is an estimate
of it with a known error that shrinks as the encounter nears; later estimates refine earlier ones. The error follows the lab's
measurement of public orbits (docs/DEBRIS_UNCERTAINTY.md) times a tracking factor: 1 = public data, smaller = better tracking.

Rules, following NASA's Conjunction Assessment handbook (NASA/SP-20205011318 Rev 2): act if the collision probability exceeds the
threshold at the commitment point, and bring it at least 1.5 orders of magnitude below the threshold.

Policies
  fixed(h)   from h hours before, act the first time the probability exceeds the threshold
  adaptive   at each epoch, act only if that is expected to cost no more than waiting; solved backwards in time (optimal stopping)
Every policy must act at the last epoch if the threshold is exceeded, so all leave the same guarantee; they differ in what it costs.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.ndimage import gaussian_filter

from app.aegis.catalogue import THRUSTERS
from app.aegis.physics import CD, G0, density
from app.orbital_physics.twobody import MU_EARTH, R_EARTH

EPOCHS_H = (48.0, 36.0, 24.0, 18.0, 12.0, 9.0, 6.0, 4.5, 3.0)
GOAL = 10 ** -1.5
BOX_KM = (1.0, 5.0)  # alerts: true miss anywhere within this height and horizontal distance
_R, _H = np.arange(-2.5, 2.5001, 0.025), np.arange(-9.0, 9.0001, 0.05)  # grid of estimates [km]
SAT_SIGMA = (0.02, 0.1)  # the spacecraft's own error [km]
FIXED = (48.0, 24.0, 12.0)


def sigmas(hours: float, tracking: float, cross: float) -> tuple[float, float]:
    """1-sigma error of the miss vector (height, horizontal) this long before the encounter [km]. cross = cos(half crossing angle)."""
    d = hours / 24
    deb = (math.sqrt(0.020 ** 2 + (0.118 * d) ** 2) / 1.96 * tracking, math.sqrt(0.453 ** 2 + (0.523 * d) ** 2) / 1.96 * tracking)
    return math.hypot(deb[0], SAT_SIGMA[0]), cross * math.hypot(deb[1], SAT_SIGMA[1])


class Timing:
    def __init__(self, p: dict):
        self.p, self.cross = p, math.cos(math.radians(p["crossing_angle_deg"]) / 2)
        self.epochs = [h for h in EPOCHS_H if h >= p["last_h"] - 1e-9]
        self.s = [sigmas(h, p["tracking"], self.cross) for h in self.epochs]
        self.hbr = p["hard_body_m"] / 1000
        self.act = [self.cost(k, _R[:, None], _H[None, :]) for k in range(len(self.epochs))]
        # backwards: expected cost of the best future behaviour, on the grid of current estimates
        last = len(self.epochs) - 1
        value = np.where(self.pc(last, _R[:, None], _H[None, :]) > p["threshold"], self.act[last], 0.0)
        self.wait = [None] * len(self.epochs)
        for k in range(last - 1, -1, -1):
            step = [math.sqrt(max(a * a - b * b, 0.0)) for a, b in zip(self.s[k], self.s[k + 1])]
            self.wait[k] = gaussian_filter(value, (step[0] / 0.025, step[1] / 0.05), mode="nearest", truncate=5)
            value = np.minimum(self.act[k], self.wait[k])

    def pc(self, k, r, h):
        a, b = self.s[k]
        return np.minimum(1.0, self.hbr ** 2 / (2 * a * b) * np.exp(-0.5 * ((r / a) ** 2 + (h / b) ** 2)))

    def dv(self, k, r, h):
        """Smallest along-track velocity change [m/s] at this epoch that brings the probability to the goal: 3 dv t of drift."""
        a, b = self.s[k]
        need = 2 * math.log(max(1.0, self.hbr ** 2 / (2 * a * b) / (self.p["threshold"] * GOAL)))
        edge = b * np.sqrt(np.maximum(0.0, need - (r / a) ** 2))  # horizontal distance at which the goal is met
        return np.maximum(0.0, edge - np.abs(h)) * 1000 / (3 * self.epochs[k] * 3600 * self.cross)

    def cost(self, k, r, h):
        """Cost of acting now, in m/s. Infinite where the probability is already at the goal: there is nothing to do."""
        dv = self.dv(k, r, h)
        return np.where(dv > 0, dv + self.p["interruption_mm_s"] / 1000, np.inf)

    def look(self, table, r, h):
        i = np.clip(np.rint((r - _R[0]) / 0.025).astype(int), 0, len(_R) - 1)
        j = np.clip(np.rint((h - _H[0]) / 0.05).astype(int), 0, len(_H) - 1)
        return table[i, j]

    def estimates(self, r, h, rng):
        """One estimate per epoch for each true miss (r, h): each is the next, better one plus the error it had not yet removed."""
        out = [None] * len(self.epochs)
        a, b = self.s[-1]
        out[-1] = (r + rng.normal(0, a, r.shape), h + rng.normal(0, b, h.shape))
        for k in range(len(self.epochs) - 2, -1, -1):
            step = [math.sqrt(max(x * x - y * y, 0.0)) for x, y in zip(self.s[k], self.s[k + 1])]
            out[k] = (out[k + 1][0] + rng.normal(0, step[0], r.shape), out[k + 1][1] + rng.normal(0, step[1], h.shape))
        return out

    def play(self, est, policy) -> dict:
        """policy: hours for a fixed rule, or "adaptive". Returns the epoch (-1: never acted), velocity change and remaining risk."""
        n = len(est[0][0])
        when, dv, risk = np.full(n, -1), np.zeros(n), self.pc(len(self.epochs) - 1, *est[-1])
        for k, (r, h) in enumerate(est):
            open_ = when < 0
            alarm = self.pc(k, r, h) > self.p["threshold"]
            if k == len(est) - 1:
                go = alarm
            elif policy == "adaptive":
                go = self.cost(k, r, h) <= self.look(self.wait[k], r, h)
            else:
                go = alarm & (self.epochs[k] <= policy)
            go = go & open_
            when[go], dv[go], risk[go] = k, self.dv(k, r, h)[go], np.minimum(self.pc(k, r, h), self.p["threshold"] * GOAL)[go]
        return {"when": when, "dv": dv, "risk": risk}


def _names():
    return [("adaptive", "Adaptive"), *[(h, f"Fixed: from {h:.0f} h") for h in FIXED], ("last", "Fixed: last moment")]


def timing(p: dict) -> dict:
    """One encounter, seen from its first estimate: what each moment to act would cost, and what the adaptive rule does."""
    t = Timing(p)
    rng = np.random.default_rng(int(p["seed"]))
    n = 20000
    r0, h0 = p["estimate_m"][0] / 1000, p["estimate_m"][1] / 1000
    # the truth and the coming estimates, given only the first estimate (no prior knowledge)
    est, r, h = [(np.full(n, r0), np.full(n, h0))], np.full(n, r0), np.full(n, h0)
    for k in range(1, len(t.epochs)):
        step = [math.sqrt(max(a * a - b * b, 0.0)) for a, b in zip(t.s[k - 1], t.s[k])]
        r, h = r + rng.normal(0, step[0], n), h + rng.normal(0, step[1], n)
        est.append((r, h))
    rows = []
    for k, hours in enumerate(t.epochs):
        alarm = t.pc(k, *est[k]) > p["threshold"]
        rows.append({"hours": hours, "sigma_height_m": t.s[k][0] * 1000, "sigma_along_m": t.s[k][1] * 1000, "alarm_chance": float(alarm.mean()), "dv_if_act_mm_s": float(t.dv(k, *est[k])[alarm].mean() * 1000) if alarm.any() else 0.0,
                     "dv_expected_mm_s": float((t.dv(k, *est[k]) * alarm).mean() * 1000)})
    a = t.play(est, "adaptive")
    needed = t.pc(len(t.epochs) - 1, *est[-1]) > p["threshold"]
    now_act, now_wait = float(t.cost(0, r0, h0)), float(t.look(t.wait[0], np.array([r0]), np.array([h0]))[0])
    acts = [float((a["when"] == k).mean()) for k in range(len(t.epochs))]
    return {"provenance": "hypothetical_simulation", "params": p, "epochs": rows, "pc_now": float(t.pc(0, r0, h0)), "still_needed": float(needed.mean()), "advice_now": "act" if now_act <= now_wait else "wait", "cost_act_mm_s": now_act * 1000 if math.isfinite(now_act) else None, "cost_wait_mm_s": now_wait * 1000,
            "adaptive": {"acts_at": acts, "never": float((a["when"] < 0).mean()), "dv_mean_mm_s": float(a["dv"].mean() * 1000)}}


def lifetime(p: dict) -> dict:
    """Thousands of alerts, the same ones for every policy: manoeuvres, propellant, remaining risk and how long the tank lasts."""
    t = Timing(p)
    rng = np.random.default_rng(int(p["seed"]))
    n = 60000
    est = t.estimates(rng.uniform(-BOX_KM[0], BOX_KM[0], n), rng.uniform(-BOX_KM[1], BOX_KM[1], n), rng)
    needed = t.pc(len(t.epochs) - 1, *est[-1]) > p["threshold"]
    v = math.sqrt(MU_EARTH / (R_EARTH + p["altitude_km"])) * 1000
    keep = 0.5 * density(p["altitude_km"]) * p["density_factor"] * v * v * CD * p["area_nominal_m2"] / p["mass_kg"] * 365.25 * 86400  # m/s per year
    r1, r2 = R_EARTH + p["altitude_km"], R_EARTH + min(p["disposal_perigee_km"], p["altitude_km"])
    disposal = (math.sqrt(MU_EARTH / r1) - math.sqrt(MU_EARTH * (2 / r1 - 2 / (r1 + r2)))) * 1000
    engine = THRUSTERS[p["engine"]]
    tank = engine["isp_s"] * G0 * math.log(p["mass_kg"] / (p["mass_kg"] - p["propellant_kg"])) if p["propellant_kg"] else 0.0
    out = []
    out.append({"id": "never", "name": "Never act", "manoeuvres_per_year": 0.0, "unneeded_share": 0.0, "dv_per_year_m_s": 0.0, "dv_error_m_s": 0.0, "risk_per_year": float(t.pc(len(t.epochs) - 1, *est[-1]).mean()) * p["alerts_per_year"], "years": max(0.0, tank - disposal) / keep})
    for key, name in _names():
        x = t.play(est, t.epochs[-1] if key == "last" else key)
        acted = x["when"] >= 0
        yearly = 2 * float(x["dv"].mean()) * p["alerts_per_year"]  # out and back
        se = 2 * float(x["dv"].std()) / math.sqrt(n) * p["alerts_per_year"]
        row = {"id": str(key), "name": name, "manoeuvres_per_year": float(acted.mean()) * p["alerts_per_year"], "unneeded_share": float((acted & ~needed).sum() / max(1, acted.sum())), "dv_per_year_m_s": yearly, "dv_error_m_s": 1.96 * se,
               "risk_per_year": float(x["risk"].mean()) * p["alerts_per_year"], "years": max(0.0, tank - disposal) / (keep + yearly)}
        out.append(row)
    return {"provenance": "hypothetical_simulation", "params": p, "alerts": n, "policies": out, "station_keeping_m_s_year": keep, "disposal_m_s": disposal, "tank_m_s": tank}
