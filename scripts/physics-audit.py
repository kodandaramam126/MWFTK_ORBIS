"""Check the project's physics, number by number, against something independent. Writes docs/data/physics_audit.json, which the
laboratory shows under "Proof".

    python scripts/physics-audit.py

kind: measured (published flight or measurement data), reference (another model or standard), formula (closed form),
      statistics (random sampling), geometry (measured on the 3D model). `ok` compares the error with a limit chosen beforehand;
      a row that fails stays in the table.
"""
import json
import math
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import numpy as np  # noqa: E402

from app.aegis import debris as d, decision, lab, launch as L, manta as mt, physics as ph, sling as sl, spacecraft as sc, veil as vl  # noqa: E402
from app.aegis.catalogue import SCENARIOS, THRUSTERS  # noqa: E402
from app.environment import ephemeris as eph  # noqa: E402
from app.environment.illumination import intervals, visible_fraction  # noqa: E402
from app.orbital_physics.numerical import propagate_numeric  # noqa: E402
from app.orbital_physics.twobody import MU_EARTH, R_EARTH, circular_state, orbital_summary  # noqa: E402

rows = []


def check(area, what, ours, ref, unit, limit, kind, source, relative=True, url=None):
    ours, ref = float(ours), float(ref)
    err = abs(ours / ref - 1) if relative else abs(ours - ref)
    rows.append({"area": area, "what": what, "ours": ours, "reference": ref, "unit": unit, "error": err, "relative": relative, "limit": limit, "ok": bool(err <= limit), "kind": kind, "source": source, "url": url})


# ---- orbits
r, v = circular_state(550, 53, 40, 10)
a = ph.propagate((r, v), 0, 86400, 0.0).at(86400)[0]
b = propagate_numeric(r, v, 86400, j2=True)[0]
check("Orbits", "Position after one day, laboratory against mission engine", np.linalg.norm(np.subtract(a, b)) * 1000, 0, "m", 5, "reference", "independent integration with tighter tolerance", False)
back = ph.propagate((r, v), 172800, 0, 0.016)
again = ph.propagate(back.at(0), 0, 172800, 0.016).at(172800)[0]
check("Orbits", "Two days back and two days forward again", np.linalg.norm(np.subtract(again, r)) * 1000, 0, "m", 20, "formula", "must return to the start", False)
el = {k: float(x[0]) for k, x in d.elements(np.array([r]), np.array([v])).items()}
end = ph.propagate((r, v), 0, 5 * 86400, 0.0).at(5 * 86400)
node = (d.elements(np.array([end[0]]), np.array([end[1]]))["raan"][0] - el["raan"] + math.pi) % (2 * math.pi) - math.pi
check("Orbits", "Drift of the orbit plane by the Earth's bulge, five days", math.degrees(d.j2_rates(el["a"], el["e"], el["i"])[0] * 5 * 86400), math.degrees(node), "°", 0.01, "reference", "averaged formula against direct integration")
save, ph.J2 = ph.J2, 0.0
r4, v4 = circular_state(400, 0, 0, 0)
T = 2 * math.pi * math.sqrt((R_EARTH + 400) ** 3 / MU_EARTH)
sma = lambda s: orbital_summary(*s)["semi_major_axis_km"]  # noqa: E731
drop = sma(ph.propagate((r4, v4), 0, 5 * T, 0.02).at(5 * T)) - (R_EARTH + 400)
check("Orbits", "Height lost to air drag in five orbits at 400 km", -drop * 1000, ph.density(400) * ph.CD * 0.02 * math.sqrt(MU_EARTH * 1e9 * (R_EARTH + 400) * 1e3) * 5 * T, "m", 0.01, "formula", "decay formula for circular orbits")
ph.J2 = save
truth = json.loads((ROOT / "tests/physics/data/horizons_subobserver.json").read_text())
from app.orbital_physics.earth import jd_from_iso  # noqa: E402
jd = jd_from_iso("2026-12-22T00:00:00Z")
check("Orbits", "Distance Earth to Mars on 22 December 2026", np.linalg.norm(eph.heliocentric_au("mars", jd - truth["mars"][0][2] / 1440) - eph.heliocentric_au("earth", jd)) * 149597870.7 / 1e6, truth["mars"][0][2] * 60 * 299792.458 / 1e6, "million km", 0.001, "reference", "NASA JPL Horizons", url="https://ssd.jpl.nasa.gov/horizons/")
sun = -eph.heliocentric_au("earth", jd) * 149597870.7
unit = sun / np.linalg.norm(sun)
side = np.cross(unit, [0, 0, 1])
side /= np.linalg.norm(side)
rad, w = R_EARTH + 550, math.sqrt(MU_EARTH / (R_EARTH + 550) ** 3)
dark = intervals(lambda t: visible_fraction(rad * (np.cos(w * np.asarray(t))[:, None] * unit + np.sin(w * np.asarray(t))[:, None] * side), sun), 5800, 20)[0]
check("Orbits", "Time in the Earth's full shadow per orbit at 550 km", (dark["umbra_exit_s"] - dark["umbra_entry_s"]) / 60, 2 * math.asin(R_EARTH / rad) / w / 60, "min", 0.01, "formula", "cylindrical shadow")

# ---- avoidance
p = {**SCENARIOS["B"]["params"], "debris_diameter_m": 10.0, "debris_mass_kg": 5000.0}
enc = lab.Encounter(p)
pc = enc.pc(enc.nominal, p["area_nominal_m2"])
s, q = enc.nominal["sat"], enc.nominal["deb"]
rng, n = np.random.default_rng(3), 6_000_000
rel = np.zeros((n, 3))
for state, sig, sign in ((q, p["sigma_debris_rtn_m"], 1), (s, p["sigma_sat_rtn_m"], -1)):
    rel += sign * (rng.normal(size=(n, 3)) * np.array(sig) / 1000) @ ph.rtn_basis(state[:3], state[3:])
rel += q[:3] - s[:3]
u = (q[3:] - s[3:]) / np.linalg.norm(q[3:] - s[3:])
hit = np.mean(np.linalg.norm(rel - (rel @ u)[:, None] * u, axis=1) < enc.hard_body_km(p["area_nominal_m2"]))
check("Avoidance", "Chance of collision, large object", pc * 1e4, hit * 1e4, "in 10,000", 0.08, "statistics", "6 million random samples")
six = {x["id"]: x for x in lab.run(SCENARIOS["B"]["params"])["strategies"]}
check("Avoidance", "Distance moved by the plasma engine in 5.5 hours", np.linalg.norm(six["hall"]["displacement_rtn_m"]), np.linalg.norm(six["hall"]["detail"]["linear_displacement_rtn_m"]), "m", 0.02, "formula", "linear relative motion (Clohessy-Wiltshire)")
check("Avoidance", "Propellant used by the chemical engine", six["chemical"]["propellant_g"], 1e6 * (1 - math.exp(-six["chemical"]["delta_v_m_s"] / (220 * 9.80665))), "g", 1e-3, "formula", "rocket equation")
life = decision.lifetime(dict(crossing_angle_deg=90.0, tracking=0.5, hard_body_m=5.0, threshold=1e-4, last_h=6.0, interruption_mm_s=5.0, seed=1, alerts_per_year=200.0, altitude_km=550.0, mass_kg=250.0, propellant_kg=5.0, area_nominal_m2=4.0, density_factor=1.0, disposal_perigee_km=300.0, engine="hall"))
check("Avoidance", "Yearly risk if nobody ever acts, in the timing study", life["policies"][0]["risk_per_year"] * 1e4, 200 * math.pi * 0.005 ** 2 / 20 * 1e4, "in 10,000", 0.1, "formula", "target area over alert area")
home = lab.recover({**SCENARIOS["B"]["params"], "mass_kg": 250.0}, "hall")["options"][1]
check("Avoidance", "Distance from its old place after flying home", abs(home["final_offset_m"]), 0, "m", 10, "reference", "full simulation of the return", False)

# ---- engine and spacecraft
JPL = "https://descanso.jpl.nasa.gov/SciTechBook/series1/Goebel_09_Chap9_Flight.pdf"
spt = sc.hall(1350, 300)
check("Spacecraft", "Push of the flight-proven SPT-100 engine from our formulas", spt["thrust_n"] * 1000, 80, "mN", 0.05, "measured", "JPL textbook, table 9-8", url=JPL)
check("Spacecraft", "Its specific impulse", spt["isp_s"], 1600, "s", 0.08, "measured", "JPL textbook, table 9-8", url=JPL)
check("Spacecraft", "Specific impulse of our own engine", sc.hall(sc.HALL["power_w"], sc.operating_volts())["isp_s"], THRUSTERS["hall"]["isp_s"], "s", 0.02, "formula", "value used in the laboratory")
check("Spacecraft", "Sum of all part masses, propellant and margin", sum(sc.budget()["groups"].values()), sc.MASS_KG, "kg", 0.002, "formula", "must add up")
raw = (ROOT / "frontend/public/assets/models/aegis-01.glb").read_bytes()
size = struct.unpack("<I", raw[12:16])[0]
g, blob = json.loads(raw[20:20 + size]), 28 + size
TYPE = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}


def array(i, k):
    x = g["accessors"][i]
    w_ = g["bufferViews"][x["bufferView"]]
    return np.frombuffer(raw, TYPE[x["componentType"]], x["count"] * k, blob + w_.get("byteOffset", 0) + x.get("byteOffset", 0)).reshape(-1, k)


def triangles():
    def walk(i, m):
        o = g["nodes"][i]
        t = np.eye(4)
        if "matrix" in o:
            t = np.array(o["matrix"]).reshape(4, 4).T
        else:
            x, y, z, w_ = o.get("rotation", (0, 0, 0, 1))
            t[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w_), 2 * (x * z + y * w_)], [2 * (x * y + z * w_), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w_)], [2 * (x * z - y * w_), 2 * (y * z + x * w_), 1 - 2 * (x * x + y * y)]]) * np.array(o.get("scale", (1, 1, 1)))
            t[:3, 3] = o.get("translation", (0, 0, 0))
        m = m @ t
        if "mesh" in o:
            for q_ in g["meshes"][o["mesh"]]["primitives"]:
                P = array(q_["attributes"]["POSITION"], 3) @ m[:3, :3].T + m[:3, 3]
                yield P[array(q_["indices"], 1).ravel()].reshape(-1, 3, 3)
        for c in o.get("children", ()):
            yield from walk(c, m)
    return np.concatenate([x for i in g["scenes"][0]["nodes"] for x in walk(i, np.eye(4))])


tri = triangles()


def shadow(axis, step=0.004):
    """Area of the model's silhouette along an axis, counted on a fine grid."""
    from PIL import Image, ImageDraw
    keep = [i for i in range(3) if i != axis]
    t = tri[:, :, keep]
    lo = t.reshape(-1, 2).min(0)
    w_, h_ = (np.ceil((t.reshape(-1, 2).max(0) - lo) / step) + 2).astype(int)
    im = Image.new("1", (int(w_), int(h_)))
    dr = ImageDraw.Draw(im)
    for x in ((t - lo) / step).reshape(-1, 6):
        dr.polygon(list(map(float, x)), fill=1)
    return float(np.asarray(im).sum() * step * step)


z = sc.sizing()
check("Spacecraft", "Area of the 3D model seen from above", shadow(1), z["area_top_m2"], "m²", 0.12, "geometry", "area used in the calculations")
check("Spacecraft", "Area of the 3D model seen from the front", shadow(0), z["area_front_m2"], "m²", 0.12, "geometry", "area used in the calculations")
check("Spacecraft", "Wing span of the 3D model", np.ptp(tri[:, :, 2]), z["span_m"], "m", 0.01, "geometry", "span in the design")
by_hand = 3.918 * 0.48 ** (2 / 3) * 10.7 ** (1 / 3) * (52 / 70) ** (1 / 3) / (2.8 ** (1 / 3) * 2.71 ** (1 / 9) * 7 ** (2 / 3))
check("Spacecraft", "Largest particle a station-size shield stops at 7 km/s", ph.critical_diameter_cm(7, 0.5, 0.48, 10.7, yield_ksi=52) * 10, by_hand * 10, "mm", 1e-4, "formula", "NASA shield equation worked by hand", url="https://ntrs.nasa.gov/api/citations/20100006702/downloads/20100006702.pdf")

# ---- launch
ISRO = "https://www.isro.gov.in/mission_SSLV_D2.html"
for e in L.compare()["events"]:
    if not e["fitted"]:
        check("Launch", f"Height at {e['name'].replace('SS3', 'third-stage').replace('Fairing', 'nose-cone')}, real SSLV-D2 flight", e["model_km"], e["isro_km"], "km", 0.04, "measured", "ISRO flight profile", url=ISRO)
st = L.study()
check("Launch", "Mass at lift-off", st["liftoff_kg"] / 1000, 119, "t", 0.03, "measured", "ISRO", url=ISRO)
check("Launch", "Final speed against a circular orbit", st["final"]["v_m_s"], st["final"]["circular_m_s"], "m/s", 1e-3, "formula", "circular-orbit speed")
check("Launch", "Air density at 20 km", L.air(20000)[1] * 1000, 88.91, "g/m³", 0.005, "reference", "US Standard Atmosphere 1976")
check("Launch", "Load in the sling", st["sling"]["g"], 10000, "g", 0.02, "reference", "published by its developer", url="https://en.wikipedia.org/wiki/SpinLaunch")
spiral = st["raise"]
check("Launch", "Xenon for the climb from 450 to 550 km", spiral["xenon_kg"] * 1000, 250000 * (1 - math.exp(-spiral["delta_v_m_s"] / (1500 * 9.80665))), "g", 0.05, "formula", "slow-spiral formula")

s2 = sl.study()
mach, k = s2["machine"], sl.FIBRE["density"] * sl.W ** 2 / (2 * sl.FIBRE["stress"])
check("Sling", "Carbon fibre in the arm", mach["arm_kg"] / 1000, sl.FIBRE["density"] * mach["arm_tip_m2"] * math.exp(k * sl.R ** 2) * math.sqrt(math.pi / k) / 2 * math.erf(math.sqrt(k) * sl.R) / 1000, "t", 0.001, "formula", "equal-stress arm, solved exactly")
beta = sl.MASS / (sl.CD * math.pi * sl.DIAMETER ** 2 / 4)
column = (L.air(100)[0] - L.air(60000)[0]) / 9.8  # kg of air above each square metre
by_hand = math.sqrt(sl.V ** 2 * math.exp(-column / (beta * math.sin(math.radians(sl.ANGLE)))) - 2 * 9.71 * 59900)
check("Sling", "Speed left at 60 km height", sl.V - s2["coast_loss_m_s"], by_hand, "m/s", 0.02, "formula", "Allen-Eggers air braking plus the climb")
near = lambda t: min(s2["rows"], key=lambda x: abs(x["t"] - t))  # noqa: E731
a1, a2 = near(s2["marks"]["sep1"]), near(s2["marks"]["on2"])
check("Sling", "Speed after coasting to the second engine start", a2["v_m_s"], math.sqrt(a1["v_m_s"] ** 2 + 2 * MU_EARTH * 1e9 * (1 / (R_EARTH * 1e3 + a2["h_km"] * 1e3) - 1 / (R_EARTH * 1e3 + a1["h_km"] * 1e3))), "m/s", 0.001, "formula", "energy is kept without engine and air")

# ---- xenon veil
got = vl.column(200.0, 1e4, 1.5)[0][0]
check("Xenon veil", "Gas on the object's path, 200 m from the nozzle", 1000 * got, 1000 * 1.5 / vl.OPEN_S * (vl.K + 1) / (2 * math.pi * vl.U * 200) * math.sqrt(math.pi) * math.gamma((vl.K + 1) / 2) / math.gamma(vl.K / 2 + 1), "g/m²", 0.005, "formula", "free jet, summed exactly")
n8 = math.sqrt(vl.MU / (vl.RE + 800e3) ** 3)
check("Xenon veil", "Shift 7 orbits after braking by 7.7 mm/s", abs(float(ph.response(n8, np.array(14 * math.pi / n8))[1, 1])) * 0.0077, 1000, "m", 0.03, "reference", "CNES and CT Paris, EUCASS 2019-724, read from their figure", url=vl.SOURCES["cloud"]["url"])
from scipy.integrate import solve_ivp  # noqa: E402
r5, day = vl.RE + 560e3, 86400.0
v5 = math.sqrt(vl.MU / r5)
fly = lambda v: solve_ivp(lambda _, y: [y[2], y[3], *(-vl.MU * y[:2] / np.hypot(*y[:2]) ** 3)], (0, day), [r5, 0, 0, v], rtol=1e-12, atol=1e-6, method="DOP853").y[:2, -1]  # noqa: E731
p0, p1 = fly(v5), fly(v5 - 0.0125)
check("Xenon veil", "Shift along the path a day after 12.5 mm/s", abs(float(ph.response(v5 / r5, np.array(day))[1, 1])) * 0.0125, abs(float((p1 - p0) @ np.array([-p0[1], p0[0]]) / r5)), "m", 0.005, "reference", "orbit integrated step by step")

# ---- AEGIS-02
jm, a6 = mt.jump(100, 1200), mt.RE + 550e3
v6 = math.sqrt(mt.MU / a6)
go = lambda up, t: solve_ivp(lambda _, y: [y[2], y[3], *(-mt.MU * y[:2] / np.hypot(*y[:2]) ** 3)], (0, t), [a6, 0, up, v6], rtol=1e-12, atol=1e-7, method="DOP853").y[:2, -1]  # noqa: E731
check("AEGIS-02", "Height of a jump after 20 minutes", 100, float(np.hypot(*go(jm["dv_m_s"], 1200)) - a6), "m", 0.01, "reference", "orbit integrated step by step")
check("AEGIS-02", "Distance from the old place after one orbit", 0, float(np.hypot(*(go(jm["dv_m_s"], jm["return_s"]) - go(0, jm["return_s"])))), "m", 0.5, "reference", "orbit integrated step by step", relative=False)
W = mt.wind_table()
check("AEGIS-02", "Target seen from ahead, design against 3D model", sum(k_ * w_ * h_ for k_, w_, h_ in mt.shape(0, 0)), W["manta"]["around"][0]["area"], "m²", 0.13, "geometry", "rays shot at the finished model")
check("AEGIS-02", "Target seen from the side, design against 3D model", sum(k_ * w_ * h_ for k_, w_, h_ in mt.shape(90, 0)), W["manta"]["around"][6]["area"], "m²", 0.13, "geometry", "rays shot at the finished model")
warm = math.sqrt(0.95 * 2 * 2 * 1.380649e-23 * 300 / (16 * 1.66053907e-27) / 7700 ** 2 + 0.05)
check("AEGIS-02", "Drag coefficient broadside to the wind", W["manta"]["drag"][0][-1] / W["manta"]["area"][0][-1], 2 * (1 + 2 / 3 * warm), "", 0.04, "formula", "flat plate in free-molecular flow")
fu = mt.futures({"minutes": 40, "azimuth_deg": 45, "miss_up_m": 10, "miss_side_m": 40, "data_age_h": 8, "debris_m": 0.5, "altitude_km": 550, "target": 1e-6, "second": False, "second_up_m": 0})
cut = lambda half, mu, s: 0.5 * (math.erf((half - mu) / s / math.sqrt(2)) - math.erf((-half - mu) / s / math.sqrt(2)))  # noqa: E731
check("AEGIS-02", "Hits among 14 million futures", fu["stay"], mt.FUTURES * sum(k_ * cut(w_ / 2, 40, fu["sigma_side_m"]) * cut(h_ / 2, 10, fu["sigma_up_m"]) for k_, w_, h_ in mt.turned(45, 0.5)), "futures", 0.12, "formula", "exact integral of the same errors")

# ---- debris
f = d.fragments("collision", 5000, 0.1, False, np.random.default_rng(2), 100000)
check("Debris", "Fragments over 20 cm in a simulated break-up", np.sum(f["size_m"] >= 0.2), len(f["size_m"]) * (0.2 ** -1.71 - 1) / (0.1 ** -1.71 - 1), "pieces", 0.08, "formula", "NASA Standard Breakup Model")
real = json.loads((ROOT / "docs/data/breakup_comparison.json").read_text())
N = "https://ntrs.nasa.gov/api/citations/20150003820/downloads/20150003820.pdf"
for k, name in (("cosmos-2251", "Cosmos 2251"), ("iridium-33", "Iridium 33")):
    x = real[k]
    check("Debris", f"{name}: fragments still up after 3.9 years", 100 * x["in_orbit_after_3.9_years"]["model"], 100 * x["in_orbit_after_3.9_years"]["nasa"], "%", 0.10, "measured", "NASA count, January 2013", url=N)
    check("Debris", f"{name}: typical height of the survivors today", x["median_altitude_km"]["model"], x["median_altitude_km"]["real"], "km", 0.10, "measured", "CelesTrak catalogue")

GAPS = [
    ("Air density", "One average atmosphere. Real density changes several-fold with the 11-year solar cycle, and no space-weather source is connected.", "Drag, re-entry times and lifetimes can be off by a factor of two to three."),
    ("Position errors", "The uncertainties in the laboratory are assumed, not measured for each object.", "Collision chances there show relations, not real risks."),
    ("Break-up clouds", "Without the solar cycle, sunlight pressure and tumbling, too many fragments are lost early and too many fly high.", "The two rows marked 'differs' show how much."),
    ("Rocket details", "Empty masses, motor efficiency, drag and steering of the SSLV are not published and were estimated.", "The flight fits the real one, but is not a mission design. Wind, bending and vibration are missing."),
    ("Strength limits", "Allowed loads of mirror, bearings, bolts and walls are typical values. No structural analysis was made.", "The sling's verdict is safe, because loads exceed the limits 6 to 77 times. A real design needs tests."),
    ("Sling details", "The projectile's masses, engines and drag, the arm's material and the clamp that stops the tumbling are our estimates. No sling has reached orbit.", "The flight shows what would be needed, not that it can be built."),
    ("Xenon veil", "The shape of the jet, the speed of the valve and the precision of the flyby are assumed. How the push turns the dead object, and whether the new path is free, is not calculated.", "The size of the effect is right; that it can be done with this precision has not been shown."),
    ("Late dodging", "Position errors are those the warnings state; real ones are often larger. In the blind test one of six real threats was not solved with data 8 hours old, and six is a small number. Only one or two objects are checked, not all traffic, and flight rules for decisions on board do not exist yet.", "The physics of the jump is right. Whether operators would allow it is open."),
    ("Spacecraft design", "Part masses and efficiencies are typical assumptions. Nothing has been built, tested or reviewed by a space agency.", "Both are first concepts, with 14 % and 9 % margin."),
    ("AI risk models", "For alarms at 2, 3, 4 and 6 days, the trained models did not beat a simple rule that reads the newest warning, so the rule is used. At 5 days a trained model is used, and it missed 12 of 14 dangerous events in the test.", "The forecasts help to sort events. They must not decide alone."),
]
out = {"generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "rows": rows, "gaps": [{"topic": a_, "what": b_, "effect": c_} for a_, b_, c_ in GAPS]}
(ROOT / "docs/data/physics_audit.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
for x in rows:
    print("ok  " if x["ok"] else "DIFF", x["area"], "|", x["what"], "|", f"{x['ours']:.5g} vs {x['reference']:.5g} {x['unit']}", "|", f"{100 * x['error']:.2f} %" if x["relative"] else f"{x['error']:.3g}")
print(sum(x["ok"] for x in rows), "of", len(rows), "agree")
