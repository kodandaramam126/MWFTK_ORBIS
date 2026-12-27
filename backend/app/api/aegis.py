"""AEGIS laboratory endpoints (Phase 12). Stateless experiments on hypothetical spacecraft: nothing here reads or changes the
live mission, and there is nothing that could be sent to a real spacecraft."""
import json
import threading
from collections import OrderedDict

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.aegis import lab
from app.aegis.catalogue import LIMITS, OTHERS, SCENARIOS, SOURCES, THRUSTERS, TRACKABLE_M
from app.core.config import get_settings

router = APIRouter(prefix="/api/aegis", tags=["aegis"])
_lock = threading.Lock()  # one experiment at a time; measured: the live mission keeps its 10 Hz beside it (docs/PHASE_12_AEGIS_LABORATORY.md)
_cache: OrderedDict[str, dict] = OrderedDict()


class Experiment(BaseModel):
    scenario: str = "A"
    params: dict = Field(default_factory=dict)
    weights: dict[str, float] = Field(default_factory=dict)


def _enabled() -> None:
    if not get_settings().features["aegis_lab"]:
        raise HTTPException(404, "feature 'aegis_lab' is disabled")


def resolve(exp: Experiment) -> dict:
    """Scenario values with the requested changes, each checked."""
    if exp.scenario not in SCENARIOS:
        raise HTTPException(404, f"unknown scenario '{exp.scenario}'")
    p = dict(SCENARIOS[exp.scenario]["params"])
    for k, v in exp.params.items():
        if k not in p:
            raise HTTPException(422, f"unknown parameter '{k}'")
        if k in LIMITS:
            lo, hi = LIMITS[k]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
                raise HTTPException(422, f"{k} must be between {lo} and {hi}")
            v = float(v)
        elif k == "thrusters":
            if not isinstance(v, list) or not all(isinstance(x, str) and x in THRUSTERS for x in v):
                raise HTTPException(422, f"thrusters must be chosen from {', '.join(THRUSTERS)}")
            v = [x for x in THRUSTERS if x in v]
        elif k in ("long_eclipse", "abep"):
            if not isinstance(v, bool):
                raise HTTPException(422, f"{k} must be true or false")
        else:  # three RTN values in metres
            if not isinstance(v, list) or len(v) != 3 or not all(isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) <= 20000 for x in v):
                raise HTTPException(422, f"{k} must be three numbers of at most 20000 m")
            if k.startswith("sigma") and min(v) < 1:
                raise HTTPException(422, f"{k} must be at least 1 m")
            v = [float(x) for x in v]
        p[k] = v
    if not p["area_min_m2"] <= p["area_nominal_m2"] <= p["area_max_m2"]:
        raise HTTPException(422, "areas must satisfy minimum <= normal <= maximum")
    return p


@router.get("/config")
async def config():
    _enabled()
    return {"scenarios": list(SCENARIOS.values()), "limits": LIMITS, "thrusters": THRUSTERS, "others": OTHERS, "sources": SOURCES, "weights": lab.WEIGHTS, "trackable_m": TRACKABLE_M}


@router.post("/run")
def run(exp: Experiment):  # sync: runs in the thread pool
    _enabled()
    p = resolve(exp)
    unknown = set(exp.weights) - set(lab.WEIGHTS)
    if unknown or any(not 0 <= w <= 10 for w in exp.weights.values()):
        raise HTTPException(422, "weights are 0-10 for: " + ", ".join(lab.WEIGHTS))
    w = {**lab.WEIGHTS, **exp.weights}
    key = json.dumps([p, w], sort_keys=True)
    with _lock:
        if key not in _cache:
            try:
                _cache[key] = lab.run(p, w)
            except (ArithmeticError, ValueError) as exc:
                raise HTTPException(422, f"This experiment cannot be simulated: {exc}")
            while len(_cache) > 32:
                _cache.popitem(last=False)
        out = {"scenario": exp.scenario, **_cache[key]}
        lab.LAST = out
        return out
