"""A sling (kinetic launcher) flight from the first turn of the arm to orbit, carrying rugged xenon canisters.

Published, SpinLaunch's orbital design: 100 m chamber, up to 8,000 km/h, about 200 kg of cargo. Everything else here is OUR estimate:
the masses of the projectile, its engines and drag, the arm's material, the hour of spin-up, the site. No such machine has
reached orbit. Motion: point mass in the launch plane, inverse-square gravity, US Standard Atmosphere 1976 turning with the Earth, RK4.
"""
from __future__ import annotations

import math
from functools import lru_cache

from app.aegis import launch as ln

G0, MU, RE = ln.G0, ln.MU, ln.RE
R, V = ln.SLING["radius_m"], ln.SLING["speed_m_s"]
W = V / R  # rad/s at release
SPIN_S = 3600.0
SITE = {"name": "A made-up red-earth plain on India's east coast", "lat_deg": 17.7, "lon_deg": 83.3, "height_m": 100.0}
AZIMUTH = 180 - math.degrees(math.asin(math.cos(math.radians(ln.INCLINATION)) / math.cos(math.radians(SITE["lat_deg"]))))  # straight into AEGIS-01's orbit plane
SURFACE = ln.OMEGA * math.cos(math.radians(SITE["lat_deg"])) * math.sin(math.radians(AZIMUTH))
TUNNEL_M = 60.0  # from the release point to the cover at the mouth
DIAMETER, LENGTH, CD = 1.1, 13.5, 0.12
SHELL_KG, CARGO_KG = 1500.0, 200.0
# empty mass: 20 % of the propellant. The tank walls alone need about 13 %, because the liquid presses sideways at 10,000 g.
STAGES = ({"name": "First engine stage", "propellant": 5400.0, "empty": 1080.0, "isp": 320.0, "thrust": 150e3},
          {"name": "Second engine stage", "propellant": 1516.0, "empty": 304.0, "isp": 330.0, "thrust": 25e3})
MASS = SHELL_KG + CARGO_KG + sum(s["propellant"] + s["empty"] for s in STAGES)
SHELL_KM = 60.0  # the shell opens above this height
FIBRE = {"density": 1600.0, "stress": 2.5e9}  # carbon fibre laid along the arm, 3.5 GPa with a factor of 1.4
COUNTER_R = 12.0


def spin(t: float) -> dict:
    """The arm at t seconds before release (negative). Constant motor power, so the load grows evenly with time."""
    share = min(1.0, max(0.0, 1 + t / SPIN_S))
    w = W * math.sqrt(share)
    return {"rpm": w * 30 / math.pi, "v_m_s": w * R, "g": w * w * R / G0}


def machine() -> dict:
    rho, s, pull = FIBRE["density"], FIBRE["stress"], MASS * W * W * R
    area = lambda r: pull / s * math.exp(rho * W * W * (R * R - r * r) / (2 * s))  # equal stress everywhere  # noqa: E731
    n = 2000
    rs = [(i + 0.5) * R / n for i in range(n)]
    arm = sum(rho * area(r) for r in rs) * R / n
    moment = sum(rho * area(r) * r for r in rs) * R / n
    inertia = sum(rho * area(r) * r * r for r in rs) * R / n
    counter = (MASS * R + moment) / COUNTER_R
    let_go = MASS * R / COUNTER_R
    energy = 0.5 * W * W * (MASS * R * R + inertia + counter * COUNTER_R ** 2)
    return {"rpm": W * 30 / math.pi, "turns_per_s": W / (2 * math.pi), "g": W * W * R / G0, "pull_mn": pull / 1e6, "pull_tonnes": pull / G0 / 1000, "arm_kg": arm, "arm_tip_m2": area(R), "arm_root_m2": area(0), "counterweight_kg": counter, "counter_release_kg": let_go,
            "counter_release_gj": 0.5 * let_go * (W * COUNTER_R) ** 2 / 1e9, "projectile_gj": 0.5 * MASS * V * V / 1e9, "energy_gj": energy / 1e9, "energy_mwh": energy / 3.6e9, "power_mw": energy / SPIN_S / 1e6, "tunnel_ms": 1000 * TUNNEL_M / V, "turn_in_tunnel_deg": math.degrees(TUNNEL_M / R),
            "timing_us": 1e6 * math.radians(0.1) / W, "tank_mpa": 1000 * W * W * R * (DIAMETER - 0.1) / 1e6}


def fly(angle: float, x, dt: float = 0.05, full: bool = False) -> dict:
    """x: pitch of stage 1 [deg above the horizon], coast [s], pitch of stage 2 [deg], burn of stage 2 [s]."""
    p1, coast, p2, burn2 = x
    r, v = [0.0, RE + SITE["height_m"]], [V * math.cos(math.radians(angle)) + SURFACE * RE, V * math.sin(math.radians(angle))]
    flow = [s["thrust"] / (s["isp"] * G0) for s in STAGES]
    burn1 = STAGES[0]["propellant"] / flow[0]
    m, t, shell, rows, marks, nxt = MASS, 0.0, None, [], {}, 0.0

    def acc(t, r, v, m):
        rm = math.hypot(*r)
        up, fwd = (r[0] / rm, r[1] / rm), (r[1] / rm, -r[0] / rm)
        va = (v[0] - SURFACE * rm * fwd[0], v[1] - SURFACE * rm * fwd[1])
        s, h = math.hypot(*va), rm - RE
        _, rho, c = ln.air(h) if h < 180e3 else (0, 0.0, 276.0)
        q = 0.5 * rho * s * s
        F, pitch = 0.0, math.degrees(math.atan2(va[0] * up[0] + va[1] * up[1], va[0] * fwd[0] + va[1] * fwd[1]))
        if shell is not None:
            k = t - shell - 8
            if k < burn1 + 3:
                F, pitch = (STAGES[0]["thrust"] if 0 <= k < burn1 else 0.0), p1
            else:
                k -= burn1 + 3 + coast
                F, pitch = (STAGES[1]["thrust"] if 0 <= k < burn2 else 0.0), p2 if k > -60 else p1 + (p2 - p1) * min(1, (k + coast) / max(1, coast - 60))
        a = math.radians(pitch)
        D = q * math.pi * DIAMETER ** 2 / 4 * CD
        g = MU / rm ** 3
        d = (up[0] * math.sin(a) + fwd[0] * math.cos(a), up[1] * math.sin(a) + fwd[1] * math.cos(a))
        return ((F * d[0] - D * va[0] / s) / m - g * r[0], (F * d[1] - D * va[1] / s) / m - g * r[1], F, D, q, s, h, pitch, s / c, up, fwd)

    end, stops = 4000.0, []
    while t < end - 1e-9:
        now = acc(t, r, v, m)
        if shell is None and now[6] >= SHELL_KM * 1000:
            shell = t
            on1 = t + 8
            out1, on2 = on1 + burn1, on1 + burn1 + 3 + coast
            end = on2 + burn2
            stops = [on1, out1, out1 + 3, on2, end]
            marks = {"shell": t, "on1": on1, "out1": out1, "sep1": out1 + 3, "on2": on2, "out2": end}
            m -= SHELL_KG
            now = acc(t, r, v, m)
        if shell is None and (math.hypot(*r) < RE or t > 400):
            return {"ok": False}
        step = min([dt if t < 12 else 0.5] + [e - t for e in stops if e - t > 1e-9])
        if full and t >= nxt - 1e-9 or full and t in stops:
            rows.append(_row(t, r, v, m, now))
            nxt = t + (0.05 if t < 1 else 0.25 if t < 12 else 2.0)
        mid = t + step / 2
        r2, v2 = [r[i] + v[i] * step / 2 for i in (0, 1)], [v[i] + now[i] * step / 2 for i in (0, 1)]
        dm = now[2] and flow[0 if shell is not None and t < stops[2] else 1] * step
        a2 = acc(mid, r2, v2, m - dm / 2)
        r3, v3 = [r[i] + v2[i] * step / 2 for i in (0, 1)], [v[i] + a2[i] * step / 2 for i in (0, 1)]
        a3 = acc(mid, r3, v3, m - dm / 2)
        r4, v4 = [r[i] + v3[i] * step for i in (0, 1)], [v[i] + a3[i] * step for i in (0, 1)]
        a4 = acc(t + step - 1e-7, r4, v4, m - dm)
        r = [r[i] + step / 6 * (v[i] + 2 * v2[i] + 2 * v3[i] + v4[i]) for i in (0, 1)]
        v = [v[i] + step / 6 * (now[i] + 2 * a2[i] + 2 * a3[i] + a4[i]) for i in (0, 1)]
        m, t = m - dm, t + step
        for e in stops:
            if abs(t - e) < 1e-9:
                t = e
        if stops and t == stops[2]:
            m -= STAGES[0]["empty"]
    if full:
        rows.append(_row(t, r, v, m, (*acc(t, r, v, m)[:2], 0.0, *acc(t, r, v, m)[3:])))
    rm = math.hypot(*r)
    vr, vh = (v[0] * r[0] + v[1] * r[1]) / rm, (v[0] * r[1] - v[1] * r[0]) / rm
    return {"ok": True, "h_km": (rm - RE) / 1000, "vr": vr, "vh": vh, "circular": math.sqrt(MU / rm), "mass": m, "used2": flow[1] * burn2, "marks": marks, "rows": rows}


def _row(t, r, v, m, f):
    rm = math.hypot(*r)
    return {"t": round(t, 3), "h_km": round((rm - RE) / 1000, 5), "down_km": round((math.atan2(r[0], r[1]) - SURFACE * t) * RE / 1000, 5), "v_m_s": round(math.hypot(*v), 2), "air_m_s": round(f[5], 2), "pitch_deg": round(f[7], 3), "thrust_kn": round(f[2] / 1000, 2), "drag_kn": round(f[3] / 1000, 3), "q_kpa": round(f[4] / 1000, 4),
            "mach": round(f[8], 2), "g": round((f[2] - f[3]) / m / G0, 3), "mass_kg": round(m, 1)}


ANGLE = 45.0
STEERING = (34.0, 109.082, -7.181, 172.2075)  # solve(45, 34): needs the least propellant of all angles from 40 to 60 deg


def solve(angle: float, p1: float, guess=STEERING):
    """The coast, second pitch and second burn that end in a circular orbit at AEGIS-01's first height, for a given first pitch."""
    from scipy.optimize import least_squares

    def miss(y):
        a = fly(angle, (p1, *y), 0.1)
        return [9, 9, 9] if not a["ok"] else [(a["h_km"] - ln.ORBIT_KM) / 5, a["vr"] / 20, (a["vh"] - a["circular"]) / 20]
    s = least_squares(miss, guess[1:], x_scale=(20, 5, 10), bounds=((0, -40, 20), (900, 60, 400)), max_nfev=60)
    return (p1, *s.x), 2 * s.cost


def cargo() -> dict:
    """Xenon canisters built for the load, and how many fit into the published 200 kg."""
    c = ln.sling()["canister"]
    each = c["xenon_kg"] + c["shell_kg"]
    n = int(CARGO_KG * 0.92 // each)  # 8 % for the rack
    return {**c, "count": n, "each_kg": each, "xenon_total_kg": n * c["xenon_kg"], "rack_kg": CARGO_KG - n * each, "satellite_refills": n * c["xenon_kg"] / 4.0}


def breaking() -> list[dict]:
    """When AEGIS-01's parts would fail during the spin-up. The load grows evenly, so the time follows directly from the limit."""
    top = W * W * R / G0
    rows = [{"part": x["part"], "why": x["why"], "g": 1 / x["times"]} for x in ln.survival(1.0)]
    return sorted(({**x, "t": -SPIN_S * (1 - x["g"] / top), "after_s": SPIN_S * x["g"] / top, "rpm": W * math.sqrt(x["g"] / top) * 30 / math.pi} for x in rows), key=lambda x: x["g"])


CENTRE_M, LEG_M = 62.0, 34.0  # the axle above the ground; from the wheel's plane to its feet, on each side


def stand() -> dict:
    """Does the upright wheel stand by itself? Its flat lids must carry the outside air, and that makes it heavy. The storm then has to
    lift all of this weight over the feet on one side. Clamped round plate, hollow section 3 m deep, steel at 250 MPa."""
    lid, depth, steel, p = 53.0, 3.0, 250e6, 101325.0
    skin = 0.2 * p * lid ** 2 / (depth * steel)  # M = (3 + nu) p R^2 / 16 in the middle
    area = math.pi * lid ** 2
    mass = 2 * 2 * area * skin * 0.6 * 7850  # two lids of two skins, 40 % saved towards the rim
    storm = 0.5 * 1.225 * 60.0 ** 2 * 1.2 * math.pi * 55.5 ** 2
    return {"air_on_lid_tonnes": p * area / G0 / 1000, "skin_mm": 1000 * skin, "steel_tonnes": mass / 1000, "storm_m_s": 60.0, "storm_tonnes": storm / G0 / 1000, "tipping_safety": mass * G0 * LEG_M / (storm * CENTRE_M)}


@lru_cache(maxsize=1)
def study() -> dict:
    a = fly(ANGLE, STEERING, 0.05, True)
    rows, k, m = a["rows"], a["marks"], machine()
    peak = max(rows, key=lambda x: x["q_kpa"])
    gas = [s["propellant"] for s in STAGES]
    left = STAGES[1]["propellant"] - a["used2"]
    dv = STAGES[0]["isp"] * G0 * math.log((MASS - SHELL_KG) / (MASS - SHELL_KG - gas[0])) + STAGES[1]["isp"] * G0 * math.log((a["mass"] + a["used2"]) / a["mass"])
    leaves = next(x for x in rows if x["h_km"] >= SHELL_KM)
    ev = [("start", "The arm starts to turn", -SPIN_S, "The air has been pumped out of the chamber. An electric motor turns the arm for an hour."),
          ("ten", "Already 1,000 g", -SPIN_S * (1 - 1000 / m["g"]), "Six minutes in. A person of 70 kg would weigh as much as 70 tonnes."),
          ("half", "Half of the final load", -SPIN_S / 2, f"{spin(-SPIN_S / 2)['rpm']:.0f} turns a minute. The arm pulls outwards harder and harder."),
          ("quarter", "Fifteen minutes to go", -900.0, f"{spin(-900)['rpm']:.0f} turns a minute, {spin(-900)['v_m_s'] * 3.6:,.0f} km/h. The projectile flies along the wall faster than any fighter jet."),
          ("full", "Full speed", -5.0, f"{m['turns_per_s']:.0f} turns every second. The projectile pulls on the arm like {round(m['pull_tonnes'], -3):,.0f} tonnes."),
          ("release", "Let go!", 0.0, f"The clamp opens within {m['timing_us']:.0f} millionths of a second, or the throw goes wide. A counterweight drops at the same instant, or the bearing would be torn out."),
          ("burst", "Through the cover", TUNNEL_M / V, f"It bursts through a thin cover into thick air at {V * 3.6:,.0f} km/h. The nose meets {peak['q_kpa'] / 1000:.0f} MPa, thirty times the air pressure we live in."),
          ("ten_km", "Above the weather", next(x["t"] for x in rows if x["h_km"] >= 12), "Seconds later the worst is over. No engine is running: it coasts on the throw alone."),
          ("shell", "The shell opens", k["shell"], f"There is no air left to protect against. The throw brought it to {SHELL_KM:.0f} km at {leaves['air_m_s'] * 3.6:,.0f} km/h."),
          ("on1", "First engine starts", k["on1"], "The sling cannot reach orbit by itself. Now a small rocket takes over."), ("sep1", "First engine stage falls away", k["sep1"], "It has burned 5.4 tonnes of propellant."),
          ("on2", "Second engine starts", k["on2"], "Near the top of the arc it pushes sideways, until it falls around the Earth instead of back down."), ("orbit", "In orbit", k["out2"], f"{ln.ORBIT_KM:.0f} km up, in the same plane as AEGIS-01, with {left:.0f} kg of propellant left."),
          ("free", "The canisters are free", k["out2"] + 40, "A servicing craft can now collect them and bring them to AEGIS-01.")]
    at = lambda t: min(rows, key=lambda x: abs(x["t"] - t))  # noqa: E731
    return {"provenance": "hypothetical_simulation", "site": {**SITE, "azimuth_deg": AZIMUTH}, "angle_deg": ANGLE, "spin_s": SPIN_S, "omega": W, "arm_m": R, "counter_m": COUNTER_R, "tunnel_m": TUNNEL_M, "mass_kg": MASS, "shell_kg": SHELL_KG, "cargo_kg": CARGO_KG, "stages": STAGES, "machine": m, "stand": stand(), "cargo": cargo(), "breaking": breaking(), "marks": k, "rows": rows,
            "events": [{"id": i, "name": n, "t": round(t, 3), "say": w} for i, n, t, w in ev], "peak_q_kpa": peak["q_kpa"], "coast_loss_m_s": V - at(k["shell"])["air_m_s"], "propellant_left_kg": left, "delta_v_m_s": dv, "propellant_kg": sum(gas), "final": {"h_km": a["h_km"], "v_m_s": a["vh"], "circular_m_s": a["circular"], "vr_m_s": a["vr"]},
            "rocket_propellant_kg": sum(s["propellant"] for s in ln.STAGES), "published": {"radius_m": R, "speed_km_h": V * 3.6, "cargo_kg": CARGO_KG, "source": ln.SLING["source"]},
            "assumed": ["the projectile's 10 tonnes and how they are divided", "engines, tanks and electronics that survive 10,000 g", "low drag, and a nose that survives the heat", "carbon fibre stressed to 2.5 GPa", "an hour of spin-up", "a clamp that also stops the projectile's own turning"]}
