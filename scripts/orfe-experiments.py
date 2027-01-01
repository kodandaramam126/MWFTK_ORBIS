"""What does each part of the response model change? Experiments E0 to E7 on fixed synthetic encounters.

Every planner gets the same encounter and proposes one burn by its own rules. Each proposal is then judged by the COMPLETE model.
The 18 encounters were fixed before any result was seen: hours to the encounter {3, 8, 24} x spacecraft {chemical, electric, almost
empty} x geometry {0.05 km at 60 deg, 0.30 km at 120 deg}. In half of them, an object is planted on the path of the E5 proposal, so
that the value of checking for new encounters can be measured against a known answer. (A first run planted the objects only in the close
geometry and let a response make an existing approach closer; both mistakes were corrected and everything was run again.) Writes docs/data/orfe_experiments.json.

    .venv/Scripts/python scripts/orfe-experiments.py
"""
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

import numpy as np  # noqa: E402

from app.response_feasibility import engine as E, scenarios as S  # noqa: E402
from app.response_feasibility.contracts import PROFILES, ExecutionError, Latency, Options, Policy  # noqa: E402
from app.response_feasibility.secondary import screen  # noqa: E402

OFF = Options(resources=False, finite_burn=False, covariance=False, execution=False, latency=False, secondary=False, sigma_check=False)
STEPS = [("E0", "Instant push, 2 km distance goal", {}), ("E1", "+ engine and propellant limits", {"resources": True}), ("E2", "+ finite burns", {"finite_burn": True}),
         ("E3", "+ uncertainty (probability goal)", {"covariance": True}), ("E4", "+ burn errors", {"execution": True}), ("E5", "+ delays", {"latency": True}),
         ("E6", "+ check for new encounters", {"secondary": True}), ("E7", "+ half and double uncertainty (complete)", {"sigma_check": True})]
GRID = {"n_times": 24, "n_sizes": 10}


def scenarios():
    k = 0
    for hours in (3.0, 8.0, 24.0):
        for craft in ("SYN-CHEM", "SYN-ELEC", "SYN-LOW"):
            for miss, crossing in ((0.05, 60.0), (0.30, 120.0)):
                yield k, hours, craft, miss, crossing
                k += 1


def pick(r):
    return next((c for c in r["candidates"] if c["candidate_id"] == r["suggested"]), None)


def judge(e, craft, c):
    """The complete model's opinion of one proposed burn."""
    pb = E.Problem(e, craft, Latency(), ExecutionError(), Policy(), Options())
    tb, dv, end = c["burn_start_s"], np.array(c["dv_rtn_m_s"]), 6 * 3600.0
    s = screen([E._path(pb, None, None, end), E._path(pb, tb, dv, end)], e.other_objects, tb, end, Policy().secondary_km)
    return E._candidates(pb, [("proposal", tb, dv)], s["approaches"][1:], s)[0]


def one(sc):
    k, hours, name, miss, crossing = sc
    craft, e, rows, o = PROFILES[name], S.synthetic(miss_km=miss, crossing_deg=crossing, hours_to_tca=hours, population=150, seed=100 + k), [], OFF
    opts = []
    for _, _, add in STEPS:
        o = replace(o, **add)
        opts.append(o)
    planted = False
    if (k // 2 + k) % 2 == 0:  # balanced over hours, spacecraft and geometry
        c = pick(E.assess(e, craft, options=opts[5], **GRID))
        if c:
            pb = E.Problem(e, craft, Latency(), ExecutionError(), Policy(), Options())
            S.plant(e, E._path(pb, c["burn_start_s"], np.array(c["dv_rtn_m_s"]), 6 * 3600.0), 3600.0, (0.1, 0.0, 0.0))
            planted = True
    for (eid, _, _), o in zip(STEPS, opts):
        r = E.assess(e, craft, options=o, **GRID)
        c = pick(r)
        full = judge(e, craft, c) if c else None
        rows.append({"experiment": eid, "outcome": r["outcome"], "tried": r["counts"]["tried"], "worked": r["counts"]["worked"], "failed_by": r["counts"]["failed_by"],
                     "listed": len(r["candidates"]), "robust": sum(x["status"] == "ROBUSTLY_FEASIBLE" for x in r["candidates"]), "nominal": sum(x["status"] == "NOMINALLY_FEASIBLE" for x in r["candidates"]),
                     "rejected_new_encounter": sum(any(n["check"] == "No new encounter" and n["passed"] is False for n in x["checks"]) for x in r["candidates"]),
                     "proposal": None if c is None else {q: c[q] for q in ("burn_start_s", "dv_m_s", "direction", "propellant_g", "miss_km", "pc")} | {"difference_m": c["independent"]["difference_m"]},
                     "last_burn_s": r["window"].get("last_burn_s"), "decision_by_s": r["window"].get("decision_by_s"), "runtime_s": r["search"]["runtime_s"],
                     "complete_model": None if full is None else {"status": full["status"], "fails": [x["check"] for x in full["checks"] if x["passed"] is False],
                                                                  "fraction": full["execution"]["fraction"] if full["execution"] else None}})
    return {"scenario": k, "hours": hours, "spacecraft": name, "miss_km": miss, "crossing_deg": crossing, "planted_object": planted, "pc_without_response": r["no_action"]["pc"], "results": rows}


if __name__ == "__main__":
    t = time.time()
    with ProcessPoolExecutor(6) as pool:
        out = list(pool.map(one, scenarios()))
    summary = []
    for i, (eid, text, _) in enumerate(STEPS):
        R = [s["results"][i] for s in out]
        P = [r for r in R if r["proposal"]]
        fails, late_only = {}, sum(r["complete_model"]["fails"] == ["Enough time"] for r in P)
        for r in P:
            for f in r["complete_model"]["fails"]:
                fails[f] = fails.get(f, 0) + 1
        med = lambda v: float(np.median(v)) if len(v) else None  # noqa: E731
        summary.append({"experiment": eid, "model": text, "encounters": len(R), "proposals": len(P), "robust_in_complete_model": sum(r["complete_model"]["status"] == "ROBUSTLY_FEASIBLE" for r in P),
                        "nominal_in_complete_model": sum(r["complete_model"]["status"] == "NOMINALLY_FEASIBLE" for r in P), "rejected_by_complete_model": sum(r["complete_model"]["status"] == "NOT_FEASIBLE" for r in P),
                        "rejected_because": fails, "rejected_only_for_time": late_only, "proposals_where_probability_asks_for_none": sum(bool(s["results"][i]["proposal"]) and s["results"][-1]["outcome"] == "NO_RESPONSE_NEEDED" for s in out),
                        "encounters_with_no_working_burn": sum(r["outcome"] == "NO_FEASIBLE_RESPONSE" for r in R), "proposals_hitting_the_planted_object": sum(bool(r["proposal"]) and "No new encounter" in r["complete_model"]["fails"] for r in R), "share_of_grid_that_worked": float(np.mean([r["worked"] / r["tried"] for r in R])), "median_dv_m_s": med([r["proposal"]["dv_m_s"] for r in P]),
                        "median_propellant_g": med([r["proposal"]["propellant_g"] for r in P if r["proposal"]["propellant_g"] is not None]), "median_decision_h_before": med([-r["decision_by_s"] / 3600 for r in R if r["decision_by_s"]]),
                        "median_runtime_s": med([r["runtime_s"] for r in R]), "largest_numerical_difference_m": max((r["proposal"]["difference_m"] for r in P), default=None)})
        q = summary[-1]
        print(eid, text, "| proposals", q["proposals"], "| robust", q["robust_in_complete_model"], "nominal", q["nominal_in_complete_model"], "rejected", q["rejected_by_complete_model"], fails, "only time", late_only, "| not needed", q["proposals_where_probability_asks_for_none"], "| none works", q["encounters_with_no_working_burn"],
              "| worked %.2f" % q["share_of_grid_that_worked"], "| dv", q["median_dv_m_s"], "| decide", q["median_decision_h_before"], "h | run", q["median_runtime_s"])
    (ROOT / "docs" / "data" / "orfe_experiments.json").write_text(json.dumps({"model_version": E.MODEL_VERSION, "grid": GRID, "summary": summary, "scenarios": out,
        "note": "Synthetic encounters only. Measures what the model parts change, not performance on real spacecraft."}, indent=1, default=float), encoding="utf-8", newline="\n")
    print(f"{time.time() - t:.0f} s")
