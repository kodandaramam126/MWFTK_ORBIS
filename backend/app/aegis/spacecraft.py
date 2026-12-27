"""AEGIS-01: the proposed spacecraft. One definition shared by the Blender model, the laboratory and the tests.

A design study, not a real spacecraft. Dimensions follow from the laboratory's own assumptions (250 kg, 0.1 N Hall thruster at
1.47 kW, 1.2 kWh, 1.2 to 10 m^2) by the short calculations below. Specific values such as W/m^2 or Wh/kg are typical figures we
assumed; `basis` says where each number comes from. Pure Python, because Blender imports it too.

Axes (metres): +X flight direction, +Z away from the Earth, wings along Y. The engines fire towards -X.
"""
from __future__ import annotations

import math

G0, E_CHARGE, AMU, SIGMA = 9.80665, 1.602176634e-19, 1.66053907e-27, 5.670374e-8
SUN = 1361.0  # W/m^2 at 1 au

BUS = (1.00, 1.00, 0.95)  # x, y, z
WING = {"panels": 4, "chord": 0.95, "length": 1.10, "gap": 0.02, "yoke": 0.38, "thick": 0.022}  # chord along x, length along y
MASS_KG, XENON_KG, HYDRAZINE_KG = 250.0, 4.0, 1.0
BATTERY_WH, BUS_LOAD_W = 1200.0, 300.0
HALL = {"thrust_n": 0.1, "power_w": 1470.0, "isp_s": 1500.0, "channel_mm": 100.0}
CHEMICAL = {"thrust_n": 10.0, "isp_s": 220.0}
SHIELD = {"bumper_mm": 1.0, "wall_mm": 2.0, "gap_mm": 50.0, "wrap": 0.15}  # covers the front face and wraps around both sides
SAIL_M2 = 25.0
# what sticks out of the box when seen from the front [m^2]; checked against the 3D model by scripts/physics-audit.py
FRONT_EXTRAS = {"shield overhang": 0.107, "telescope tube": 0.061, "open telescope door": 0.13, "sail box": 0.033, "star trackers": 0.05, "wing roots": 0.06, "antennas and reflectors": 0.05}
RADIATOR = (0.81, 0.86)  # each side, x and z

# ---- Hall thruster: Goebel & Katz, Fundamentals of Electric Propulsion, JPL (2008), eqs. 2.3-8 to 2.3-16 and section 7.3
JPL = {"current_utilization": 0.70, "voltage_utilization": 0.95, "mass_utilization": 0.95, "thrust_correction": 0.915}  # SPT-100 values given there
CATHODE_FLOW = 0.06  # share of the propellant that feeds the cathode and gives no thrust (assumed)
GASES = {"xenon": {"u": 131.293, "ev": 12.13}, "krypton": {"u": 83.798, "ev": 14.00}, "argon": {"u": 39.948, "ev": 15.76}}


def hall(power_w: float, volts: float, gas: str = "xenon") -> dict:
    """Performance of a Hall thruster from its discharge voltage and power. The efficiencies are those of a 1.35 kW xenon thruster;
    with krypton or argon the real ones are lower, so those results are upper limits."""
    m, amps = GASES[gas]["u"] * AMU, power_w / volts
    beam, v = JPL["current_utilization"] * amps, math.sqrt(2 * E_CHARGE * JPL["voltage_utilization"] * volts / m)
    thrust = JPL["thrust_correction"] * beam * m / E_CHARGE * v
    flow = beam * m / E_CHARGE / JPL["mass_utilization"] / (1 - CATHODE_FLOW)
    return {"gas": gas, "amps": amps, "beam_amps": beam, "ion_speed_m_s": v, "thrust_n": thrust, "flow_mg_s": flow * 1e6, "isp_s": thrust / (flow * G0), "efficiency": thrust ** 2 / (2 * flow * power_w), "ions_per_s": beam / E_CHARGE}


def operating_volts() -> float:
    """Discharge voltage at which the lab's engine (0.1 N from 1.47 kW) is this physics."""
    m = GASES["xenon"]["u"] * AMU
    return 2 * m * JPL["voltage_utilization"] / E_CHARGE * (JPL["thrust_correction"] * JPL["current_utilization"] * HALL["power_w"] / HALL["thrust_n"]) ** 2


# ---- sizing
def sizing() -> dict:
    area = 2 * WING["panels"] * WING["chord"] * WING["length"]
    per_m2 = SUN * 0.30 * 0.88 * 0.92 * 0.80  # cells 30 %, packing, heat, and losses with ageing
    shield = BUS[1] * BUS[2] + 2 * SHIELD["wrap"] * BUS[2]
    waste = BUS_LOAD_W + 0.07 * HALL["power_w"]  # everything the bus uses, and what the power unit loses
    radiator_m2 = waste / (0.88 * SIGMA * 303.0 ** 4 - 120.0)  # at 30 C, with 120 W/m^2 absorbed from the Earth and Sun
    sphere = lambda kg, density: 2 * (3 * kg / density / (4 * math.pi)) ** (1 / 3)  # noqa: E731
    mid = BUS[1] / 2 + WING["yoke"] + (WING["panels"] * (WING["length"] + WING["gap"])) / 2
    inertia = 210 * (BUS[0] ** 2 + BUS[2] ** 2) / 12 + 2.8 * area * WING["chord"] ** 2 / 12  # about the wing axis
    slew = 4 * (math.pi / 2) / 600.0 ** 2  # rad/s^2: a quarter turn in ten minutes, speeding up then slowing down
    ve_x, ve_c = HALL["isp_s"] * G0, CHEMICAL["isp_s"] * G0
    return {"array_m2": area, "array_w_per_m2": per_m2, "array_w": area * per_m2, "span_m": 2 * mid + WING["panels"] * (WING["length"] + WING["gap"]), "battery_kg": BATTERY_WH / 150.0, "shield_m2": shield,
            "shield_kg": shield * (SHIELD["bumper_mm"] + SHIELD["wall_mm"]) / 1000 * 2710, "waste_w": waste, "radiator_m2": radiator_m2, "xenon_tank_m": sphere(XENON_KG, 1350.0), "hydrazine_tank_m": sphere(HYDRAZINE_KG * 1.15, 1004.0),
            "delta_v_hall_m_s": ve_x * math.log(MASS_KG / (MASS_KG - XENON_KG)), "delta_v_chemical_m_s": ve_c * math.log(MASS_KG / (MASS_KG - HYDRAZINE_KG)), "inertia_kg_m2": inertia, "duck_torque_n_m": inertia * slew, "duck_momentum_n_m_s": inertia * slew * 300.0,
            "full_thrust_min_on_battery": 60 * 0.3 * BATTERY_WH / (HALL["power_w"] + BUS_LOAD_W), "area_front_m2": BUS[1] * BUS[2] + area / WING["chord"] * WING["thick"] + sum(FRONT_EXTRAS.values()), "area_top_m2": area + BUS[0] * BUS[1]}


# id, name, group, mass [kg], maturity, explode direction (x, y, z), what it does, why it is like this
def parts() -> list[dict]:
    s, v = sizing(), operating_volts()
    h = hall(HALL["power_w"], v)
    rows = [
        ("hall_thruster", "Hall-effect plasma thruster", "Propulsion", 3.6, "operational", (-1.5, 0, 0.15), "Turns xenon into plasma and throws it out at nearly 18 km/s. It pushes with only the weight of ten grams, but it can do so for hours.",
         f"{HALL['thrust_n'] * 1000:.0f} mN from {HALL['power_w'] / 1000:.2f} kW. By the JPL textbook's equations that means {v:.0f} V and {h['amps']:.1f} A, with xenon leaving at {h['ion_speed_m_s'] / 1000:.1f} km/s."),
        ("cathode", "Hollow cathode", "Propulsion", 0.4, "operational", (-1.75, 0, 0.55), "Releases electrons. Some start the plasma; the rest join the departing ions, so the spacecraft does not charge up.", "Every ion that leaves must be matched by one electron. Two are fitted, because the thruster cannot run without one."),
        ("chemical_thruster", "Chemical thruster", "Propulsion", 0.9, "operational", (-1.5, 0, -0.35), "The emergency engine: a hundred times stronger than the plasma thruster, for when minutes matter.", f"{CHEMICAL['thrust_n']:.0f} N on hydrazine. It needs no electricity, but about seven times more propellant for the same push."),
        ("rcs", "Attitude thrusters", "Propulsion", 1.2, "operational", (0, 0, 0), "Small jets at the corners. They unload the reaction wheels and help point the spacecraft.", "Four clusters, so that losing one leaves full control."),
        ("xenon_tank", "Xenon tank", "Propulsion", 2.6, "operational", (-0.35, 0.95, 0.75), "Holds the plasma thruster's propellant as a very dense, compressed gas.", f"{XENON_KG:.0f} kg fit in a sphere {100 * s['xenon_tank_m']:.0f} cm across and give {s['delta_v_hall_m_s']:.0f} m/s in total."),
        ("hydrazine_tank", "Hydrazine tank", "Propulsion", 1.3, "operational", (-0.35, -0.95, 0.75), "Fuel for the chemical and attitude thrusters.", f"{HYDRAZINE_KG:.0f} kg in a sphere {100 * s['hydrazine_tank_m']:.0f} cm across: {s['delta_v_chemical_m_s']:.1f} m/s, kept for emergencies."),
        ("ppu", "Power processing unit", "Power", 10.5, "operational", (-0.55, 0.0, 1.35), "Converts the arrays' power into the high voltage the plasma thruster needs.", f"Handles {HALL['power_w'] / 1000:.2f} kW. About 7 % turns into heat, which the radiators must remove."),
        ("solar_arrays", "Solar arrays", "Power", 2.8 * s["array_m2"], "operational", (0, 0, 0), "Eight panels turn sunlight into electricity. Broadside, they also work as an air brake.", f"{s['array_m2']:.1f} m² × {s['array_w_per_m2']:.0f} W/m² (after ageing) = {s['array_w'] / 1000:.1f} kW: enough for the plasma thruster, the bus and charging at once."),
        ("array_drives", "Array drives", "Power", 7.0, "operational", (0, 0, 0), "Turn the wings to follow the Sun, or fold them edge-on for ducking.", "Each wing turns on its own, so the area facing the air can be chosen: the lab's differential drag."),
        ("battery", "Battery", "Power", s["battery_kg"], "operational", (0.45, 0.75, 1.15), "Carries the spacecraft through the Earth's shadow, about 35 minutes of every orbit.", f"{BATTERY_WH / 1000:.1f} kWh. Using only 30 % of it, to protect its life, it can feed the plasma thruster for {s['full_thrust_min_on_battery']:.0f} minutes without sunlight."),
        ("computer", "Flight computer", "Brain", 6.5, "operational", (0.45, -0.75, 1.15), "Runs the spacecraft. In our concept it also holds the pre-approved ducking response for very late warnings.", "Doubled, with automatic switch-over. Manoeuvres still need an operator's approval."),
        ("reaction_wheels", "Reaction wheels", "Pointing", 9.6, "operational", (0.0, 0.0, 1.75), "Four spinning wheels. Speeding one up turns the spacecraft the other way, without propellant.", f"A quarter turn in ten minutes for ducking takes only {1000 * s['duck_torque_n_m']:.1f} mN·m; the wheels are far stronger. Four, so that one may fail."),
        ("star_trackers", "Star trackers", "Pointing", 1.4, "operational", (0.35, 0, 0.55), "Cameras that recognise star patterns to know exactly which way the spacecraft points.", "Two, looking in different directions, so the Sun never blinds both."),
        ("telescope", "Earth-observation telescope", "Mission", 42.0, "operational", (0, 0, -1.35), "The reason the spacecraft exists: it photographs the Earth. Everything else keeps it safe and pointed.", "Its view is lost whenever the spacecraft turns away: the interruption that the lab counts as a cost."),
        ("sentinel", "Debris sentinel", "Safety", 5.5, "concept", (1.25, 0.28, 0.25), "Camera and laser rangefinder looking ahead. They measure passing debris, to improve forecasts for everyone.", "Our proposal. It cannot replace ground tracking: at 10 km/s, debris seen 300 km away arrives in 30 seconds."),
        ("whipple_shield", "Whipple shield", "Safety", s["shield_kg"], "operational", (1.0, 0, 0), "Two thin plates with a gap. The first shatters a tiny particle, and the second stops the spread-out cloud.", f"{s['shield_m2']:.1f} m² over the front and front corners, where most debris arrives. With {SHIELD['gap_mm']:.0f} mm between plates it stops aluminium particles of about 2.6 mm at 10 km/s."),
        ("retroreflector", "Laser retroreflectors", "Safety", 0.3, "operational", (0.35, -0.3, -1.0), "Passive mirrors for laser tracking from the ground, which can locate the spacecraft far better than radar.", "They need no power and work even if the spacecraft is dead. Better tracking means fewer false alarms: see the lab's tracking slider."),
        ("drag_sail", "Drag sail (stowed)", "Safety", 4.2, "demonstrated", (-0.55, 0, 1.0), "At the end of the mission it unfolds and lets the thin air pull the spacecraft down, even without power.", f"{SAIL_M2:.0f} m². The laboratory's re-entry model shows how many years it saves."),
        ("grapple", "Docking fixture", "Safety", 1.1, "concept", (-1.1, 0.55, -0.1), "A standard handle and markers for a servicing spacecraft, so AEGIS-01 can be refuelled or removed if it fails.", "Our proposal: it makes our own satellite easy to clean up."),
        ("antennas", "Antennas", "Communication", 4.8, "operational", (0.35, 0.25, -1.0), "A flat, steerable X-band panel sends pictures to the ground. Small S-band antennas carry warnings and commands.", "A late warning only helps if it arrives: the S-band antennas see all directions, so contact does not depend on pointing."),
        ("gnss", "Navigation antennas", "Pointing", 0.4, "operational", (-0.25, 0, 0.6), "Receive GPS and other navigation satellites to know the orbit within metres.", "Knowing its own position precisely halves the problem of predicting a close approach."),
        ("radiators", "Radiators", "Structure", 7.5, "operational", (0, 0, 0), "White panels that glow heat away into space. In a vacuum there is no other way to cool down.", f"{s['waste_w']:.0f} W of waste heat needs {s['radiator_m2']:.2f} m² at 30 °C. The two sides offer {2 * RADIATOR[0] * RADIATOR[1]:.2f} m²."),
        ("structure", "Structure and insulation", "Structure", 45.0, "operational", (0, 0, 0), "An aluminium-honeycomb box wrapped in gold-coloured foil blankets that keep temperatures steady.", f"{BUS[0]:.1f} × {BUS[1]:.1f} × {BUS[2]:.2f} m. The arrays unfold to a span of {s['span_m']:.1f} m."),
    ]
    out = [dict(zip(("id", "name", "group", "mass_kg", "maturity", "explode", "does", "why"), r)) for r in rows]
    for p in out:
        p["mass_kg"] = round(p["mass_kg"], 1)
    return out


def budget() -> dict:
    p = parts()
    dry = sum(x["mass_kg"] for x in p) + 14.0  # harness, pipes and brackets
    groups: dict[str, float] = {"Wiring and pipes": 14.0, "Propellant": XENON_KG + HYDRAZINE_KG}
    for x in p:
        groups[x["group"]] = groups.get(x["group"], 0) + x["mass_kg"]
    groups["Margin"] = MASS_KG - dry - XENON_KG - HYDRAZINE_KG
    return {"total_kg": MASS_KG, "groups": {k: round(v, 1) for k, v in groups.items()}, "margin_share": groups["Margin"] / MASS_KG}


def lab_params() -> dict:
    """The laboratory's parameters for this spacecraft, so that the mission is flown with the design itself."""
    z = sizing()
    return {"altitude_km": 550.0, "mass_kg": MASS_KG, "propellant_kg": XENON_KG + HYDRAZINE_KG, "battery_wh": BATTERY_WH, "array_w": round(z["array_w"]), "bus_w": BUS_LOAD_W, "area_min_m2": round(z["area_front_m2"], 2), "area_max_m2": round(z["area_top_m2"], 1), "thrusters": ["chemical", "hall"],
            "bumper_mm": SHIELD["bumper_mm"], "wall_mm": SHIELD["wall_mm"], "spacing_mm": SHIELD["gap_mm"]}


def describe() -> dict:
    v = operating_volts()
    return {"provenance": "design_study", "name": "AEGIS-01", "bus_m": BUS, "wing": WING, "sizing": sizing(), "parts": parts(), "budget": budget(), "hall": {**HALL, "volts": v, "check": hall(HALL["power_w"], v), "constants": JPL, "cathode_flow": CATHODE_FLOW, "gases": GASES},
            "source": {"title": "Goebel & Katz, Fundamentals of Electric Propulsion: Ion and Hall Thrusters, JPL (2008), chapters 7 and 9", "url": "https://descanso.jpl.nasa.gov/SciTechBook/series1/Goebel_07_Chap7_Hall.pdf"}}
