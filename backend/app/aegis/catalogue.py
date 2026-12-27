"""Propulsion profiles, technology status and scenarios A-I of the AEGIS laboratory.

Every spacecraft, debris object and encounter here is HYPOTHETICAL. Thruster figures are representative values chosen for the
comparison, except where `basis` names a published unit. `status` is the maturity of the technology, not of this model.
"""
from __future__ import annotations

SOURCES = {
    "breakup": {"title": "Johnson et al., NASA's new breakup model of EVOLVE 4.0 (2001); coefficients checked against ESA's implementation", "url": "https://github.com/esa/NASA-breakup-model-cpp"},
    "cosmos": {"title": "Liou, An Analysis of the FY-1C, Iridium 33, and Cosmos 2251 Fragments, NASA (2013)", "url": "https://ntrs.nasa.gov/api/citations/20150003820/downloads/20150003820.pdf"},
    "cara": {"title": "NASA Spacecraft Conjunction Assessment and Collision Avoidance Best Practices Handbook, Rev 2 (2026)", "url": "https://ntrs.nasa.gov/api/citations/20260000453/downloads/CA_Handbook_Volume1-NASA-SP-20205011318_REV2-VOL1.pdf"},
    "nasa_soa": {"title": "NASA, State-of-the-Art of Small Spacecraft Technology: In-Space Propulsion (2026)", "url": "https://www.nasa.gov/smallsat-institute/sst-soa/in-space_propulsion"},
    "iodine": {"title": "Rafalskyi et al., In-orbit demonstration of an iodine electric propulsion system, Nature 599 (2021)", "url": "https://doi.org/10.1038/s41586-021-04015-y"},
    "neworbit": {"title": "Air-breathing electric propulsion developments at NewOrbit Space (2026): about 6 mN of thrust against 26 mN of drag in a ground test", "url": "https://doi.org/10.1007/s44205-026-00226-5"},
    "ducking": {"title": "SpaceX's description of Starlink 'ducking'", "url": "https://www.astronomy.com/space-exploration/spacex-defends-starlink-over-collision-concerns/"},
    "whipple": {"title": "Ryan & Christiansen, ballistic limit of metallic Whipple shields (2010), NTRS 20100006702; NASA JSC-64399 handbook", "url": "https://ntrs.nasa.gov/api/citations/20100006702/downloads/20100006702.pdf"},
    "omlet": {"title": "ESA, OMLET laser momentum transfer (February 2026): moving from requirements to design", "url": "https://www.esa.int/ESA_Multimedia/Videos/2026/02/Moving_space_debris_out_of_the_way_with_OMLET"},
    "clearspace": {"title": "ESA, ClearSpace-1 ready to be built (17 November 2026): construction contract signed", "url": "https://www.esa.int/articles/about-us/directorates/operations/space-safety/clean-space/clearspace-1-ready-to-be-built"},
}

# power_w is the electrical input; None means it does not limit the thruster (chemical).
THRUSTERS = {
    "chemical": {"name": "Chemical (monopropellant)", "thrust_n": 10.0, "isp_s": 220.0, "power_w": None, "status": "operational", "source": "nasa_soa", "basis": "representative hydrazine-class values"},
    "hall": {"name": "Hall-effect plasma", "thrust_n": 0.1, "isp_s": 1500.0, "power_w": 1470.0, "status": "operational", "source": "nasa_soa", "basis": "representative; power from thrust x exhaust speed / (2 x 50 % efficiency)"},
    "ion": {"name": "Gridded ion (xenon)", "thrust_n": 0.03, "isp_s": 3000.0, "power_w": 735.0, "status": "operational", "source": "nasa_soa", "basis": "representative; 60 % efficiency"},
    "iodine": {"name": "Iodine ion (NPT30-I2 class)", "thrust_n": 0.0008, "isp_s": 2400.0, "power_w": 55.0, "status": "demonstrated", "source": "iodine", "basis": "published flight unit: 0.8 mN at 55 W"},
}
OTHERS = {
    "abep": {"name": "Air-breathing plasma", "status": "experimental", "source": "neworbit"},
    "differential_drag": {"name": "Differential drag", "status": "demonstrated", "source": None},
    "ducking": {"name": "Ducking", "status": "operational", "source": "ducking"},
    "burn_and_duck": {"name": "Manoeuvre + ducking", "status": "operational", "source": "ducking"},
    "shield": {"name": "Whipple shield", "status": "operational", "source": "whipple"},
    "laser": {"name": "Laser debris nudging", "status": "concept", "source": "omlet"},
    "removal": {"name": "Active debris removal", "status": "concept", "source": "clearspace"},
}
SELECTABLE = ("operational", "demonstrated")  # the selector never recommends experimental or concept technology

DEFAULTS = {
    "altitude_km": 550.0, "inclination_deg": 53.0, "crossing_angle_deg": 90.0, "miss_rtn_m": [20.0, 40.0, 0.0], "warning_h": 24.0,
    "mass_kg": 250.0, "propellant_kg": 2.0, "array_w": 2200.0, "bus_w": 300.0, "battery_wh": 1000.0, "long_eclipse": False,
    "area_min_m2": 1.2, "area_nominal_m2": 4.0, "area_max_m2": 10.0, "density_factor": 1.0,
    "debris_diameter_m": 0.1, "debris_mass_kg": 0.5, "sigma_sat_rtn_m": [20.0, 100.0, 20.0], "sigma_debris_rtn_m": [50.0, 400.0, 50.0],
    "target_pc": 1e-6, "reaction_h": 0.5, "slew_min": 10.0, "thrusters": ["chemical", "hall", "ion", "iodine"], "abep": False,
    "bumper_mm": 1.0, "wall_mm": 2.0, "spacing_mm": 50.0, "threats_per_year": 6.0,
}

_S = [
    ("A", "48-hour warning", "Plenty of time: does low-thrust plasma do the job for less propellant?", {"warning_h": 48.0}),
    ("B", "6-hour warning", "Can a finite, low thrust still move the spacecraft far enough?", {"warning_h": 6.0, "mass_kg": 1000.0, "miss_rtn_m": [5.0, 20.0, 0.0]}),
    ("C", "Extremely late detection", "Twelve minutes, less than the 30 minutes needed to plan a burn.", {"warning_h": 0.2, "miss_rtn_m": [5.0, 20.0, 0.0]}),
    ("D", "Almost out of propellant", "A chemical-only spacecraft with 0.2 grams left. Can the air itself move it?", {"altitude_km": 400.0, "warning_h": 36.0, "propellant_kg": 0.0002, "thrusters": ["chemical"]}),
    ("E", "Power-limited in eclipse", "Small solar arrays, a small battery and the longest eclipses.", {"warning_h": 1.5, "array_w": 1200.0, "battery_wh": 300.0, "bus_w": 150.0, "long_eclipse": True, "mass_kg": 800.0}),
    ("F", "Very low Earth orbit", "Thick air at 200 km: collect it as propellant?", {"altitude_km": 200.0, "warning_h": 8.0, "abep": True, "mass_kg": 200.0, "array_w": 2200.0,
        "area_min_m2": 0.6, "area_nominal_m2": 0.8, "area_max_m2": 1.6, "propellant_kg": 0.5, "debris_diameter_m": 0.3, "debris_mass_kg": 20.0}),
    ("G", "Particle too small to track", "Three millimetres: nobody sees it coming.", {"debris_diameter_m": 0.003, "debris_mass_kg": 4e-5, "warning_h": 0.0, "wall_mm": 3.0, "spacing_mm": 100.0}),
    ("H", "Defunct satellite", "A dead 800 kg satellite: dodge now, and consider removing it later.", {"altitude_km": 750.0, "inclination_deg": 86.0, "warning_h": 24.0, "debris_diameter_m": 3.0, "debris_mass_kg": 800.0,
        "sigma_debris_rtn_m": [15.0, 80.0, 15.0]}),
    ("I", "Repeated threats", "Thirty avoidance manoeuvres a year: how long does the propellant last?", {"warning_h": 24.0, "threats_per_year": 30.0}),
]
SCENARIOS = {k: {"id": k, "title": t, "question": q, "params": {**DEFAULTS, **p}} for k, t, q, p in _S}

LIMITS = {  # (lowest, highest) accepted by the API and shown by the sliders
    "altitude_km": (180, 1200), "inclination_deg": (0, 180), "crossing_angle_deg": (10, 180), "warning_h": (0, 48), "mass_kg": (50, 1000), "propellant_kg": (0, 5),
    "array_w": (50, 6000), "bus_w": (10, 2000), "battery_wh": (20, 5000), "area_min_m2": (0.05, 20), "area_nominal_m2": (0.05, 40), "area_max_m2": (0.05, 80),
    "density_factor": (0.2, 5), "debris_diameter_m": (0.0005, 10), "debris_mass_kg": (1e-6, 10000), "target_pc": (1e-8, 1e-3), "reaction_h": (0, 12), "slew_min": (0.5, 60),
    "bumper_mm": (0.1, 10), "wall_mm": (0.2, 20), "spacing_mm": (5, 400), "threats_per_year": (0, 200),
}
TRACKABLE_M = 0.05  # objects under about 5-10 cm are not routinely tracked in low orbit
