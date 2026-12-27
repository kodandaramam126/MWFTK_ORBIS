"""Compare the simulated break-up clouds with the real ones of 10 February 2009 (Cosmos 2251 and Iridium 33).

    python scripts/compare-breakup.py        (needs data/cache/celestrak, which the server fills)

Real survivors: the CelesTrak groups. NASA's count for January 2013 (NTRS 20150003820): Cosmos 2251 1603 catalogued, 1342 in orbit;
Iridium 33 598 catalogued, 479 in orbit.
"""
import json
import math
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import numpy as np  # noqa: E402

from app.aegis import debris as d  # noqa: E402
from app.orbital_physics.twobody import MU_EARTH, R_EARTH, circular_state  # noqa: E402

EVENT = datetime(2009, 2, 10)
out = {}
for name, mass, inc, alt, nasa in (("cosmos-2251", 900.0, 74.0, 790.0, 1342 / 1603), ("iridium-33", 560.0, 86.4, 780.0, 479 / 598)):
    rows = [x for x in json.loads(json.loads((ROOT / f"data/cache/celestrak/gp-{name}-debris.json").read_text())["body"]) if "DEB" in x["OBJECT_NAME"]]
    a = np.array([(MU_EARTH / (float(x["MEAN_MOTION"]) * 2 * math.pi / 86400) ** 2) ** (1 / 3) for x in rows]) - R_EARTH
    e = np.array([float(x["ECCENTRICITY"]) for x in rows])
    years = (max(datetime.fromisoformat(x["EPOCH"]) for x in rows) - EVENT).days / 365.25
    f = d.fragments("collision", mass, 0.1, False, np.random.default_rng(1), 1500)
    r, v = map(np.array, circular_state(alt, inc, 30, 20))
    h = d.evolve(d.elements(np.repeat(r[None], len(f["aom"]), 0), v + f["dv_m_s"] / 1000), f["aom"], np.array([0, 3.92, years]) * 365.25 * 86400)
    ok = np.isfinite(h["a"][2])
    out[name] = {"years": round(years, 1), "real_objects": len(rows), "in_orbit_after_3.9_years": {"nasa": round(nasa, 2), "model": round(float(np.isfinite(h["a"][1]).mean()), 2)},
                 "median_altitude_km": {"real": round(float(np.median(a))), "model": round(float(np.median(h["a"][2][ok]) - R_EARTH))},
                 "p95_altitude_km": {"real": round(float(np.percentile(a, 95))), "model": round(float(np.percentile(h["a"][2][ok], 95) - R_EARTH))},
                 "median_eccentricity": {"real": round(float(np.median(e)), 4), "model": round(float(np.median(h["e"][2][ok])), 4)}}
(ROOT / "docs/data/breakup_comparison.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
print(json.dumps(out, indent=1))
