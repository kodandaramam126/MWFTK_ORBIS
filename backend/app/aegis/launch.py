"""Getting AEGIS-01 into space: a rocket ascent checked against a real flight, and an honest test of a ground sling.

Rocket: the published figures of ISRO's SSLV (propellant masses, action times, vacuum thrust, size, launch azimuth: isro.gov.in,
SSLV-D2). Empty masses, nozzle sizes, drag and steering are NOT published and are estimated here; `calibrated` lists them. The model is
checked against ISRO's own SSLV-D2 flight profile. It is a study, not a mission plan, and ISRO is not involved.

Motion: point mass in the launch plane, inverse-square gravity, US Standard Atmosphere 1976 turning with the Earth, RK4.
"""
from __future__ import annotations

import bisect
import math
from functools import lru_cache

from app.aegis import spacecraft as sc
from app.aegis.physics import CD, density
from app.orbital_physics.twobody import MU_EARTH, R_EARTH

G0, MU, RE = 9.80665, MU_EARTH * 1e9, R_EARTH * 1e3
OMEGA = 7.2921159e-5
SITE = {"name": "Satish Dhawan Space Centre, Sriharikota", "lat_deg": 13.72, "azimuth_deg": 135.0}
SURFACE = OMEGA * math.cos(math.radians(SITE["lat_deg"])) * math.sin(math.radians(SITE["azimuth_deg"]))  # rad/s of the ground along the flight direction
INCLINATION = 37.2  # published; the launch azimuth alone would give 46.6 deg, so the upper stages turn the orbit sideways

# propellant kg, action time s, peak vacuum thrust kN, diameter m, length m: ISRO. Specific impulse s, empty mass kg, nozzle exit m^2: estimated.
STAGES = ({"id": "ss1", "name": "First stage (SS1)", "propellant": 87000.0, "burn": 114.6, "peak_kn": 2496.0, "diameter": 2.0, "length": 22.5, "isp": 272.0, "empty": 14500.0, "exit": 2.2},
          {"id": "ss2", "name": "Second stage (SS2)", "propellant": 7700.0, "burn": 124.0, "peak_kn": 234.2, "diameter": 2.0, "length": 3.2, "isp": 288.0, "empty": 1250.0, "exit": 0.0},
          {"id": "ss3", "name": "Third stage (SS3)", "propellant": 4500.0, "burn": 103.9, "peak_kn": 160.0, "diameter": 1.7, "length": 2.8, "isp": 290.0, "empty": 560.0, "exit": 0.0})
FAIRING_KG, VTM_KG, VTM_PROPELLANT, VTM_ISP, VTM_N = 550.0, 420.0, 50.0, 285.0, 800.0
IGNITION = (0.0, 123.7, 394.0)  # s, SSLV-D2
SEPARATION = (124.0, 384.2, 674.9)
FAIRING_S, VTM_S, RELEASE_S = 158.4, 683.4, 785.1
REAL = (("SS2 ignition", 123.7, 94), ("Fairing separation", 158.4, 149), ("SS2 separation", 384.2, 423), ("SS3 ignition", 394.0, 429), ("SS3 separation", 674.9, 450))  # s, km: ISRO
D2_PAYLOAD = 176.5
ORBIT_KM = 450.0

# US Standard Atmosphere 1976 to 84.852 km (geopotential): base km, base K, K/km, base Pa
_LAYERS = ((0, 288.15, -6.5, 101325.0), (11, 216.65, 0.0, 22632.06), (20, 216.65, 1.0, 5474.889), (32, 228.65, 2.8, 868.0187), (47, 270.65, 0.0, 110.9063), (51, 270.65, -2.8, 66.93887), (71, 214.65, -2.0, 3.956420))
_BASES = [x[0] for x in _LAYERS]


def air(h_m: float) -> tuple[float, float, float]:
    """Pressure [Pa], density [kg/m^3] and speed of sound [m/s]."""
    if h_m > 86000:
        rho = density(h_m / 1000)
        return rho * 287.053 * 190, rho, 276.0
    z = max(0.0, h_m) / 1000
    z = z * 6356.766 / (6356.766 + z)
    b, t0, lapse, p0 = _LAYERS[bisect.bisect_right(_BASES, z) - 1]
    t = t0 + lapse * (z - b)
    p = p0 * math.exp(-34.1632 * (z - b) / t0) if lapse == 0 else p0 * (t0 / t) ** (34.1632 / lapse)
    return p, p / (287.053 * t), math.sqrt(1.4 * 287.053 * t)


def drag_coefficient(mach: float) -> float:
    """Slender launcher, engine burning: a generic curve (estimated)."""
    pts = ((0, 0.28), (0.7, 0.29), (1.05, 0.55), (1.5, 0.50), (2.5, 0.37), (4, 0.28), (7, 0.22), (30, 0.20))
    for (a, x), (b, y) in zip(pts, pts[1:]):
        if mach < b:
            return x + (y - x) * (mach - a) / (b - a)
    return 0.20


def _shape(s: dict):
    """Thrust over the burn: rises to the published peak and tails off, with the total impulse of the propellant."""
    mean = s["propellant"] * s["isp"] * G0 / s["burn"]
    peak = min(1.45, s["peak_kn"] * 1000 / mean)
    knots = [0.0, 0.04, 0.35, 0.80, 0.93, 1.0]
    lo, hi = 0.2, peak
    for _ in range(40):  # height of the shoulders that gives the right average
        mid = (lo + hi) / 2
        v = [0.5 * mid, mid, peak, mid, 0.45 * mid, 0.05]
        area = sum((b - a) * (x + y) / 2 for a, b, x, y in zip(knots, knots[1:], v, v[1:]))
        lo, hi = (mid, hi) if area < 1 else (lo, mid)
    return mean, knots, v


_SHAPES = [_shape(s) for s in STAGES]


def thrust(k: int, t: float) -> float:
    mean, knots, v = _SHAPES[k]
    x = t / STAGES[k]["burn"]
    if not 0 <= x < 1:
        return 0.0
    i = bisect.bisect_right(knots, x) - 1
    return mean * (v[i] + (v[i + 1] - v[i]) * (x - knots[i]) / (knots[i + 1] - knots[i]))


# steering: kick angle after lift-off [deg]; pitch above the horizon at SS2 ignition [deg]; at SS3 ignition [deg] and its rate [deg/s];
# yaw of both upper stages out of the launch plane [deg]. The second stage pitches down at a fixed rate.
STEERING = (4.6341, 37.6910, -4.0170, 0.0359, 26.9822)  # solve(270): AEGIS-01 and its adapter
STEERING_D2 = (4.6760, 37.4890, -3.6068, 0.0316, 30.3630)  # solve(176.5): the payload of SSLV-D2
SS2_RATE = -0.15


def fly(payload_kg: float, steering=STEERING, dt: float = 0.25, full: bool = False, end: float = 674.9):
    kick, b0, c0, c1, yaw = steering
    side = math.cos(math.radians(yaw))
    r, v = [0.0, RE], [SURFACE * RE, 0.0]  # x along the flight direction, y up at the pad
    upper = [s["propellant"] + s["empty"] for s in STAGES]
    mass = sum(upper) + FAIRING_KG + VTM_KG + VTM_PROPELLANT + payload_kg
    flows = [s["isp"] * G0 for s in STAGES]
    rows, t, stage, fairing, heat = [], 0.0, 0, True, 0.0

    def forces(t, r, v, m):
        rm = math.hypot(*r)
        up, fwd = (r[0] / rm, r[1] / rm), (r[1] / rm, -r[0] / rm)
        h = rm - RE
        wind = SURFACE * rm
        va = (v[0] - wind * fwd[0], v[1] - wind * fwd[1])
        s = math.hypot(*va)
        p, rho, c = air(h) if h < 180e3 else (0.0, 0.0, 276.0)
        q = 0.5 * rho * s * s
        k = 0 if t < IGNITION[1] else 1 if t < IGNITION[2] else 2
        F = max(0.0, thrust(k, t - IGNITION[k]) - (p * STAGES[0]["exit"] if k == 0 and t < STAGES[0]["burn"] else 0))
        if k == 0:
            if t < 5 or s < 1:
                d = up
            elif t < 13:
                a = math.radians(90 - kick * min(1.0, (t - 5) / 4))
                d = (up[0] * math.sin(a) + fwd[0] * math.cos(a), up[1] * math.sin(a) + fwd[1] * math.cos(a))
            else:
                d = (va[0] / s, va[1] / s)  # gravity turn: no angle of attack
        else:
            a = math.radians((b0 + SS2_RATE * (t - IGNITION[1])) if k == 1 else (c0 + c1 * (t - IGNITION[2])))
            d = (up[0] * math.sin(a) + fwd[0] * math.cos(a) * side, up[1] * math.sin(a) + fwd[1] * math.cos(a) * side)
        D = q * math.pi * drag_coefficient(s / c)
        g = MU / rm ** 3
        ax = (F * d[0] - (D * va[0] / s if s > 1e-6 else 0)) / m - g * r[0]
        ay = (F * d[1] - (D * va[1] / s if s > 1e-6 else 0)) / m - g * r[1]
        vac = thrust(k, t - IGNITION[k])
        return ax, ay, vac / flows[k], F, D, q, s, h, d, up, fwd, s / c

    nxt = 0.0
    while t < end - 1e-9:
        step = min(dt, end - t)
        for e in (*IGNITION[1:], *SEPARATION, FAIRING_S, STAGES[0]["burn"]):  # no step crosses an event
            if t < e - 1e-9 < t + step:
                step = e - t
        a1 = forces(t, r, v, mass)
        if full and t >= nxt - 1e-9:
            rows.append(_row(t, r, v, mass, a1, stage, fairing))
            nxt = t + (1.0 if t < 170 else 2.0)
        r2 = [r[i] + v[i] * step / 2 for i in (0, 1)]
        v2 = [v[i] + a1[i] * step / 2 for i in (0, 1)]
        m2 = mass - a1[2] * step / 2
        a2 = forces(t + step / 2, r2, v2, m2)
        r3 = [r[i] + v2[i] * step / 2 for i in (0, 1)]
        v3 = [v[i] + a2[i] * step / 2 for i in (0, 1)]
        a3 = forces(t + step / 2, r3, v3, m2)
        r4 = [r[i] + v3[i] * step for i in (0, 1)]
        v4 = [v[i] + a3[i] * step for i in (0, 1)]
        a4 = forces(t + step - 1e-9, r4, v4, mass - a2[2] * step)
        r = [r[i] + step / 6 * (v[i] + 2 * v2[i] + 2 * v3[i] + v4[i]) for i in (0, 1)]
        v = [v[i] + step / 6 * (a1[i] + 2 * a2[i] + 2 * a3[i] + a4[i]) for i in (0, 1)]
        mass -= step / 6 * (a1[2] + 4 * a2[2] + a4[2])
        heat += a1[5] * a1[6] * step
        t += step
        if stage < 2 and t >= SEPARATION[stage] - 1e-9:
            mass = sum(upper[stage + 1:]) + FAIRING_KG * fairing + VTM_KG + VTM_PROPELLANT + payload_kg
            if stage == 0:  # SS2 lit 0.3 s before the first stage let go
                mass -= thrust(1, 0.15) / flows[1] * 0.3
            stage += 1
        if fairing and t >= FAIRING_S - 1e-9:
            mass, fairing = mass - FAIRING_KG, False
    if full:
        rows.append(_row(t, r, v, mass, forces(t, r, v, mass), stage, fairing))
    rm = math.hypot(*r)
    vr, vh = (v[0] * r[0] + v[1] * r[1]) / rm, (v[0] * r[1] - v[1] * r[0]) / rm
    return {"rows": rows, "h_km": (rm - RE) / 1000, "vr": vr, "vh": vh, "circular": math.sqrt(MU / rm), "mass": mass}


def _row(t, r, v, m, f, stage, fairing):
    rm = math.hypot(*r)
    up, fwd, d = f[9], f[10], f[8]
    return {"t": round(t, 3), "h_km": round((rm - RE) / 1000, 4), "down_km": round((math.atan2(r[0], r[1]) - SURFACE * t) * RE / 1000, 4), "v_m_s": round(math.hypot(*v), 2), "air_m_s": round(f[6], 2), "vr_m_s": round((v[0] * r[0] + v[1] * r[1]) / rm, 2),
            "pitch_deg": round(math.degrees(math.atan2(d[0] * up[0] + d[1] * up[1], d[0] * fwd[0] + d[1] * fwd[1])), 3), "thrust_kn": round(f[3] / 1000, 2), "drag_kn": round(f[4] / 1000, 3), "q_kpa": round(f[5] / 1000, 4), "mach": round(f[11], 2),
            "g": round((f[3] - f[4]) / m / G0, 3), "mass_kg": round(m, 1), "stage": stage, "fairing": fairing}


def solve(payload_kg: float, guess=STEERING):
    """Find the steering that ends in a circular orbit and passes the second-stage separation at ISRO's altitude."""
    from scipy.optimize import least_squares

    def miss(x):
        a = fly(payload_kg, x, 0.5)
        m1, m2 = fly(payload_kg, x, 0.5, end=123.7), fly(payload_kg, x, 0.5, end=384.2)
        return [(a["h_km"] - ORBIT_KM) / 5, a["vr"] / 20, (a["vh"] - a["circular"]) / 60, (m1["h_km"] - 94) / 4, (m2["h_km"] - 423) / 10]
    return least_squares(miss, guess, x_scale=(1, 10, 10, 0.1, 10), max_nfev=40)


ADAPTER_KG = 20.0


def compare() -> dict:
    """The model with the payload of SSLV-D2, against ISRO's published profile. Only the altitudes at SS2 ignition, SS2 separation
    and SS3 separation were used to find the steering; the other two are independent."""
    rows = fly(D2_PAYLOAD, STEERING_D2, 0.5, True)["rows"]
    at = lambda t: min(rows, key=lambda x: abs(x["t"] - t))["h_km"]  # noqa: E731
    return {"flight": "SSLV-D2, 10 February 2023", "events": [{"name": n, "t": t, "isro_km": h, "model_km": round(at(t), 1), "fitted": n not in ("Fairing separation", "SS3 ignition")} for n, t, h in REAL],
            "source": {"title": "ISRO, SSLV-D2 / EOS-07 mission", "url": "https://www.isro.gov.in/mission_SSLV_D2.html"},
            "estimated": ["empty masses of the stages", "specific impulse of each motor", "nozzle size and drag curve", "steering, including the sideways turn"]}


def orbit_raise(to_km: float = 550.0) -> dict:
    """The plasma engine lifts the spacecraft in a slow spiral. Thrust only in sunlight; the battery is kept for the shadow."""
    v = lambda h: math.sqrt(MU / (RE + h * 1000))  # noqa: E731
    h, t, m, dt, rows = ORBIT_KM, 0.0, sc.MASS_KG, 600.0, []
    lit = 1 - math.asin(RE / (RE + 500e3)) / math.pi  # worst case: the Sun in the orbit plane
    flow = sc.HALL["thrust_n"] / (sc.HALL["isp_s"] * G0)
    drag = 0.0
    while h < to_km:
        if len(rows) == 0 or t - rows[-1][0] * 3600 >= 3600:
            rows.append([round(t / 3600, 3), round(h, 3)])
        d = 0.5 * density(h) * v(h) ** 2 * CD * sc.sizing()["area_top_m2"]  # broadside: the most drag it can have
        a = (sc.HALL["thrust_n"] * lit - d) / m
        drag = max(drag, d)
        h += 2 * a * (RE + h * 1000) / v(h) * dt / 1000  # dr/dt = 2 a r / v on a circular orbit
        m -= flow * lit * dt
        t += dt
    rows.append([round(t / 3600, 3), round(h, 3)])
    return {"from_km": ORBIT_KM, "to_km": to_km, "days": t / 86400, "xenon_kg": sc.MASS_KG - m, "delta_v_m_s": v(ORBIT_KM) - v(to_km), "sunlit": lit, "drag_mn": drag * 1000, "rows": rows}


# ---- the sling
SLING = {"radius_m": 50.0, "speed_m_s": 8000 / 3.6, "source": {"title": "Published design of SpinLaunch's orbital system: 100 m chamber, up to 8,000 km/h", "url": "https://newspaceeconomy.ca/2026/11/26/spinlaunch-s-orbital-accelerator-and-its-return-to-a-dedicated-launch-business/"}}


def survival(g: float) -> list[dict]:
    """Can AEGIS-01's parts carry their own weight at this many g? load and limit in the same unit. The limits are typical values we assumed."""
    a, z = g * G0, sc.sizing()
    wing = 2.8 * z["array_m2"] / 2
    rows = [
        ("Box walls", "The whole spacecraft presses on its thin walls", sc.MASS_KG * a / (2 * (sc.BUS[0] + sc.BUS[1]) * 0.001) / 1e6, 500.0, "MPa", "two 0.5 mm skins; yield strength of aluminium 7075"),
        ("Telescope mirror", "The mirror sags under its own weight", 1.24 * 2530 * a * 0.193 ** 2 / 0.015 / 1e6, 10.0, "MPa", "glass-ceramic, 39 cm wide, 15 mm thick, held at its edge"),
        ("Reaction wheel bearings", "The wheel's rotor pushes on two tiny ball bearings", 1.6 * a / 1000, 5.0, "kN", "1.6 kg rotor"),
        ("Folded solar wing", "Four bolts hold each wing", wing * a / 1000, 48.0, "kN", f"{wing:.1f} kg per wing, 12 kN per M6 bolt"),
        ("Hydrazine tank", "The liquid presses on the bottom of its tank", 1004 * a * z["hydrazine_tank_m"] / 1e6, 2.2, "MPa", "working pressure of a small tank"),
    ]
    return [{"part": n, "why": w, "load": x, "limit": y, "unit": u, "basis": b, "times": x / y, "survives": x <= y} for n, w, x, y, u, b in rows]


def shot(speed: float, angle_deg: float, mass: float = 10000.0, diameter: float = 1.1, cd: float = 0.12) -> dict:
    """The thrown projectile coasting up to 60 km. Mass, width and drag are assumed (slender and heavy: the best case)."""
    x, y, vx, vy, t, dt, peak = 0.0, 0.0, speed * math.cos(math.radians(angle_deg)), speed * math.sin(math.radians(angle_deg)), 0.0, 0.05, 0.0
    k = cd * math.pi * diameter ** 2 / 4 / (2 * mass)
    while y < 60e3 and vy > 0:
        rho = air(y)[1]
        s = math.hypot(vx, vy)
        peak = max(peak, 0.5 * rho * s * s)
        vx, vy = vx - k * rho * s * vx * dt, vy - (k * rho * s * vy + G0 * (RE / (RE + y)) ** 2) * dt
        x, y, t = x + vx * dt, y + vy * dt, t + dt
    return {"reaches_km": y / 1000, "vx": vx, "vy": vy, "t": t, "peak_q_kpa": peak / 1000}


def sling() -> dict:
    v, radius = SLING["speed_m_s"], SLING["radius_m"]
    g, limit_g = v * v / radius / G0, 1.0
    per_g = {x["part"]: x["times"] for x in survival(1.0)}
    limit_g = 1 / max(per_g.values())
    # what remains for the rocket stage, best release angle
    r0, r1 = RE + 60e3, RE + ORBIT_KM * 1000
    a = (r0 + r1) / 2
    need, circ = math.sqrt(MU * (2 / r0 - 1 / a)), math.sqrt(MU / r1) - math.sqrt(MU * (2 / r1 - 1 / a))
    best = None
    for angle in range(20, 90, 2):
        s = shot(v, angle)
        if s["reaches_km"] >= 59.9:
            left = math.hypot(need - s["vx"] - SURFACE * RE, s["vy"]) + circ
            if best is None or left < best["left_m_s"]:
                best = {"angle_deg": angle, "left_m_s": left, **s}
    full = 0.0
    masses = [x["propellant"] + x["empty"] for x in STAGES]
    for k, x in enumerate(STAGES):
        top = sum(masses[k:]) + VTM_KG + VTM_PROPELLANT + 270 + (FAIRING_KG if k < 2 else 0)
        full += x["isp"] * G0 * math.log(top / (top - x["propellant"]))
    wall = 2800 * sc.BUS[2] * g * G0 / (500e6 / 1.4)  # kg of 7075 wall per kg of spacecraft it must carry
    # a rugged alternative cargo: a 10 kg xenon sphere in titanium
    rad = (3 * 10 / 1350 / (4 * math.pi)) ** (1 / 3)
    thick = 1350 * g * G0 * 2 * rad * rad / (2 * 800e6 / 1.4)
    mach = v / 340.3
    return {"g": g, "speed_m_s": v, "radius_m": radius, "source": SLING["source"], "survival": survival(g), "tolerates_g": limit_g, "radius_needed_km": v * v / (limit_g * G0) / 1000, "wall_mass_share": wall, "release": best, "rocket_delta_v_m_s": full, "saved_share": 1 - best["left_m_s"] / full,
            "peak_q_kpa": best["peak_q_kpa"], "nose_kelvin": 288.15 * (1 + 0.2 * mach * mach), "canister": {"xenon_kg": 10.0, "diameter_m": 2 * rad, "wall_mm": thick * 1000, "shell_kg": 4 * math.pi * rad * rad * thick * 4430}}


def steadiness(rows: list[dict]) -> dict:
    """Two stability checks. Rocket: nozzle angle that holds the nose against a 10 m/s gust at the worst moment. Spacecraft: disturbing
    torques against what one reaction wheel can absorb (0.1 N m and 4 N m s, assumed)."""
    q = max(rows, key=lambda x: x["q_kpa"])
    alpha = math.atan2(10.0, q["air_m_s"])
    push = q["q_kpa"] * 1000 * math.pi * 2.5 * alpha  # slender body: 2.5 per radian on 3.14 m^2
    nozzle = math.degrees(math.asin(push * 6.0 / (q["thrust_kn"] * 1000 * 10.0)))
    z = sc.sizing()
    wings = 2 * sum(2.8 * sc.WING["chord"] * sc.WING["length"] * (sc.BUS[1] / 2 + sc.WING["yoke"] + (k + 0.5) * (sc.WING["length"] + sc.WING["gap"])) ** 2 for k in range(sc.WING["panels"]))
    gg = 1.5 * MU / (RE + 550e3) ** 3 * wings * math.sin(math.radians(20))  # 10 deg off vertical
    aero = 0.5 * density(550) * (MU / (RE + 550e3)) * CD * z["area_top_m2"] * 0.10  # centre of pressure 10 cm off
    period = 2 * math.pi * math.sqrt((RE + 550e3) ** 3 / MU)
    return {"max_q_kpa": q["q_kpa"], "max_q_s": q["t"], "gust_angle_deg": math.degrees(alpha), "nozzle_deg": nozzle, "nozzle_limit_deg": 4.0, "gravity_torque_mn_m": gg * 1000, "air_torque_mn_m": aero * 1000, "wheel_torque_mn_m": 100.0, "momentum_per_orbit": (gg + aero) * period / math.pi, "wheel_momentum": 4.0}


@lru_cache(maxsize=1)
def study() -> dict:
    a = fly(sc.MASS_KG + ADAPTER_KG, STEERING, 0.25, True)
    rows = a["rows"]
    at = lambda t: min(rows, key=lambda x: abs(x["t"] - t))  # noqa: E731
    peak_q, peak_g = max(rows, key=lambda x: x["q_kpa"]), max(rows, key=lambda x: x["g"])
    ev = [("liftoff", "Lift-off", 0.0, "87 tonnes of solid propellant ignite. The rocket weighs as much as twenty elephants."), ("kick", "Tips over", 9.0, "A small tilt. From here gravity bends the path towards the horizon by itself."),
          ("sonic", "Faster than sound", next(x["t"] for x in rows if x["mach"] >= 1), "Shock waves form around the nose."), ("maxq", "Strongest air pressure", peak_q["t"], "The air pushes hardest now. Later the rocket is faster, but the air is thinner."),
          ("ss1_out", "First stage burns out", STAGES[0]["burn"], "Its propellant is gone; what remains is dead weight."), ("ss2_on", "Second stage ignites", IGNITION[1], "It lights just before the first stage lets go."), ("ss1_sep", "First stage falls away", SEPARATION[0], "14 tonnes lighter."),
          ("fairing", "Nose cone opens", FAIRING_S, "Above the air the satellite no longer needs its cover, so both halves are dropped."), ("ss2_out", "Second stage burns out", IGNITION[1] + STAGES[1]["burn"], "The rocket now coasts upwards without engines."), ("ss2_sep", "Second stage falls away", SEPARATION[1], "Its shock on the first SSLV flight blinded the sensors, and the mission was lost."),
          ("ss3_on", "Third stage ignites", IGNITION[2], "It gives more than half of the orbital speed, almost horizontally."), ("maxg", "Hardest push", peak_g["t"], f"{peak_g['g']:.1f} g: nearly empty, the stage pushes a light load. AEGIS-01 is built for this."), ("ss3_out", "Third stage burns out", IGNITION[2] + STAGES[2]["burn"], "Orbital speed is reached."),
          ("ss3_sep", "Third stage falls away", SEPARATION[2], "Only the small trimming module and the satellite remain."), ("vtm", "Fine correction", VTM_S, "Sixteen 50 N thrusters correct the last metres per second."), ("release", "AEGIS-01 is free", RELEASE_S, "Springs push it away gently, at half a metre per second.")]
    return {"provenance": "hypothetical_simulation", "site": SITE, "inclination_deg": INCLINATION, "orbit_km": ORBIT_KM, "payload_kg": sc.MASS_KG + ADAPTER_KG, "liftoff_kg": rows[0]["mass_kg"], "stages": STAGES, "rows": rows, "events": [{"id": i, "name": n, "t": round(t, 1), "say": w, "h_km": at(min(t, 674.9))["h_km"], "v_m_s": at(min(t, 674.9))["v_m_s"]} for i, n, t, w in ev],
            "peak_g": peak_g["g"], "final": {"v_m_s": a["vh"], "circular_m_s": a["circular"], "h_km": a["h_km"]}, "vtm_delta_v_m_s": VTM_ISP * G0 * math.log((VTM_KG + VTM_PROPELLANT + 270) / (VTM_KG + 270)), "comparison": compare(), "raise": orbit_raise(), "sling": sling(), "rocket_survival": survival(1.5 * peak_g["g"]), "steadiness": steadiness(rows)}
