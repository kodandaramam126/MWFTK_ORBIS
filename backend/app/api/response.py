"""Response feasibility (ORFE) REST endpoints. Reading and studying is open on the private network; recording an operator review
needs the operator token. Nothing here schedules a burn, changes live data or contacts a spacecraft."""
import asyncio

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from app.core.operator import OperatorDenied, guard
from app.response_feasibility import service as S
from app.response_feasibility.contracts import PROFILES, ExecutionError, Latency, Policy
from app.response_feasibility.scenarios import LIMITS

router = APIRouter(prefix="/api/response-feasibility", tags=["response-feasibility"])
MAX_RUNNING = 2  # each assessment keeps one processor core busy for several seconds


class AssessRequest(BaseModel):
    source: dict
    spacecraft: dict | str | None = None
    latency: dict | None = None
    execution: dict | None = None
    policy: dict | None = None
    manual: dict | None = None
    wait: dict | None = None


class ReviewRequest(BaseModel):
    decision: str
    candidate_id: str | None = None
    note: str = Field("", max_length=500)


def _get(request: Request, aid: str) -> dict:
    try:
        return request.app.state.responses.get(aid)
    except KeyError:
        raise HTTPException(404, f"unknown assessment '{aid}' (only the newest {S.MAX_KEPT} are kept)")


@router.get("/options")
async def options():
    from dataclasses import asdict
    return {"spacecraft": [{**asdict(p), "usable_propellant_kg": p.usable_propellant_kg} for p in PROFILES.values()], "latency": asdict(Latency()), "execution": asdict(ExecutionError()),
            "policy": Policy().to_dict(), "scenario_limits": LIMITS}


@router.get("")
async def list_(request: Request):
    return {"assessments": request.app.state.responses.list()}


@router.post("/assess")
async def assess(body: AssessRequest, request: Request):
    st = request.app.state
    if st.responses_running >= MAX_RUNNING:
        raise HTTPException(429, "two assessments are already running; try again in a few seconds")
    st.responses_running += 1
    try:
        res = await asyncio.to_thread(S.run, body.model_dump(), st.live)
    except S.BadRequest as exc:
        raise HTTPException(422, str(exc))
    finally:
        st.responses_running -= 1
    out = st.responses.add(res)
    st.sessions.default.log("RESPONSE_ASSESSED", f"{out['assessment_id']}: {out['encounter']['primary']['name']} and {out['encounter']['secondary']['name']}: {out['outcome'].replace('_', ' ').lower()}"
                            f" ({out['encounter']['provenance'].replace('_', ' ')})", assessment_id=out["assessment_id"])
    from app.websocket.mission import flush_events
    await flush_events(st.hub, st.sessions.default)
    return out


@router.get("/{aid}")
async def one(aid: str, request: Request):
    return _get(request, aid)


@router.get("/{aid}/envelope")
async def envelope(aid: str, request: Request):
    d = _get(request, aid)
    return {k: d[k] for k in ("assessment_id", "goal", "envelope", "window", "counts", "force_model")}


@router.get("/{aid}/candidate/{cid}")
async def candidate(aid: str, cid: str, request: Request):
    c = next((c for c in _get(request, aid)["candidates"] if c["candidate_id"] == cid), None)
    if c is None:
        raise HTTPException(404, f"unknown response '{cid}'")
    return c


@router.get("/{aid}/report", response_class=PlainTextResponse)
async def report(aid: str, request: Request):
    return PlainTextResponse(S.report(_get(request, aid)), media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{aid}.md"'})


@router.post("/{aid}/review")
async def review(aid: str, body: ReviewRequest, request: Request, x_operator_token: str | None = Header(default=None)):
    try:
        guard.check(x_operator_token, request.app.state.link._operator_token, request.client.host if request.client else "?")
    except OperatorDenied as exc:
        raise HTTPException(429 if exc.paused else 403, str(exc))
    _get(request, aid)
    try:
        r = request.app.state.responses.review(aid, body.candidate_id, body.decision, body.note)
    except S.BadRequest as exc:
        raise HTTPException(422, str(exc))
    session = request.app.state.sessions.default
    session.log("RESPONSE_REVIEWED", f"{aid}: operator recorded '{r['decision'].replace('_', ' ').lower()}'{' for ' + r['candidate_id'] if r['candidate_id'] else ''}. No spacecraft is commanded.", assessment_id=aid)
    from app.websocket.mission import flush_events
    await flush_events(request.app.state.hub, session)
    return r
