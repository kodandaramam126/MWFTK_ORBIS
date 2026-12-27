"""The xenon veil: AEGIS-01 flies past a dead object and blows a short jet of its own xenon across the object's path.

The object meets the gas at orbital speed and is slowed by about a centimetre a second. Hours later it arrives somewhere else, and
a collision between two dead objects, which nobody can steer, does not happen. No touching, no matching of orbits, no dust.

Known before us: nudging a dead object with a cloud brought up by a suborbital rocket (Dupont, Missonnier, Rommelaere & Bonnal,
EUCASS 2019-724) and pushing it with an engine plume after a rendezvous. OUR proposal is the combination: a satellite that is already
up there, a fast flyby, and the propellant of its plasma engine. Not tested anywhere.

Model: steady free jet, density = flow * f(angle) / (speed * r^2) with f ~ cos^K; free-molecular drag 0.5 CD A rho v^2; the push is
summed along the straight path through the jet; the drift afterwards is Clohessy-Wiltshire (physics.response).
"""
from __future__ import annotations

import math

import numpy as np

from app.aegis import launch as ln, physics as ph, spacecraft as sc

G0, MU, RE = ln.G0, ln.MU, ln.RE
XE = 8.314462618 / 0.131293  # J/(kg K)
GAMMA, T0 = 5 / 3, 300.0  # one-atom gas, bottle at room temperature
U = math.sqrt(2 * GAMMA / (GAMMA - 1) * XE * T0)  # final speed of the jet
K = 20  # half of the gas leaves within 14.6 degrees of the axis (assumed; a plain conical nozzle)
OPEN_S = 0.30  # the valve is open this long
BOTTLE_PA = 8e6
CD, CD_RANGE = 2.2, (2.0, 2.5)  # flat to round bodies in free-molecular flow
SIGMA_S, SIGMA_AREA = 0.005, 0.25  # what AEGIS does not know at the flyby: the moment and the area of the object; the place is an input
SUNLIT = 0.62

SOURCES = {
    "iras": {"title": "Space.com: IRAS and GGSE-4 pass each other, 29 January 2020", "url": "https://www.space.com/no-satellite-crash-of-space-junk-iras-ggse-4.html"},
    "cosmos": {"title": "NASASpaceflight: Cosmos 2004 and a Chinese rocket stage, 16 October 2020", "url": "https://www.nasaspaceflight.com/2020/10/leolabs-tracking-high-risk-collision-probability/"},
    "cloud": {"title": "Dupont et al., Just-in-time collision avoidance mission, EUCASS 2019-724", "url": "https://www.eucass.eu/doi/EUCASS2019-0724.pdf"},
}
# Real close calls: height, speed, masses and miss distance as reported. The areas are our estimates, and so is everything that AEGIS does.
CASES = {
    "pair": {"name": "Two dead rocket stages (made up)", "real": False, "h_km": 560.0, "speed_km_s": 10.7, "miss_m": 0.0, "nudged": {"name": "Rocket stage A", "mass_kg": 1400.0, "area_m2": 14.0}, "other": {"name": "Rocket stage B", "mass_kg": 1400.0}, "assumed": "Everything in this example is made up."},
    "iras": {"name": "IRAS and GGSE-4, January 2020", "real": True, "h_km": 900.0, "speed_km_s": 14.7, "miss_m": 47.0, "nudged": {"name": "GGSE-4", "mass_kg": 85.0, "area_m2": 0.6}, "other": {"name": "IRAS", "mass_kg": 1083.0}, "source": SOURCES["iras"], "assumed": "GGSE-4's area of 0.6 m² is our estimate."},
    "cosmos": {"name": "Cosmos 2004 and a rocket stage, October 2020", "real": True, "h_km": 991.0, "speed_km_s": 14.6, "miss_m": 11.0, "nudged": {"name": "Cosmos 2004", "mass_kg": 800.0, "area_m2": 6.0}, "other": {"name": "CZ-4C rocket stage", "mass_kg": 2000.0}, "source": SOURCES["cosmos"], "assumed": "The speed, the stage's 2,000 kg and the 6 m² of Cosmos 2004 are our estimates."},
}


def column(distance, v, kg, ds=0.0, dz=0.0, dt=0.0, n=281):
    """Gas met on the way through the jet [kg/m^2]. distance: from the nozzle [m]; ds, dz: errors along the jet and across it [m];
    dt: error of the moment [s]. Arrays are allowed for the errors."""
    ds, dz, dt = (np.atleast_1d(np.asarray(q, float))[:, None] for q in (ds, dz, dt))
    y = np.linspace(-3 * distance, 3 * distance, n)[None, :]  # along the path
    x = distance + ds
    r = np.sqrt(x * x + y * y + dz * dz)
    cos = np.clip(x / r, 0, 1)
    left = y / v + dt - r / U + distance * 1.02 / U  # when this gas left the valve, relative to the middle of the opening
    rho = (np.abs(left) <= OPEN_S / 2) * kg / OPEN_S * (K + 1) / (2 * math.pi) * cos ** K / (U * r * r)
    return np.trapezoid(rho, y[0], axis=1), rho.max(axis=1)


def push(case: dict, kg: float, distance: float, angle: float, **err) -> dict:
    """Change of the object's velocity. angle: between the two orbits at the flyby [deg]."""
    vo = math.sqrt(MU / (RE + case["h_km"] * 1000))
    v = 2 * vo * math.sin(math.radians(angle) / 2)
    gas, rho = column(distance, v, kg, **err)
    o = case["nudged"]
    dv = 0.5 * CD * o["area_m2"] / o["mass_kg"] * v * gas
    half = math.radians(angle) / 2
    return {"v": v, "gas": gas, "rho": rho, "dv": dv, "along": -dv * math.sin(half), "across": dv * math.cos(half)}


def meet(case: dict, along, across, hours) -> np.ndarray:
    """Distance at which the two dead objects pass each other [m], after a push `hours` earlier. In a head-on encounter only a small
    part of the shift counts: moving along the shared line does not move the object out of the way."""
    a = RE + case["h_km"] * 1000
    n, v = math.sqrt(MU / a ** 3), math.sqrt(MU / a)
    tau = np.asarray(hours, float) * 3600
    M = ph.response(n, tau)
    d = M[..., :, 1] * np.asarray(along)[..., None] + M[..., :, 2] * np.asarray(across)[..., None]
    half = math.asin(min(1.0, case["speed_km_s"] * 1000 / (2 * v)))
    rel = np.array([0.0, math.sin(half), math.cos(half)])  # relative velocity in the object's radial, along, across axes
    gaps = []
    for side in (-1, 1):  # nobody published on which side the other one passed: take the worse one
        q = d + side * np.array([case["miss_m"], 0.0, 0.0])
        gaps.append(np.linalg.norm(q - (q @ rel)[..., None] * rel, axis=-1))
    return np.minimum(*gaps)


def fragments(kg: float, size_m: float) -> float:
    """NASA standard break-up model, total destruction: pieces larger than size_m."""
    return 0.1 * kg ** 0.75 * size_m ** -1.71


def study(p: dict) -> dict:
    c, kg, L, ang, hrs = CASES[p["case"]], p["xenon_kg"], p["distance_m"], p["angle_deg"], p["hours"]
    sigma = p["sigma_m"]
    a = RE + c["h_km"] * 1000
    vo = math.sqrt(MU / a)
    x = {k: float(np.ravel(q)[0]) for k, q in push(c, kg, L, ang).items()}
    N = 4000
    g = np.random.default_rng(20)
    err = {"ds": g.normal(0, sigma, N), "dz": g.normal(0, sigma, N), "dt": g.normal(0, SIGMA_S, N)}
    s = push(c, kg, L, ang, **err)
    k = np.clip(g.normal(1, SIGMA_AREA, N), 0.3, None) * g.uniform(*CD_RANGE, N) / CD
    along, across = s["along"] * k, s["across"] * k
    gaps = meet(c, along, across, np.full(N, hrs))
    tau = np.array(hrs * 3600.0)
    M = ph.response(math.sqrt(MU / a ** 3), tau)
    moved = M[:, 1] * x["along"] + M[:, 2] * x["across"]
    curve = [float(q) for q in np.linspace(1, 72, 72)]
    many = [np.percentile(meet(c, along[:1500], across[:1500], np.full(1500, h)), (5, 50, 95)) for h in curve]
    m = sc.MASS_KG
    kick = kg * U * (K + 1) / (K + 2) / m
    ve = sc.HALL["isp_s"] * G0
    undo = m * (1 - math.exp(-kick / ve))
    climb = abs(math.sqrt(MU / (RE + 550e3)) - vo)
    fuel = m * (1 - math.exp(-climb / ve))
    days = lambda dv: m * dv / sc.HALL["thrust_n"] / SUNLIT / 86400  # noqa: E731
    seconds = 2 * L * math.tan(math.radians(14.6)) / x["v"]
    heat = 0.5 * x["gas"] * x["v"] ** 2  # J/m^2 if all the energy of the gas stays in the skin
    from app.aegis import sling
    can = sling.cargo()
    total = c["nudged"]["mass_kg"] + c["other"]["mass_kg"]
    after = float(np.median(gaps))
    return {
        "provenance": "hypothetical_simulation", "params": p, "case": {k: v for k, v in c.items()}, "speed_m_s": x["v"], "jet_m_s": U, "gas_g_m2": 1000 * x["gas"], "dv_mm_s": 1000 * x["dv"], "along_mm_s": 1000 * x["along"], "touched_g": 1000 * x["gas"] * c["nudged"]["area_m2"],
        "moved_rtn_m": [float(q) for q in moved], "orbit_m_s": vo, "meet_deg": 2 * math.degrees(math.asin(min(1.0, c["speed_km_s"] * 1000 / (2 * vo)))), "jet": {"k": K, "open_s": OPEN_S, "speed_m_s": U, "lead": 1.02}, "gap_before_m": c["miss_m"], "gap_after_m": after, "gap_low_m": float(np.percentile(gaps, 5)), "gap_high_m": float(np.percentile(gaps, 95)), "shift_m": float(3 * abs(x["along"]) * hrs * 3600), "head_on_share": math.sqrt(max(0.0, 1 - (c["speed_km_s"] * 1000 / (2 * vo)) ** 2)),
        "missed_share": float(np.mean(s["gas"] < 0.1 * x["gas"])), "curve": [{"h": h, "low": float(q[0]), "mid": float(q[1]), "high": float(q[2])} for h, q in zip(curve, many)],
        "distance_curve": [{"m": float(d), "mm_s": 1000 * float(push(c, kg, d, ang)["dv"][0])} for d in np.linspace(60, 600, 28)],
        "aegis": {"kick_m_s": kick, "force_n": kg / OPEN_S * U, "load_g": kg / OPEN_S * U / m / G0, "undo_g": 1000 * undo, "undo_h": 24 * days(kick), "climb_m_s": climb, "climb_kg": fuel, "climb_days": days(climb), "sigmas": L / sigma,
                  "throat_cm2": 1e4 * kg / OPEN_S * math.sqrt(XE * T0) / (BOTTLE_PA * math.sqrt(GAMMA) * (2 / (GAMMA + 1)) ** ((GAMMA + 1) / (2 * (GAMMA - 1)))), "open_ms": 1000 * OPEN_S, "flight_s": L / U},
        "object": {"ms": 1000 * seconds, "pressure_pa": CD / 2 * x["rho"] * x["v"] ** 2, "force_n": CD / 2 * x["rho"] * x["v"] ** 2 * c["nudged"]["area_m2"], "heat_j_m2": heat, "warm_k": heat / (2700 * 0.001 * 900), "atom_ev": 0.5 * sc.GASES["xenon"]["u"] * sc.AMU * x["v"] ** 2 / sc.E_CHARGE, "ionise_ev": sc.GASES["xenon"]["ev"]},
        "plasma_alone_mm_s": 1000 * sc.HALL["thrust_n"] * seconds / c["nudged"]["mass_kg"], "saves": {"per_tank": int(sc.XENON_KG // (kg + undo)), "per_sling": int(can["xenon_total_kg"] // (kg + undo))},
        "prevented": {"kg": total, "over_10cm": fragments(total, 0.1), "over_1cm": fragments(total, 0.01)},
        "sources": SOURCES, "assumed": [f"the object's place is known to {sigma:.0f} m and the moment to {1000 * SIGMA_S:.0f} ms at the flyby", "a valve that lets out the xenon in 0.3 seconds", "a cone-shaped jet with half of the gas within 15°", c["assumed"]],
    }
