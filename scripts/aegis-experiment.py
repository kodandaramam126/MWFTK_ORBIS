"""Does choosing between strategies beat always using one? Random hypothetical encounters, every strategy flown in the AEGIS simulation.

    python scripts/aegis-experiment.py [--runs 200] [--seed 12] [--jobs 5]

Writes docs/data/aegis_experiment.json. "Solved" = risk at or below the target with no new close approach. An adaptive choice can only
solve what at least one of its strategies solves, so its solve rate is the best possible by construction; what is measured is how much
that gains over each single technology, what it costs, and how often nothing works.
"""
import argparse
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import numpy as np  # noqa: E402

from app.aegis import lab  # noqa: E402
from app.aegis.catalogue import DEFAULTS, SELECTABLE  # noqa: E402

RANGES = {"warning_h": (0.3, 48), "mass_kg": (50, 1000), "propellant_kg": (1e-4, 5), "altitude_km": (300, 900), "array_w": (300, 4000), "battery_wh": (100, 2000), "density_factor": (0.4, 3)}  # log-uniform


def draw(rng) -> dict:
    p = {k: float(math.exp(rng.uniform(math.log(a), math.log(b)))) for k, (a, b) in RANGES.items()}
    p["bus_w"] = 0.25 * p["array_w"]
    p["crossing_angle_deg"], p["long_eclipse"] = float(rng.uniform(20, 170)), bool(rng.random() < 0.5)
    p["miss_rtn_m"] = [float(x) for x in rng.normal(0, [30, 100, 30])]
    return {**DEFAULTS, **p}


def one(p: dict):
    try:
        r = lab.run(p)
    except (ArithmeticError, ValueError):
        return None
    ok = {s["id"]: {"g": s["propellant_g"], "wh": s["energy_wh"], "h": s["action_h"]} for s in r["strategies"]
          if s["outcome"] == "meets_target" and s["maturity"] in SELECTABLE and not (s["secondary"] or {}).get("new")}
    return {"needed": r["baseline"]["pc"] > p["target_pc"], "warning_h": p["warning_h"], "solved": ok, "ranking": r["selection"]["ranking"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=200)
    ap.add_argument("--seed", type=int, default=12)
    ap.add_argument("--jobs", type=int, default=5)
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed)
    cases = [draw(rng) for _ in range(a.runs)]
    with ProcessPoolExecutor(a.jobs) as pool:
        got = [x for x in pool.map(one, cases, chunksize=4)]
    rows = [x for x in got if x and x["needed"]]
    pick = lambda x, w: min(x["ranking"], key=lambda r: sum(w.get(k, 0) * v for k, v in r["parts"].items()))["id"] if x["ranking"] else None  # noqa: E731
    policies = {k: (lambda x, k=k: k if k in x["solved"] else None) for k in ("chemical", "hall", "ion", "iodine", "differential_drag")}
    policies["adaptive (all weights equal)"] = lambda x: pick(x, lab.WEIGHTS)
    policies["adaptive (propellant weighted 10x)"] = lambda x: pick(x, {**lab.WEIGHTS, "propellant": 10})
    n, table = len(rows), {}
    for name, choose in policies.items():
        used = [(x, choose(x)) for x in rows]
        s = [x["solved"][c] for x, c in used if c]
        rate = len(s) / n
        half = 1.96 * math.sqrt(rate * (1 - rate) / n)
        table[name] = {"solved": len(s), "rate": round(rate, 3), "ci95": [round(rate - half, 3), round(rate + half, 3)], "median_propellant_g": round(float(np.median([q["g"] for q in s])), 3) if s else None,
                       "median_energy_wh": round(float(np.median([q["wh"] for q in s])), 1) if s else None, "chosen": {k: sum(c == k for _, c in used) for k in sorted({c for _, c in used if c})}}
    short = [x for x in rows if x["warning_h"] < 2]
    out = {"seed": a.seed, "drawn": a.runs, "refused": sum(x is None for x in got), "no_action_needed": sum(bool(x) and not x["needed"] for x in got), "encounters": n, "nothing_works": sum(not x["solved"] for x in rows),
           "nothing_works_under_2h": [sum(not x["solved"] for x in short), len(short)], "ranges": RANGES, "policies": table, "provenance": "hypothetical_simulation"}
    (ROOT / "docs" / "data" / "aegis_experiment.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
