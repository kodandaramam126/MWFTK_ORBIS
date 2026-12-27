"""AEGIS laboratory endpoints (Phase 12). Stateless experiments on hypothetical spacecraft: nothing here reads or changes the
live mission, and there is nothing that could be sent to a real spacecraft."""
import json
import threading
from collections import OrderedDict

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.aegis import debris, decision, lab, launch, manta, sling, spacecraft, veil
from app.aegis.catalogue import LIMITS, OTHERS, SCENARIOS, SOURCES, THRUSTERS, TRACKABLE_M
from app.core.config import REPO_ROOT, get_settings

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
    return {"scenarios": list(SCENARIOS.values()), "limits": LIMITS, "thrusters": THRUSTERS, "others": OTHERS, "sources": SOURCES, "weights": lab.WEIGHTS, "trackable_m": TRACKABLE_M, "craft": spacecraft.lab_params()}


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


def _study(name: str, p: dict, work) -> dict:
    """Run one of the deterministic studies below, or return its cached result."""
    _enabled()
    key = name + json.dumps(p, sort_keys=True)
    with _lock:
        if key not in _cache:
            try:
                _cache[key] = lab.plain(work(p))
            except (ArithmeticError, ValueError) as exc:
                raise HTTPException(422, f"This experiment cannot be simulated: {exc}")
            while len(_cache) > 32:
                _cache.popitem(last=False)
        return _cache[key]


class Recovery(Experiment):
    strategy: Literal["chemical", "hall", "ion", "iodine"] = "hall"


@router.post("/recover")
def recover(exp: Recovery):
    _enabled()
    p = resolve(exp)
    return _study("recover" + exp.strategy, p, lambda q: lab.recover(q, exp.strategy))


class Watch(BaseModel):
    """Shared by the two decision studies."""
    crossing_angle_deg: float = Field(90, ge=10, le=170)
    tracking: float = Field(0.5, ge=0.05, le=2)
    hard_body_m: float = Field(5, ge=0.5, le=30)
    threshold: float = Field(1e-4, ge=1e-7, le=1e-2)
    last_h: float = Field(6, ge=3, le=24)
    interruption_mm_s: float = Field(5, ge=0, le=100)
    seed: int = Field(1, ge=0, le=99999)


class TimingStudy(Watch):
    estimate_m: tuple[float, float] = (50, 300)


class LifetimeStudy(Watch):
    alerts_per_year: float = Field(200, ge=1, le=20000)
    altitude_km: float = Field(550, ge=300, le=1200)
    mass_kg: float = Field(250, ge=50, le=1000)
    propellant_kg: float = Field(5, ge=0.1, le=40)
    area_nominal_m2: float = Field(4, ge=0.05, le=40)
    density_factor: float = Field(1, ge=0.2, le=5)
    disposal_perigee_km: float = Field(300, ge=100, le=500)
    engine: Literal["chemical", "hall", "ion", "iodine"] = "hall"


class Breakup(BaseModel):
    kind: Literal["collision", "explosion"] = "collision"
    target_kg: float = Field(900, ge=1, le=9000)
    projectile_kg: float = Field(5, ge=0.001, le=9000)
    speed_km_s: float = Field(10, ge=1, le=15)
    min_size_m: float = Field(0.1, ge=0.05, le=0.3)
    rocket_body: bool = False
    altitude_km: float = Field(790, ge=250, le=1500)
    inclination_deg: float = Field(74, ge=0, le=180)
    years: float = Field(10, ge=0.1, le=50)
    density_factor: float = Field(1, ge=0.2, le=5)
    watch_km: float = Field(550, ge=200, le=1500)
    seed: int = Field(1, ge=0, le=99999)


class Reentry(BaseModel):
    altitude_km: float = Field(400, ge=150, le=1000)
    area_to_mass: float = Field(0.02, ge=0.001, le=2)
    density_factor: float = Field(1, ge=0.2, le=5)


class Cascade(BaseModel):
    altitude_km: float = Field(900, ge=500, le=1400)
    thickness_km: float = Field(200, ge=50, le=400)
    objects: float = Field(1500, ge=10, le=20000)
    fragments: float = Field(3000, ge=0, le=100000)
    mass_kg: float = Field(1000, ge=50, le=9000)
    area_m2: float = Field(8, ge=0.1, le=60)
    launches: float = Field(30, ge=0, le=2000)
    removed: float = Field(10, ge=0, le=200)
    years: float = Field(200, ge=20, le=500)
    density_factor: float = Field(1, ge=0.2, le=5)


class Veil(BaseModel):
    case: Literal["pair", "iras", "cosmos"] = "pair"
    xenon_kg: float = Field(1.5, ge=0.25, le=3.5)
    distance_m: float = Field(200, ge=100, le=600)
    angle_deg: float = Field(90, ge=30, le=170)
    hours: float = Field(24, ge=2, le=72)
    sigma_m: float = Field(15, ge=2, le=80)


class Dodge(BaseModel):
    minutes: float = Field(40, ge=0.25, le=1440)
    azimuth_deg: float = Field(45, ge=0, le=90)
    miss_up_m: float = Field(10, ge=-500, le=500)
    miss_side_m: float = Field(40, ge=-2000, le=2000)
    sigma_up_m: float = Field(0, ge=0, le=2000)  # 0: the typical value of real warnings
    sigma_side_m: float = Field(0, ge=0, le=50000)
    debris_m: float = Field(0.5, ge=0.01, le=10)
    altitude_km: float = Field(550, ge=250, le=1200)
    target: float = Field(1e-6, ge=1e-7, le=1e-4)
    second: bool = False
    second_up_m: float = Field(150, ge=-600, le=600)


class Wind(BaseModel):
    pitch_deg: float = Field(0, ge=-90, le=90)
    wing_deg: float = Field(0, ge=0, le=90)
    altitude_km: float = Field(400, ge=180, le=700)
    solar: float = Field(1, ge=0.2, le=5)


@router.post("/timing")
def timing(p: TimingStudy):
    return _study("timing", p.model_dump(), decision.timing)


@router.post("/lifetime")
def lifetime(p: LifetimeStudy):
    if p.propellant_kg >= 0.9 * p.mass_kg:
        raise HTTPException(422, "the propellant cannot be almost all of the spacecraft")
    return _study("lifetime", p.model_dump(), decision.lifetime)


@router.post("/breakup")
def breakup(p: Breakup):
    return _study("breakup", p.model_dump(), debris.breakup)


@router.post("/reentry")
def reentry(p: Reentry):
    return _study("reentry", p.model_dump(), lambda q: {"provenance": "hypothetical_simulation", "params": q, **debris.reentry(q["altitude_km"], q["area_to_mass"], q["density_factor"])})


@router.post("/cascade")
def cascade(p: Cascade):
    return _study("cascade", p.model_dump(), debris.cascade)


@router.post("/veil")
def the_veil(p: Veil):
    """AEGIS-01 blows xenon across the path of a dead object, so that it misses another dead object."""
    return _study("veil", p.model_dump(), veil.study)


@router.get("/manta")
def the_manta():
    """AEGIS-02: the flat satellite that dodges late, straight up or down."""
    return _study("manta", {}, lambda _: manta.describe())


@router.post("/dodge")
def dodge(p: Dodge):
    """Fourteen million possible futures of one encounter, and the smallest jump that is safe in nearly all of them."""
    return _study("dodge", p.model_dump(), lambda q: {"provenance": "hypothetical_simulation", "params": q, **manta.futures(q)})


@router.post("/wind")
def the_wind(p: Wind):
    q = p.model_dump()
    return _study("wind", q, lambda _: {"provenance": "hypothetical_simulation", "params": q, **manta.wind(q["pitch_deg"], q["wing_deg"], q["altitude_km"], q["solar"])})


@router.get("/spacecraft")
async def the_spacecraft():
    """AEGIS-01: parts, sizing and budgets of the proposed design."""
    _enabled()
    return spacecraft.describe()


@router.get("/launch")
def the_launch():
    return _study("launch", {}, lambda _: launch.study())


@router.get("/sling")
def the_sling():
    """A sling launch from the first turn of the arm to orbit, carrying xenon canisters."""
    return _study("sling", {}, lambda _: sling.study())


@router.get("/proof")
def proof():
    """The latest physics audit (scripts/physics-audit.py): every key number against an independent one, and the known gaps."""
    _enabled()
    path = REPO_ROOT / "docs" / "data" / "physics_audit.json"
    if not path.exists():
        raise HTTPException(503, "the audit has not been run: python scripts/physics-audit.py")
    return json.loads(path.read_text(encoding="utf-8"))
