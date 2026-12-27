"""AEGIS-02 "Manta": a flat satellite built around how debris really arrives. One definition for the 3D model, the page and the tests.

Three findings from 13,154 real ESA warnings (scripts/real-dodges.py) shape it:
  1. Objects come in horizontally: half of them within 0.2 degrees, 96 % within 5. Expected for nearly round orbits, and confirmed here.
     So the satellite is thin seen from the side, armoured only around its rim, and looks out all around.
  2. The vertical position is known best. So it dodges straight up or down, across its own thin side.
  3. Most alarms a day ahead turn out false, and some real ones come later. So it decides late.
The dodge: a small vertical push. Orbital mechanics bring the satellite back to its old place after one orbit, where a second equal
push cancels the motion ("boomerang"). Nothing is lost from the orbit.

A design study. Not built, not flown. Sizes and masses are ours; typical values are marked as assumed. Pure Python up to `study`, because
Blender imports this file too. Axes: +X flight direction, +Z away from the Earth, wings along Y.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

G0, MU, RE = 9.80665, 3.986004418e14, 6371e3
BODY = {"length": 2.2, "width": 1.7, "thick": 0.32}
WING = {"root": 1.0, "chords": (1.0, 0.88, 0.72, 0.46), "lengths": (1.0, 0.95, 0.9), "sweep": 0.20, "yoke": 0.12, "gap": 0.02, "thick": 0.022}
SPAN = BODY["width"] + 2 * (WING["yoke"] + sum(WING["lengths"]) + 3 * WING["gap"])
MASS_KG, XENON_KG, FUEL_KG = 250.0, 4.0, 5.0
HALL = {"thrust_n": 0.060, "power_w": 900.0, "isp_s": 1500.0}
JUMP = {"thrust_n": 22.0, "count": 2, "isp_s": 232.0}  # two up, two down; NASA tests of a 22 N LMP-103S engine: 232 to 242 s
SNAP = {"seconds": 2.0}
CMG = {"torque_n_m": 5.0, "count": 4}
RIM = {"bumper_mm": 1.0, "wall_mm": 2.0, "gap_mm": 60.0, "height": 0.22}
BATTERY_WH, BUS_W, CELL_W_M2 = 1600.0, 260.0, 1361 * 0.30 * 0.88 * 0.92 * 0.80
DEBRIS_M = 0.5  # size given to a tracked piece whose shape nobody knows

SOURCES = {
    "esa": {"title": "ESA Collision Avoidance Challenge: 13,154 real events", "url": "https://kelvins.esa.int/collision-avoidance-challenge/data/"},
    "disksat": {"title": "DiskSat, The Aerospace Corporation and NASA: flat satellites, flying edge-on since December 2025", "url": "https://aerospace.org/disksat"},
    "engine": {"title": "NASA Goddard: tests of a 22 N green-propellant engine", "url": "https://ntrs.nasa.gov/api/citations/20210022261/downloads/HPGP_22N_Abstract_Space_Prop_2022_10012021_Final.pdf"},
    "cmg": {"title": "NASA: small control moment gyroscopes for agile satellites", "url": "https://ntrs.nasa.gov/citations/20150003779"},
    "area": {"title": "NASA: the true silhouette in collision risk", "url": "https://ntrs.nasa.gov/api/citations/20190028904/downloads/20190028904.pdf"},
    "drag": {"title": "Turco et al.: avoiding collisions with air drag", "url": "https://arxiv.org/abs/2302.06893"},
    "soar": {"title": "Crisp et al.: SOAR, aerodynamic control in very low orbit", "url": "https://discovery.ucl.ac.uk/id/eprint/10120732/1/2020-1%20Crisp%20SOAR.pdf"},
    "starlink": {"title": "Cité de l'espace: 355,000 Starlink manoeuvres in a year", "url": "https://en.cite-espace.com/space-news/starlink-more-than-355000-collision-avoidance-maneuvers-in-one-year/"},
    "duck": {"title": "SpaceX: Starlink satellites turn their narrow side towards a close approach", "url": "https://space-safety.starlink.com/docs/space-safety-articles/starlink_cola_conops/"},
    "radial": {"title": "Colombo et al.: along the path for early warnings, radially for late ones", "url": "https://re.public.polimi.it/bitstream/11311/1251893/1/COLOC01-23.pdf"},
}


OUTLINE = ((0.0, 0.52), (0.12, 0.66), (0.28, 0.90), (0.42, 1.0), (0.58, 0.97), (0.74, 0.82), (0.87, 0.59), (0.955, 0.33), (1.0, 0.10))


def half_width(x: float) -> float:
    """Outline of the body seen from above: a rounded nose, widest a little behind the middle, a straight tail."""
    u = min(1.0, max(0.0, (x + BODY["length"] / 2) / BODY["length"]))
    k = max(i for i in range(len(OUTLINE) - 1) if OUTLINE[i][0] <= u)
    p = [OUTLINE[min(len(OUTLINE) - 1, max(0, k + j))] for j in (-1, 0, 1, 2)]
    d = p[2][0] - p[1][0]
    t = (u - p[1][0]) / d
    m0, m1 = (d * (p[2][1] - p[0][1]) / ((p[2][0] - p[0][0]) or 1), d * (p[3][1] - p[1][1]) / ((p[3][0] - p[1][0]) or 1))
    h = (2 * t ** 3 - 3 * t * t + 1) * p[1][1] + (t ** 3 - 2 * t * t + t) * m0 + (3 * t * t - 2 * t ** 3) * p[2][1] + (t ** 3 - t * t) * m1
    return BODY["width"] / 2 * h


def wing_area() -> float:
    c, s = WING["chords"], WING["lengths"]
    return 2 * sum((c[i] + c[i + 1]) / 2 * s[i] for i in range(3))


def shape(azimuth_deg: float, debris: float = DEBRIS_M, wings: str = "flat"):
    """Target seen by debris that arrives horizontally at this angle from the flight direction: signed rectangles (width, height) [m],
    each grown by the size of the debris. wings: "flat", or "sun" (turned towards the Sun, 40 degrees on average)."""
    c, s = abs(math.cos(math.radians(azimuth_deg))), abs(math.sin(math.radians(azimuth_deg)))
    w, h = math.hypot(BODY["width"] * c, BODY["length"] * s), BODY["thick"]
    span, chord = max(w, math.hypot(SPAN * c, WING["root"] * s)), WING["thick"]
    if wings == "sun" and span > w:
        chord += wing_area() * math.sin(math.radians(40)) * c / (span - w)
    return [(1, w + debris, h + debris), (1, span + debris, chord + debris), (-1, w + debris, chord + debris)]  # body, and the wings beside it


def boxy(azimuth_deg: float, debris: float = DEBRIS_M):
    """A usual satellite of the same mass, for comparison: AEGIS-01 with its wings towards the Sun, as measured on its
    3D model (6.9, 5.4 and 1.2 m^2 from ahead, 45 degrees and the side; manta_wind.json)."""
    c = abs(math.cos(math.radians(azimuth_deg)))
    a = 1.2 + 5.7 * c
    q = math.sqrt(a) + debris
    return [(1, q, q)]


def ducking(azimuth_deg: float = 0.0, debris: float = DEBRIS_M):
    """The same box when it ducks as well as it can: wings edge-on, narrow side towards the debris (1.2 m^2 on the 3D model)."""
    return [(1, 1.226 + debris, 1.0 + debris)]


def turned(azimuth_deg: float = 0.0, debris: float = DEBRIS_M):
    """Manta after it has turned a wing tip towards the debris: the long line of the wings disappears behind the body."""
    return shape(90.0, debris)


def circle(azimuth_deg: float = 0.0, radius: float = 5.0):
    """What operators usually assume when they do not know the silhouette: a circle of 5 m radius, as a square of the same area."""
    q = radius * math.sqrt(math.pi)
    return [(1, q, q)]


SHAPES = {"circle": circle, "boxy": boxy, "ducking": ducking, "sun": lambda az: shape(az, DEBRIS_M, "sun"), "flat": shape, "turned": turned}
AIM = 0.05  # a jump may come out this much shorter or longer than planned (assumed)


# ---- the boomerang dodge
def orbit(alt_km: float) -> dict:
    a = RE + alt_km * 1000
    n = math.sqrt(MU / a ** 3)
    return {"n": n, "period_s": 2 * math.pi / n, "speed_m_s": n * a}


def jump(distance_m: float, warning_s: float, alt_km: float = 550.0) -> dict:
    """Straight up or down by `distance_m` before the meeting in `warning_s` seconds, with as little fuel as possible, and back to the old
    place after one orbit. Short warnings: engines on for b seconds, then coasting, a b (t - b/2) = d. Long ones: height = dv/n sin(n t)."""
    o, a = orbit(alt_km), JUMP["thrust_n"] * JUMP["count"] / MASS_KG
    n, t = o["n"], min(warning_s, o["period_s"] / 4)
    if distance_m <= 0:
        return {"possible": True, "dv_m_s": 0.0, "burn_s": 0.0, "fuel_g": 0.0, "start_s": 0.0, "return_s": 0.0, "back_m": 0.0, "accel_m_s2": a}
    reach = math.sin(n * t) / n  # height per m/s; for short times simply t
    if reach * reach < 2 * distance_m / a:
        return {"possible": False, "farthest_m": a * reach * reach / 2, "needs_s": math.asin(min(1.0, n * math.sqrt(2 * distance_m / a))) / n, "accel_m_s2": a}
    b = reach - math.sqrt(reach * reach - 2 * distance_m / a)
    dv = a * b
    return {"possible": True, "dv_m_s": dv, "burn_s": b, "fuel_g": 2000 * MASS_KG * (1 - math.exp(-dv / (JUMP["isp_s"] * G0))), "start_s": t, "return_s": o["period_s"], "back_m": 2 * dv / n * (1 - math.cos(n * t)), "highest_m": dv / n, "accel_m_s2": a}


def path(j: dict, warning_s: float, alt_km: float, points: int = 181) -> list[dict]:
    """The dodge in the frame of the old place: up [m] and ahead [m], from the start of the push until the satellite is back."""
    n = orbit(alt_km)["n"]
    end = 2 * math.pi / n
    return [{"t": q * end, "up": j["dv_m_s"] / n * math.sin(n * q * end), "ahead": -2 * j["dv_m_s"] / n * (1 - math.cos(n * q * end))} for q in (i / (points - 1) for i in range(points))]


def warnings() -> dict:
    return json.loads(Path(__file__).with_name("real_warnings.json").read_text(encoding="utf-8"))


def spread(hours: float) -> dict:
    """Typical position error of a tracked object that many hours before the meeting: medians of the real warnings, interpolated."""
    rows = warnings()["errors"]
    out = {}
    for k in ("up_m", "along_m", "side_m"):
        if hours <= rows[0]["h"]:
            out[k] = rows[0][k]
        elif hours >= rows[-1]["h"]:
            out[k] = rows[-1][k]
        else:
            i = next(i for i in range(len(rows)) if rows[i]["h"] >= hours)
            q = (hours - rows[i - 1]["h"]) / (rows[i]["h"] - rows[i - 1]["h"])
            out[k] = math.exp(math.log(rows[i - 1][k]) * (1 - q) + math.log(rows[i][k]) * q)
    return out


FUTURES = 14_000_605


def turn_seconds(angle_deg: float) -> float:
    """Time to turn about the vertical axis with the gyros: speeding up half of the way, slowing down the other half."""
    return math.sqrt(4 * math.radians(abs(angle_deg)) * (sizing()["roll_inertia"] + sizing()["pitch_inertia"]) / CMG["torque_n_m"])


def futures(p: dict) -> dict:
    """Follow the debris through 14 million possible futures at once, and take the smallest jump that is safe in nearly all of them."""
    import numpy as np
    g, az = np.random.default_rng(p.get("seed", 7)), math.radians(p["azimuth_deg"])
    # the debris is only known as well as its last radar warning; the satellite's own error and the error of the jump come on top
    e, own = spread(max(p["data_age_h"], p["minutes"] / 60)), warnings()["own"]
    across = lambda q: math.hypot(q["along_m"] * math.sin(az), q["side_m"] * math.cos(az))  # noqa: E731
    up, side = math.hypot(e["up_m"], own["up_m"]), math.hypot(across(e), across(own))
    turn = turn_seconds(90 - p["azimuth_deg"])
    can_turn = p["minutes"] * 60 >= turn + SNAP["seconds"]
    nothing, box = shape(p["azimuth_deg"], p["debris_m"], "sun"), ducking(0, p["debris_m"])
    parts = turned(0, p["debris_m"]) if can_turn else shape(p["azimuth_deg"], p["debris_m"])
    wide = max(w for _, w, _ in parts + box + nothing) / 2
    # only the futures that pass within the width of the satellite can hit it, whatever its height: count those, then sort by height
    near, show, threats = [], [], [(p["miss_up_m"], p["miss_side_m"])] + ([(p["second_up_m"], p["miss_side_m"])] if p["second"] else [])
    for mu, ms in threats:
        left, zs, xs = FUTURES, [], []
        while left:
            k = min(left, 2_000_000)
            x = g.standard_normal(k, dtype=np.float32) * side + ms
            z = g.standard_normal(k, dtype=np.float32) * up + mu
            m = np.abs(x) <= wide
            xs.append(x[m]); zs.append(z[m])
            if not len(show) or len(show) < len(threats) and left == FUTURES:
                show.append([[round(float(a), 1), round(float(b), 1)] for a, b in zip(x[:900], z[:900])])
            left -= k
        xs, zs = np.concatenate(xs), np.concatenate(zs)
        near.append((xs, zs, 1 + AIM * g.standard_normal(len(xs), dtype=np.float32)))  # the last one: how far the jump really goes

    def hits(d, parts):
        n = np.zeros(1, int)
        for x, z, real in near:
            h = np.zeros(len(x), bool)
            for sign, w, t in parts:
                if sign > 0:
                    h |= (np.abs(x) <= w / 2) & (np.abs(z - d * real) <= t / 2)
            n += h.sum()
        return int(n[0])
    limit = FUTURES * p["target"]
    reach = 1500
    tries = [{"d": d, "hits": hits(d, parts)} for d in sorted({s * q for q in range(0, reach + 1, 10) for s in (1, -1)}, key=lambda q: (abs(q), -q))]
    best = next((q for q in tries if q["hits"] <= limit), None)
    j = jump(abs(best["d"]), p["minutes"] * 60, p["altitude_km"]) if best else None
    stay = tries[0]["hits"]
    return {"count": FUTURES * len(threats), "sigma_up_m": up, "sigma_side_m": side, "nothing": hits(0, nothing), "stay": stay, "box": hits(0, box), "box_jump": hits(best["d"], box) if best else None, "turn_deg": 90 - p["azimuth_deg"] if can_turn else 0.0, "turn_s": turn, "own_up_m": own["up_m"], "debris_up_m": e["up_m"], "best_m": best and best["d"], "best_hits": best and best["hits"], "jump": j, "path": path(j, p["minutes"] * 60, p["altitude_km"]) if j and j["possible"] and best["d"] else None,
            "tries": sorted(({"d": q["d"], "hits": q["hits"]} for q in tries if abs(q["d"]) <= 600), key=lambda q: q["d"]), "show": show, "limit": limit}


# ---- what helps when: one answer for every warning time
def layers(alt_km: float = 550.0) -> list[dict]:
    o = orbit(alt_km)
    a = HALL["thrust_n"] / MASS_KG
    rows = [
        {"id": "plan", "name": "Plan", "when": "days", "from_s": 86400, "to_s": 7 * 86400, "does": "The plasma engine shifts the whole orbit by a hair. Cheapest of all, but most alarms this early turn out false.", "with": "Plasma engine", "status": "operational", "source": SOURCES["starlink"]},
        {"id": "glide", "name": "Glide", "when": "hours", "from_s": 6 * 3600, "to_s": 86400, "does": "The wings turn broadside or edge-on and let the thin air do the braking. No fuel. Strong in low orbits, slower higher up.", "with": "Turning wings", "status": "demonstrated", "source": SOURCES["drag"]},
        {"id": "boomerang", "name": "Boomerang jump", "when": "minutes to hours", "from_s": 60, "to_s": 6 * 3600, "does": "A tiny push straight up or down. After one orbit the satellite is back in its old place.", "with": "Jump engines", "status": "concept", "source": SOURCES["radial"]},
        {"id": "sprint", "name": "Sprint", "when": "seconds", "from_s": 10, "to_s": 60, "does": "Both engines at full power. Uses a lot of fuel, but still moves the satellite by many metres.", "with": "Jump engines", "status": "concept", "source": SOURCES["engine"]},
        {"id": "thin", "name": "Thin line", "when": "2 to 20 seconds", "from_s": 2, "to_s": 10, "does": "The wings snap flat, then the satellite turns a wing tip towards the debris. Starlink satellites already duck in a similar way.", "with": "Wing drives and gyros", "status": "operational", "source": SOURCES["duck"]},
        {"id": "armour", "name": "Armoured rim", "when": "no warning", "from_s": 0, "to_s": 2, "does": "Pieces too small to see hit the double wall around the rim. Because the rim is so narrow, it can be armoured all around.", "with": "Rim shield", "status": "operational", "source": SOURCES["area"]},
    ]
    for r in rows:
        t = min(r["to_s"], 6 * 3600)
        r["moves_m"] = {"plan": 3 * a * 60 * 86400, "glide": wind(0, 90, alt_km)["shift_day_m"] / 4, "boomerang": 200.0, "sprint": 0.5 * JUMP["thrust_n"] * JUMP["count"] / MASS_KG * 30 ** 2, "thin": None, "armour": None}[r["id"]]
        r["t"] = t
    rows[0]["note"] = "with one minute of thrust, a day ahead"
    rows[1]["note"] = "in 12 hours, against flying with flat wings"
    rows[2]["note"] = f"{jump(200, o['period_s'] / 4, alt_km)['fuel_g']:.0f} g of fuel, with {o['period_s'] / 240:.0f} minutes of warning"
    rows[3]["note"] = "in 30 seconds"
    return rows


# ---- air: the measured model (scripts/blender/wind_test.py) between the test points
def wind_table() -> dict:
    return json.loads(Path(__file__).with_name("manta_wind.json").read_text(encoding="utf-8"))


def wind(pitch_deg: float, wing_deg: float, alt_km: float, solar: float = 1.0) -> dict:
    """Air force on the satellite. Coefficients are areas [m^2] measured with test particles on the 3D model."""
    from app.aegis import physics as ph
    t = wind_table()
    P, W, sg = t["pitch"], t["wing"], 1 if pitch_deg >= 0 else -1
    a, b = min(abs(pitch_deg), P[-1]), min(max(wing_deg, W[0]), W[-1])
    i, k = max(q for q in range(len(P) - 1) if P[q] <= a), max(q for q in range(len(W) - 1) if W[q] <= b)
    u, v = (a - P[i]) / (P[i + 1] - P[i]), (b - W[k]) / (W[k + 1] - W[k])
    get = lambda key: sum(t["manta"][key][k + y][i + x] * (u if x else 1 - u) * (v if y else 1 - v) for x in (0, 1) for y in (0, 1))  # noqa: E731
    o, rho = orbit(alt_km), ph.density(alt_km) * solar
    q = 0.5 * rho * o["speed_m_s"] ** 2
    drag, lift, torque = q * get("drag"), sg * q * get("lift"), sg * q * get("torque")
    fall = 2 * drag / MASS_KG / o["n"] * 86400  # m per day
    ref = q * t["aegis01"]["drag"]
    return {"density": rho, "drag_mn": 1000 * drag, "lift_mn": 1000 * lift, "torque_mn_m": 1000 * torque, "seen_m2": get("area"), "cd": get("drag") / max(1e-9, get("area")), "fall_m_day": fall, "xenon_g_day": 1000 * drag * 86400 / (HALL["isp_s"] * G0), "aegis01_drag_mn": 1000 * ref, "speed_m_s": o["speed_m_s"],
            "shift_day_m": 1.5 * (drag - q * t["manta"]["drag"][0][0]) / MASS_KG * 86400.0 ** 2, "rays": t["rays"]}


# id, name, group, mass [kg], maturity, explode direction (x, y, z), what it does, why it is like this
def parts() -> list[dict]:
    s = sizing()
    rows = [
        ("upper_shell", "Upper shell with solar cells", "Structure", 17.0, "demonstrated", (0, 0, 1.5), "The back of the manta: a carbon shell covered with solar cells.", f"It adds {s['deck_m2']:.1f} m² of cells that always work, even when the wings are flat."),
        ("lower_shell", "Lower shell and radiator", "Structure", 18.0, "operational", (0, 0, -1.5), "The belly, white and mirror-like. It sheds heat towards the cold sky beside the Earth and carries the flat antennas.", f"{s['waste_w']:.0f} W of waste heat need {s['radiator_m2']:.2f} m². The belly has {s['belly_m2']:.1f} m²."),
        ("core_deck", "Core deck", "Structure", 19.0, "operational", (0, 0, 0), "One stiff honeycomb plate carries everything. All units lie flat on it, side by side.", "Flat satellites are proven: four DiskSats have flown edge-on since December 2025."),
        ("rim_shield", "Armoured rim", "Safety", s["rim_kg"], "operational", (0, 0, 0), "Two thin walls with a gap, all the way around. The first shatters a small piece, the second stops the cloud.", f"Debris comes from the side, so only {s['rim_m2']:.1f} m² need armour to protect against every direction. A box-shaped satellite would need two to three times that."),
        ("wings", "Swinging wings", "Power", 24.0, "concept", (0, 0, 0), "Six panels make electricity, brake or steer in thin air, and snap flat in two seconds when something comes.", f"{s['wing_m2']:.1f} m² of cells. Turning one wing by 90° in 2 s takes {s['snap_n_m']:.1f} N·m, as much as a hand screwdriver."),
        ("wing_drives", "Fast wing drives", "Power", 8.0, "concept", (0, 0, 0), "Strong motors at the shoulders turn each wing on its own.", "Turned against each other, the wings roll the satellite in thin air without fuel."),
        ("jump_engines", "Jump engines", "Propulsion", 5.0, "ground", (0, 0, 0.75), "Two push up, two push down, straight through the thin side. This is the boomerang jump.", f"{JUMP['thrust_n']:.0f} N each, with green propellant instead of poisonous hydrazine. An engine of this size was tested on the ground by NASA."),
        ("fuel_tank", "Green propellant tank", "Propulsion", 3.2, "operational", (-0.1, -0.95, 0.65), "Fuel for the jump engines and the small attitude jets.", f"{FUEL_KG:.0f} kg are enough for about {s['jumps']:.0f} jumps of 100 m, each with its way back."),
        ("hall_thruster", "Plasma engine", "Propulsion", 3.0, "operational", (-1.2, 0, 0), "For everything that is not urgent: lifting the orbit and holding it against the air.", f"{HALL['thrust_n'] * 1000:.0f} mN from {HALL['power_w']:.0f} W of electricity."),
        ("xenon_tanks", "Xenon tanks", "Propulsion", 3.6, "operational", (-0.55, 0.9, 0.65), "Two small tanks instead of one large one, so that the body stays thin.", f"{XENON_KG:.0f} kg in two spheres of {100 * s['xenon_tank_m']:.0f} cm. That is {s['dv_hall_m_s']:.0f} m/s."),
        ("ppu", "Power unit", "Power", 8.0, "operational", (-0.75, 0, 0.9), "Feeds the plasma engine with high voltage.", "It lies directly on the deck, which carries its heat to the belly."),
        ("batteries", "Battery packs", "Power", s["battery_kg"], "operational", (0, 0, 0.8), "Four flat packs. Dodging must also work in the Earth's shadow.", f"{BATTERY_WH / 1000:.1f} kWh. The plasma engine can run {s['hall_min']:.0f} minutes on a third of it."),
        ("dodge_brain", "Dodge brain", "Brain", 9.0, "concept", (0.35, 0.55, 1.0), "Two computers. They follow a threat through 14 million possible futures and pick the smallest jump that is safe.", "It may only act within limits that an operator approved beforehand. Doubled, with automatic switch-over."),
        ("gyros", "Control moment gyros", "Pointing", 17.0, "demonstrated", (0.15, -0.55, 1.0), "Four spinning wheels in tilting frames turn the whole satellite quickly, without fuel.", f"{CMG['torque_n_m']:.0f} N·m: tilted by 30° in {s['tilt_s']:.0f} seconds. With ordinary reaction wheels it would take about half a minute."),
        ("halo", "Halo: eyes around the rim", "Safety", 7.0, "concept", (0, 0, 0.3), "Eight cameras and a laser rangefinder look out sideways, all around: exactly where debris comes from.", "They cannot replace radar on the ground. Something 300 km away arrives in 25 seconds. But they show where it really is, just before the jump."),
        ("telescope", "Lying telescope", "Mission", 24.0, "concept", (0.95, 0, 0.45), "It photographs the Earth. It lies flat and looks down through a slanted mirror, like a periscope.", "A normal telescope would make the satellite twice as thick."),
        ("antennas", "Flat antennas", "Communication", 6.0, "operational", (0.3, 0, -0.75), "Panels in the belly that steer their beam electronically, without moving.", "Nothing sticks out that would make the satellite thicker."),
        ("laser_link", "Laser link", "Communication", 7.0, "demonstrated", (0.75, 0.55, 0.45), "Talks to relay satellites, so that a late warning does not wait for a ground station.", "The late dodge depends on this: warnings must arrive within minutes."),
        ("star_trackers", "Star trackers", "Pointing", 1.4, "operational", (0.55, 0, 0.85), "Two cameras sunk into the back. They read the stars to know the direction.", "Two of them, so that the Sun never blinds both."),
        ("gnss", "Navigation antennas", "Pointing", 0.5, "operational", (-0.2, 0, 0.95), "Know the satellite's own position within metres.", "Half of the uncertainty of a close approach disappears."),
        ("jets", "Attitude jets", "Propulsion", 1.6, "operational", (0, 0, 0), "Eight small jets at the corners help the gyros.", "Four would be enough."),
        ("drag_sail", "Drag sail (stowed)", "Safety", 3.5, "demonstrated", (-1.0, -0.4, 0.2), "Unfolds at the end of the mission and brings the satellite down.", "It works even when everything else is dead."),
        ("docking", "Docking fixture", "Safety", 1.0, "concept", (-1.05, 0.4, 0.2), "A handle for a visiting craft that brings new xenon and fuel.", "The xenon could come up with the sling."),
    ]
    out = [dict(zip(("id", "name", "group", "mass_kg", "maturity", "explode", "does", "why"), r)) for r in rows]
    for p in out:
        p["mass_kg"] = round(p["mass_kg"], 1)
    return out


def armour_mm(speed_km_s: float = 10.0) -> float:
    """Largest aluminium ball that the double wall of THIS rim stops (NASA equation; the wings are not armoured)."""
    from app.aegis import physics as ph
    return 10 * ph.critical_diameter_cm(speed_km_s, RIM["bumper_mm"] / 10, RIM["wall_mm"] / 10, RIM["gap_mm"] / 10)


def sizing() -> dict:
    n = 200
    xs = [(-0.5 + (i + 0.5) / n) * BODY["length"] for i in range(n)]
    deck = sum(2 * half_width(x) for x in xs) * BODY["length"] / n
    d = BODY["length"] / n
    edge = 2 * sum(math.hypot(d, half_width(x + d / 2) - half_width(x - d / 2)) for x in xs) + 2 * half_width(-BODY["length"] / 2)
    rim = edge * RIM["height"]
    wing = wing_area()
    one = 24.0 / 2
    inertia = one * WING["root"] ** 2 / 12 * 0.72 + 0.25
    roll = 226 * (BODY["width"] ** 2 / 16 + 0.01) + 2 * one * (BODY["width"] / 2 + 1.35) ** 2
    pitch = 226 * (BODY["length"] ** 2 / 16 + 0.01) + 2 * inertia
    waste = BUS_W + 0.07 * HALL["power_w"]
    sphere = lambda kg, density: 2 * (3 * kg / density / (4 * math.pi)) ** (1 / 3)  # noqa: E731
    j = jump(100, 1200)
    return {"span_m": SPAN, "length_m": BODY["length"], "thick_m": BODY["thick"], "deck_m2": deck * 0.62, "belly_m2": deck * 0.6, "wing_m2": wing, "wing_w": wing * CELL_W_M2, "rim_edge_m": edge, "rim_m2": rim, "rim_kg": rim * (RIM["bumper_mm"] + RIM["wall_mm"]) / 1000 * 2710, "battery_kg": BATTERY_WH / 150, "waste_w": waste, "radiator_m2": waste / (0.88 * 5.670374e-8 * 303.0 ** 4 - 120), "xenon_tank_m": sphere(XENON_KG / 2, 1350), "fuel_tank_m": sphere(FUEL_KG * 1.15, 1240),
            "dv_hall_m_s": HALL["isp_s"] * G0 * math.log(MASS_KG / (MASS_KG - XENON_KG)), "dv_jump_m_s": JUMP["isp_s"] * G0 * math.log(MASS_KG / (MASS_KG - FUEL_KG)), "jumps": 1000 * FUEL_KG / j["fuel_g"], "jump_100_g": j["fuel_g"], "hall_min": 60 * BATTERY_WH / 3 / (HALL["power_w"] + BUS_W), "snap_inertia": inertia, "snap_n_m": inertia * 4 * (math.pi / 2) / SNAP["seconds"] ** 2, "tilt_s": math.sqrt(4 * math.radians(30) * pitch / CMG["torque_n_m"]), "roll_inertia": roll, "pitch_inertia": pitch, "accel_g": JUMP["thrust_n"] * JUMP["count"] / MASS_KG / G0,
            "armour_mm": armour_mm(), "duck_m2": ducking(0, 0)[0][1] * ducking(0, 0)[0][2], "edge_m2": sum(k * w * h for k, w, h in shape(0, 0)), "side_m2": sum(k * w * h for k, w, h in shape(90, 0)), "boxy_m2": boxy(0, 0)[0][1] ** 2, "boxy_side_m2": boxy(90, 0)[0][1] ** 2}


def budget() -> dict:
    p = parts()
    groups: dict[str, float] = {"Wiring and pipes": 11.0, "Propellant": XENON_KG + FUEL_KG}
    for x in p:
        groups[x["group"]] = groups.get(x["group"], 0) + x["mass_kg"]
    groups["Margin"] = MASS_KG - sum(groups.values())
    return {"total_kg": MASS_KG, "groups": {k: round(v, 1) for k, v in groups.items()}, "margin_share": groups["Margin"] / MASS_KG}


def describe() -> dict:
    late = [{"m": d, "rows": [{"min": t, **{k: v for k, v in jump(d, 60 * t).items() if k in ("possible", "fuel_g", "dv_m_s")}} for t in (0.25, 0.35, 0.5, 0.75, 1, 1.5, 2, 3, 5, 8, 12, 17, 24)]} for d in (50, 100, 200)]
    return {"provenance": "design_study", "name": "AEGIS-02", "sizing": sizing(), "parts": parts(), "budget": budget(), "layers": layers(), "warnings": warnings(), "late": late, "sources": SOURCES, "wind_table": {"rays": wind_table()["rays"]}, "hall": HALL, "jump": JUMP}
