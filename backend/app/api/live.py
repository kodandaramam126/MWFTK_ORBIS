"""Live-monitoring REST endpoints and the LLUVIA tool API (read-only tools open on the private network;
UI actions require the operator token in X-Operator-Token)."""

from fastapi import APIRouter, Header, HTTPException, Query, Request

from app.agent.tools import DECLARATIONS, ToolError, gemini_function_declarations, run_tool
from app.core.config import get_settings
from app.core.operator import OperatorDenied, guard

router = APIRouter(prefix="/api")


def _mon(request: Request):
    return request.app.state.live


@router.get("/live/status")
async def live_status(request: Request):
    return _mon(request).meta()


@router.get("/live/catalogue")
async def live_catalogue(request: Request, q: str = "", cls: str | None = None, limit: int = 50):
    m = _mon(request)
    limit = max(1, min(limit, 500))
    rows = m.search(q[:60], cls, limit + 1)
    return {"catalogue_version": m.version, "truncated": len(rows) > limit, "objects": rows[:limit]}


@router.get("/live/objects/{norad_id}")
async def live_object(norad_id: int, request: Request):
    m = _mon(request)
    e = m.entry(norad_id)
    if e is None:
        raise HTTPException(404, f"NORAD {norad_id} not in the live catalogue")
    m.compute()
    return {"entry": e, "estimate": m.estimate(norad_id), "elements": m.sets[m.index[norad_id]].raw}


@router.get("/live/uncertainty/{norad_id}")
async def live_uncertainty(norad_id: int, request: Request, hours: float = Query(0.0, ge=0, le=168)):
    """Where the object may be around its predicted position: an empirical estimate, not a covariance."""
    from app.live.uncertainty import region
    try:
        return region(_mon(request), norad_id, hours)
    except KeyError:
        raise HTTPException(404, f"NORAD {norad_id} not in the live catalogue")
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.get("/agent/tools")
async def agent_tools():
    from app.agent.tools import AGENT_NAME
    return {"agent": AGENT_NAME, "tools": DECLARATIONS, "gemini_function_declarations": gemini_function_declarations()}


@router.get("/agent/status")
async def agent_status(request: Request):
    return request.app.state.lluvia.status()


@router.post("/agent/chat")
async def agent_chat(body: dict, request: Request, x_device_token: str | None = Header(default=None)):
    """LLUVIA chat. Ground Station only: the paired Ground Station device token is required when Mission Link is on."""
    from app.agent.lluvia import LluviaUnavailable
    from app.websocket.mission import flush_events
    link = request.app.state.link
    if link.required:
        dev = link.device(x_device_token)
        if dev is None or dev.role != "ground_station":
            raise HTTPException(403, "LLUVIA is available to the paired Ground Station only")
    msgs = body.get("messages")
    if not isinstance(msgs, list):
        raise HTTPException(422, "'messages' must be a list")
    session = request.app.state.sessions.default
    try:
        out = await request.app.state.lluvia.chat(msgs, session, _mon(request), link=link)
    except LluviaUnavailable as exc:
        raise HTTPException(503, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    for kind, payload in out.pop("events"):
        await request.app.state.hub.broadcast(session, kind, payload)
    await flush_events(request.app.state.hub, session)
    return out


@router.post("/agent/tools/{name}")
async def agent_call(name: str, body: dict, request: Request, x_operator_token: str | None = Header(default=None)):
    from app.websocket.mission import flush_events
    decl = next((d for d in DECLARATIONS if d["name"] == name), None)
    if decl is None:
        raise HTTPException(404, f"unknown tool '{name}'")
    if decl["kind"] == "action":
        try:
            guard.check(x_operator_token, request.app.state.link._operator_token, request.client.host if request.client else "?")
        except OperatorDenied as exc:
            raise HTTPException(429 if exc.paused else 403, f"UI actions require the operator token (X-Operator-Token): {exc}")
    session = request.app.state.sessions.default
    try:
        result, events = run_tool(name, body.get("arguments", {}), session, _mon(request), link=request.app.state.link)
    except ToolError as exc:
        raise HTTPException(422, str(exc))
    for kind, payload in events:
        await request.app.state.hub.broadcast(session, kind, payload)
    await flush_events(request.app.state.hub, session)
    return result


@router.get("/live/fuel/{norad_id}")
async def live_fuel(norad_id: int, days: int = 365):
    """Manoeuvres and velocity change used so far, detected in the object's published orbit history (lower bound)."""
    from app.live.fuel import detect
    from app.live.spacetrack import SpaceTrackError, fetch_history
    days = max(30, min(days, 730))
    try:
        h = await fetch_history(norad_id, days)
    except SpaceTrackError as exc:
        raise HTTPException(503, str(exc))
    name = next((r.get("OBJECT_NAME") for r in reversed(h["rows"]) if r.get("OBJECT_NAME")), None)
    return {"norad_id": norad_id, "name": name, "window_days": days, "covers_days": h["covers_days"], "fetched_utc_epoch": h["fetched_utc_epoch"],
            "source": "Space-Track gp_history", "provenance": "estimate_from_public_orbit_history", **detect(h["rows"]),
            "caveats": ["Lower bound: burns smaller than element-set noise, burns that cancel and eccentricity-only burns are not seen.",
                        "Fuel needs the spacecraft mass and engine Isp, which are not published: they are your assumptions."]}


@router.get("/spacetrack/cdm")
async def spacetrack_cdm():
    """Current public CDMs from Space-Track (cached, at most one fetch every 8 hours). 503 when not configured."""
    from app.live.debris import analyse
    from app.live.spacetrack import SpaceTrackError, fetch_cdm_public, group_events
    try:
        d = await fetch_cdm_public()
    except SpaceTrackError as exc:
        raise HTTPException(503, str(exc))
    return {"provenance": "authorized_current_cdm", "source": "Space-Track.org cdm_public", "query_days": d["query_days"],
            "fetched_utc_epoch": d["fetched_utc_epoch"], "age_s": d["age_s"], "stale": d["stale"], "count": len(d["rows"]),
            "events": (ev := group_events(d["rows"])), "debris": analyse(ev), "cdms": d["rows"],
            "notes": {"min_rng": "MIN_RNG is shown exactly as published. Space-Track's public documentation does not state its unit, so VYOMA shows none and never calculates with it",
                      "pc": "PC as published by Space-Track (collision probability), not a VYOMA model output"}}
