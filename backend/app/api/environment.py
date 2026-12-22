"""Phase 11 environment endpoints. Read-only: they derive values from the session and never change it."""
from fastapi import APIRouter, HTTPException, Query, Request

from app.core.config import get_settings
from app.environment import service

router = APIRouter(prefix="/api/environment", tags=["environment"])


def _require(flag: str) -> None:
    if not get_settings().features[flag]:
        raise HTTPException(404, f"feature '{flag}' is disabled")


@router.get("/config")
async def config():
    return {"features": get_settings().features}


@router.get("/state")
async def state(request: Request):
    _require("extended_solar_system")
    try:
        jd, clock = service.session_jd(request.app.state.sessions.default)
        return {"clock": clock, **service.astronomy(jd)}
    except service.Unavailable as exc:
        raise HTTPException(503, str(exc))


@router.get("/orbits")
async def orbits(request: Request):
    _require("extended_solar_system")
    try:
        jd, _ = service.session_jd(request.app.state.sessions.default)
        return {"unit": "au", "orbits": service.orbits(jd), "moon_path_km": service.moon_path_km(jd), "model": service.MODELS["planets"]}
    except service.Unavailable as exc:
        raise HTTPException(503, str(exc))


@router.get("/illumination/{object_id}")
def illumination(object_id: str, request: Request, hours: float = Query(6.0, gt=0, le=24)):  # sync: runs in the thread pool
    _require("eclipse_visualization")
    s = request.app.state.sessions.default
    try:
        if s.operating_mode == "live_monitoring":
            return service.live_illumination(request.app.state.live, int(object_id), hours)
        return service.practice_illumination(s, object_id, hours)
    except (KeyError, ValueError):
        raise HTTPException(404, f"object '{object_id[:40]}' is not available")
    except service.Unavailable as exc:
        raise HTTPException(503, str(exc))
