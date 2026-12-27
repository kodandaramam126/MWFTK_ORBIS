"""Debris dynamics: how a break-up happens, how its cloud spreads and how debris comes down. Hypothetical events only.

Break-up: NASA Standard Breakup Model (Johnson, Krisko, Liou & Anz-Meador 2001, "NASA's new breakup model of EVOLVE 4.0"). The
coefficients were compared with ESA's validated implementation (github.com/esa/NASA-breakup-model-cpp); this code is independent.
Evolution: orbit-averaged elements with the secular J2 rates and drag in the lab's exponential atmosphere. Every fragment has its own
state at every time; none is placed for effect. Left out: solar radiation pressure, Sun and Moon, tumbling, short-period J2 terms.
"""
from __future__ import annotations

import math

import numpy as np

from app.aegis.physics import ATMOSPHERE, CD
from app.orbital_physics.numerical import J2
from app.orbital_physics.twobody import MU_EARTH, R_EARTH, circular_state

DAY = 86400.0
REENTRY_KM = 120.0  # perigee below this: gone within an orbit or so
CATASTROPHIC_J_G = 40.0
_H0 = np.array([r[0] for r in ATMOSPHERE], float)
_RHO = np.log([r[1] for r in ATMOSPHERE])
_HS = np.array([r[2] for r in ATMOSPHERE])
_X = (np.arange(40) + 0.5) / 40  # eccentric anomaly nodes, denser near perigee where drag acts
_E, _W = np.pi * _X ** 2, 2 * _X / 40
_COS = np.cos(_E)


def density(alt_km: np.ndarray) -> np.ndarray:
    k = np.clip(np.searchsorted(_H0, alt_km, side="right") - 1, 0, len(_H0) - 1)
    return np.exp(_RHO[k] - (alt_km - _H0[k]) / _HS[k])


# ---------------------------------------------------------------- break-up
def fragment_count(kind: str, size_m: float, mass_kg: float) -> float:
    """Cumulative number of fragments of at least this characteristic length. mass_kg: see `collision_mass`."""
    return 6.0 * size_m ** -1.6 if kind == "explosion" else 0.1 * mass_kg ** 0.75 * size_m ** -1.71


def collision_mass(target_kg: float, projectile_kg: float, speed_km_s: float) -> dict:
    """Catastrophic (both objects shatter) from 40 J per gram of target; below that only a crater's worth of mass is released."""
    energy = 0.5 * projectile_kg * (speed_km_s * 1000) ** 2 / (target_kg * 1000)
    big = energy >= CATASTROPHIC_J_G
    return {"energy_j_g": energy, "catastrophic": big, "mass_kg": target_kg + projectile_kg if big else min(target_kg + projectile_kg, projectile_kg * speed_km_s ** 2)}


def area_to_mass_parameters(lam: np.ndarray, rocket_body: bool):
    """Bimodal normal distribution of chi = log10(A/M [m^2/kg]) for fragments over 11 cm. lam = log10(size [m])."""
    ramp = lambda x0, x1, y0, y1: np.interp(lam, [x0, x1], [y0, y1])  # noqa: E731  every coefficient is a clipped straight line
    if rocket_body:
        return ramp(-1.4, 0.0, 1.0, 0.5), ramp(-0.5, 0.0, -0.45, -0.9), np.full_like(lam, 0.55), np.full_like(lam, -0.9), ramp(-1.0, 0.1, 0.28, 0.1)
    return ramp(-1.95, 0.55, 0.0, 1.0), ramp(-1.1, 0.0, -0.6, -0.95), ramp(-1.3, -0.3, 0.1, 0.3), ramp(-0.7, -0.1, -1.2, -2.0), ramp(-0.5, -0.3, 0.5, 0.3)


def fragments(kind: str, mass_kg: float, min_size_m: float, rocket_body: bool, rng, limit: int = 4000) -> dict:
    """Sizes, area-to-mass ratios, masses and ejection velocities. If the model predicts more than `limit`, a random sample of it."""
    predicted = fragment_count(kind, min_size_m, mass_kg)
    n = int(min(limit, max(1, round(predicted))))
    exponent, biggest = (1.6 if kind == "explosion" else 1.71), 1.0
    u = rng.random(n)
    size = (min_size_m ** -exponent - u * (min_size_m ** -exponent - biggest ** -exponent)) ** (-1 / exponent)
    lam = np.log10(size)
    alpha, m1, s1, m2, s2 = area_to_mass_parameters(lam, rocket_body)
    large = np.where(rng.random(n) < alpha, rng.normal(m1, s1), rng.normal(m2, s2))
    small = rng.normal(np.interp(lam, [-1.75, -1.25], [-0.3, -1.0]), np.where(lam <= -3.5, 0.2, 0.2 + 0.1333 * (lam + 3.5)))
    bridge = np.clip((size - 0.08) / 0.03, 0, 1)  # between 8 and 11 cm the two laws are blended by drawing from either
    chi = np.where(rng.random(n) < bridge, large, small)
    area = np.where(size < 0.00167, 0.540424 * size ** 2, 0.556945 * size ** 2.0047077)
    speed = 10 ** rng.normal((0.2 * chi + 1.85) if kind == "explosion" else (0.9 * chi + 2.9), 0.4)  # m/s
    speed = np.minimum(speed, 1500.0)  # the log-normal tail reaches speeds no fragment of this size can have
    d = rng.normal(size=(n, 3))
    return {"predicted": predicted, "size_m": size, "aom": 10 ** chi, "mass_kg": area / 10 ** chi, "dv_m_s": speed[:, None] * d / np.linalg.norm(d, axis=1)[:, None]}


# ---------------------------------------------------------------- orbits of many objects
def elements(r: np.ndarray, v: np.ndarray) -> dict:
    """Keplerian elements of rows of r [km], v [km/s]; bound orbits only."""
    rn, v2 = np.linalg.norm(r, axis=1), np.einsum("ij,ij->i", v, v)
    a = 1 / (2 / rn - v2 / MU_EARTH)
    h = np.cross(r, v)
    node = np.stack([-h[:, 1], h[:, 0], np.zeros(len(r))], 1)
    node /= np.maximum(np.linalg.norm(node, axis=1), 1e-12)[:, None]
    ev = np.cross(v, h) / MU_EARTH - r / rn[:, None]
    e = np.linalg.norm(ev, axis=1)
    hn = h / np.linalg.norm(h, axis=1)[:, None]
    side = np.cross(hn, node)
    argp = np.arctan2(np.einsum("ij,ij->i", ev, side), np.einsum("ij,ij->i", ev, node))
    u = np.arctan2(np.einsum("ij,ij->i", r, side), np.einsum("ij,ij->i", r, node))
    nu = u - argp
    E = 2 * np.arctan2(np.sqrt(1 - np.minimum(e, 0.999)) * np.sin(nu / 2), np.sqrt(1 + e) * np.cos(nu / 2))
    return {"a": a, "e": e, "i": np.arccos(np.clip(hn[:, 2], -1, 1)), "raan": np.arctan2(node[:, 1], node[:, 0]), "argp": argp, "M": E - e * np.sin(E)}


def j2_rates(a, e, i):
    """Secular rates of node, perigee and mean anomaly [rad/s]."""
    n = np.sqrt(MU_EARTH / a ** 3)
    k = 1.5 * J2 * (R_EARTH / (a * (1 - e * e))) ** 2 * n
    return -k * np.cos(i), k * (2 - 2.5 * np.sin(i) ** 2), n + k * np.sqrt(1 - e * e) * (1 - 1.5 * np.sin(i) ** 2)


def drag_rates(a, e, aom, rho_factor):
    """Orbit-averaged da/dt [km/s] and de/dt [1/s] by Gauss' equations with drag against the velocity."""
    a_, e_ = a[:, None], e[:, None]
    r = a_ * (1 - e_ * _COS)
    v = np.sqrt(MU_EARTH * (2 / r - 1 / a_))  # km/s
    push = density(r - R_EARTH) * rho_factor * CD * aom[:, None] * 1000.0 * v * (1 - e_ * _COS) * _W  # rho Cd A/m v, weighted by time [1/s]
    cos_nu = (_COS - e_) / (1 - e_ * _COS)
    return -(push * v * v).sum(1) * a * a / MU_EARTH, -(push * (e_ + cos_nu)).sum(1)


def evolve(el: dict, aom: np.ndarray, times_s: np.ndarray, rho_factor: float = 1.0) -> dict:
    """Elements at each of the ascending times (first one 0). Objects that re-enter keep NaN afterwards; `gone_s` is when."""
    a, e, i, raan, argp, M = (np.array(el[k], float) for k in ("a", "e", "i", "raan", "argp", "M"))
    alive = (a > 0) & (e < 1) & (a * (1 - e) - R_EARTH > REENTRY_KM)
    gone = np.where(alive, np.inf, 0.0)
    out = {k: np.full((len(times_s), len(a)), np.nan) for k in ("a", "e", "raan", "argp", "M")}

    def store(k):
        for name, x in (("a", a), ("e", e), ("raan", raan), ("argp", argp), ("M", M)):
            out[name][k, alive] = x[alive]
    store(0)
    for k in range(1, len(times_s)):
        left = np.where(alive, times_s[k] - times_s[k - 1], 0.0)
        while True:
            m = np.flatnonzero(left > 0)
            if not len(m):
                break
            da, de = drag_rates(a[m], e[m], aom[m], rho_factor)
            # each object has its own step: perigee may fall by 2 km, the mean height by 6 km
            dp = np.abs(da * (1 - e[m]) - a[m] * de)
            dt = np.minimum(left[m], np.minimum(2.0 / np.maximum(dp, 1e-15), 6.0 / np.maximum(np.abs(da), 1e-15)))
            am, em = a[m] + da * dt / 2, np.clip(e[m] + de * dt / 2, 0, 0.99)
            da2, de2 = drag_rates(am, em, aom[m], rho_factor)  # midpoint rule
            wn, wp, wm = j2_rates(am, em, i[m])
            raan[m] += wn * dt
            argp[m] += wp * dt
            M[m] += wm * dt
            a[m] += da2 * dt
            e[m] = np.clip(e[m] + de2 * dt, 0, 0.99)
            left[m] -= dt
            down = a[m] * (1 - e[m]) - R_EARTH < REENTRY_KM
            if down.any():
                d = m[down]
                alive[d], gone[d], left[d] = False, times_s[k] - left[d], 0.0
        store(k)
    return {**out, "gone_s": gone}


def passes_per_year(a, e, alt_km: float, reach_km: float, speed_km_s: float = 10.0) -> float:
    """Expected passes within `reach_km` of a satellite at this altitude: each object's share of time in a 20 km shell, spread evenly
    over the shell (latitude ignored), times the volume swept."""
    ok = np.isfinite(a)
    r = a[ok, None] * (1 - e[ok, None] * _COS)
    share = (((np.abs(r - R_EARTH - alt_km) < 10) * (1 - e[ok, None] * _COS)) * _W).sum()
    volume = 4 * math.pi * (R_EARTH + alt_km) ** 2 * 20
    return float(share / volume * math.pi * reach_km ** 2 * speed_km_s * 365.25 * DAY)


def _spread(angle: np.ndarray) -> float:
    """Smallest arc [deg] that holds 90 % of the angles."""
    x = np.sort(np.degrees(angle) % 360)
    k = max(1, math.ceil(0.9 * len(x)))
    if len(x) < 2:
        return 0.0
    y = np.concatenate((x, x + 360))
    return float((y[k - 1:k - 1 + len(x)] - x).min())


def breakup(p: dict) -> dict:
    """A parent object breaks up; its fragments are followed for p['years']."""
    rng = np.random.default_rng(int(p["seed"]))
    info = collision_mass(p["target_kg"], p["projectile_kg"], p["speed_km_s"]) if p["kind"] == "collision" else {"energy_j_g": None, "catastrophic": True, "mass_kg": p["target_kg"]}
    f = fragments(p["kind"], info["mass_kg"], p["min_size_m"], p["rocket_body"], rng, 800)
    r, v = (np.array(x) for x in circular_state(p["altitude_km"], p["inclination_deg"], 30.0, 20.0))
    vel = v + f["dv_m_s"] / 1000
    n = len(vel)
    el = elements(np.repeat(r[None], n, 0), vel)
    period = 2 * math.pi * math.sqrt((R_EARTH + p["altitude_km"]) ** 3 / MU_EARTH)
    end = p["years"] * 365.25 * DAY
    times = np.unique(np.concatenate(([0.0], np.linspace(0, 2 * period, 13)[1:], np.geomspace(2.5 * period, end, 44))))
    h = evolve(el, f["aom"], times, p["density_factor"])
    stats = []
    for k, t in enumerate(times):
        ok = np.isfinite(h["a"][k])
        a, e = h["a"][k][ok], h["e"][k][ok]
        u = h["argp"][k][ok] + h["M"][k][ok]
        stats.append({"t_s": float(t), "in_orbit": int(ok.sum()), "along_deg": _spread(u) if ok.any() else None, "plane_deg": _spread(h["raan"][k][ok]) if ok.any() else None,
                      "crossing": int(((a * (1 - e) - R_EARTH < p["watch_km"]) & (a * (1 + e) - R_EARTH > p["watch_km"])).sum()),
                      "passes_1km_year": passes_per_year(h["a"][k], h["e"][k], p["watch_km"], 1.0) * f["predicted"] / n})
    ring = next((s["t_s"] for s in stats if (s["along_deg"] or 0) > 300), None)
    shell = next((s["t_s"] for s in stats if (s["plane_deg"] or 0) > 300), None)
    show = np.argsort(-f["size_m"])[:400] if n > 400 else np.arange(n)
    pack = lambda x, d: [[None if not np.isfinite(q) else round(float(q), d) for q in row] for row in x[:, show]]  # noqa: E731
    dv = np.linalg.norm(f["dv_m_s"], axis=1)
    return {"provenance": "hypothetical_simulation", "params": p, "event": {**info, "predicted_fragments": f["predicted"], "simulated": n, "sampled": f["predicted"] > n + 1, "median_dv_m_s": float(np.median(dv)), "median_size_m": float(np.median(f["size_m"])),
                                                                            "simulated_mass_kg": float(f["mass_kg"].sum() * f["predicted"] / n)},
            "period_s": period, "times_s": times.tolist(), "stats": stats, "ring_s": ring, "shell_s": shell,
            "fragments": {"size_m": np.round(f["size_m"][show], 3).tolist(), "aom": np.round(f["aom"][show], 4).tolist(), "i": np.round(el["i"][show], 5).tolist(),
                          "a": pack(h["a"], 2), "e": pack(h["e"], 5), "raan": pack(h["raan"], 4), "argp": pack(h["argp"], 4), "M": pack(h["M"], 3)}}


def reentry(altitude_km: float, area_to_mass: float, density_factor: float = 1.0, years: float = 100.0) -> dict:
    """How long a circular orbit lasts, at the chosen air density and at half and three times it (quiet and active Sun)."""
    curves = []
    for f in (0.5, 1.0, 3.0):
        el = {k: np.array([x]) for k, x in (("a", R_EARTH + altitude_km), ("e", 0.0), ("i", 0.9), ("raan", 0.0), ("argp", 0.0), ("M", 0.0))}
        end = years * 365.25 * DAY
        gone = float(evolve(el, np.array([area_to_mass]), np.array([0.0, end]), density_factor * f)["gone_s"][0])
        last = min(gone, end)
        t = last * (1 - np.linspace(1, 0, 90) ** 3)  # finer towards the end, where everything happens
        h = evolve(el, np.array([area_to_mass]), t, density_factor * f)
        alt = h["a"][:, 0] - R_EARTH
        curves.append({"factor": f, "lifetime_days": gone / DAY if math.isfinite(gone) else None, "t_days": (t / DAY).tolist(), "alt_km": [REENTRY_KM if not np.isfinite(x) else round(float(x), 2) for x in alt]})
    return {"curves": curves, "limit_years": years}


def cascade(p: dict) -> dict:
    """Particle-in-a-box model of one altitude shell (after Kessler & Cour-Palais 1978 and Talent 1992): intact objects N and
    fragments F of at least 10 cm. Only collisions that shatter an intact object are
    counted (40 J/g). Objects are spread evenly over the shell and all collisions are averages, so this shows the
    mechanism and its tendencies, not a forecast."""
    lo, thick = p["altitude_km"] - p["thickness_km"] / 2, p["thickness_km"]
    volume = 4 / 3 * math.pi * ((R_EARTH + lo + thick) ** 3 - (R_EARTH + lo) ** 3)
    year, v, mass, area = 365.25 * DAY, 10.0, p["mass_kg"], p["area_m2"]
    def fall_years(aom):  # time to sink through the shell
        da, _ = drag_rates(np.array([R_EARTH + p["altitude_km"]]), np.array([0.0]), np.array([aom]), p["density_factor"])
        return thick / max(float(-da[0]) * year, 1e-12)
    t_n, t_f = fall_years(area / mass), fall_years(0.1)
    sample = fragments("collision", mass, 0.1, False, np.random.default_rng(1), 20000 if mass > 9000 else 4000)["mass_kg"]
    lethal = float((sample >= CATASTROPHIC_J_G * 2 * mass * 1000 / (v * 1000) ** 2).mean())  # only these can shatter an intact object
    cross_nn, cross_nf = 4 * area * 1e-6, (math.sqrt(area / math.pi) + 0.1) ** 2 * math.pi * 1e-6  # km^2
    k_nn, k_nf = cross_nn * v * year / volume, cross_nf * v * year / volume * lethal
    born_nn, born_nf = fragment_count("collision", 0.1, 2 * mass), fragment_count("collision", 0.1, mass)

    def run(launches: float, removed: float):
        n, f, hits, rows = float(p["objects"]), float(p["fragments"]), 0.0, []
        dt = 0.1
        for s in range(int(p["years"] / dt) + 1):
            if s % 20 == 0:
                rows.append([round(s * dt, 1), round(n, 1), round(f, 1), round(hits, 3)])
            nn, nf = 0.5 * k_nn * n * n, k_nf * n * f
            n = max(0.0, n + dt * (launches - min(removed, n / dt) - n / t_n - 2 * nn - nf))
            f = max(0.0, f + dt * (born_nn * nn + born_nf * nf - f / t_f))
            hits += dt * (nn + nf)
        return rows
    return {"provenance": "hypothetical_simulation", "params": p, "fall_years": {"intact": t_n, "fragment": t_f}, "lethal_share": lethal, "fragments_per_collision": {"two_intact": born_nn, "intact_and_fragment": born_nf},
            "first_year_collisions": 0.5 * k_nn * p["objects"] ** 2 + k_nf * p["objects"] * p["fragments"],
            "runs": [{"id": "as_now", "name": "Launches go on", "rows": run(p["launches"], 0)}, {"id": "stop", "name": "No more launches", "rows": run(0, 0)},
                     {"id": "remove", "name": f"No launches, {p['removed']:g} removed a year", "rows": run(0, p["removed"])}]}
