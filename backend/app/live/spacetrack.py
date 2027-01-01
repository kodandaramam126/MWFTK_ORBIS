"""Space-Track.org client: read-only, one retrieval policy per data product, a cache that survives restarts.

  * Login: POST /ajaxauth/login -> session cookie; credentials come only from .env (SPACETRACK_IDENTITY /
    SPACETRACK_PASSWORD) and are never logged or sent to the browser.
  * Retrieval guidance (https://www.space-track.org/documentation, read 2027-01-01):
        conjunctions, all constellations   3 per day, once every 8 hours
        conjunctions, one event            once per hour
        GP (current elements)              once per hour
        GP_HISTORY                         once per lifetime: keep what was downloaded
        SATCAT                             once per day
    and, over everything, fewer than 30 requests a minute and 300 an hour (refused requests count too).
  * A failed or refused attempt also starts a waiting time, so nothing is retried in a loop. Space-Track reports
    an exceeded limit as HTTP 200 with an "error" field, and some refusals as HTTP 429 with Retry-After.
These are CURRENT public CDMs (provenance "authorized_current_cdm"), kept separate from the historical ESA Kelvins
events the models were trained on; their field set differs, so they are displayed, never fed to the Kelvins models.
"""
from __future__ import annotations

import json
import time
from collections import deque
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

from app.core.config import REPO_ROOT, get_settings
from app.core.logging import get_logger

log = get_logger("spacetrack")
BASE = "https://www.space-track.org"
FOLDER = REPO_ROOT / "data" / "raw" / "spacetrack"
CACHE = FOLDER / "cdm_public.json"
GP_CACHE = FOLDER / "gp_debris_watch.json"
HISTORY_DIR = FOLDER / "history"

# Seconds between network fetches of one product (None: never fetched again once stored).
MIN_INTERVAL_S: dict[str, float | None] = {"cdm_all": 8 * 3600.0, "cdm_event": 3600.0, "gp": 3600.0, "gp_history": None, "satcat": 86400.0}
FAILURE_WAIT_S = 900.0  # our own choice: the shortest wait after any failed attempt
PER_MINUTE, PER_HOUR = 25, 250  # kept below Space-Track's 30 and 300


class SpaceTrackError(RuntimeError):
    pass


class _Throttle:
    """Every request of this process, all products together."""

    def __init__(self) -> None:
        self.sent: deque[float] = deque()

    def take(self, n: int) -> None:
        now = time.time()
        while self.sent and now - self.sent[0] > 3600:
            self.sent.popleft()
        if len(self.sent) + n > PER_HOUR or sum(now - t < 60 for t in self.sent) + n > PER_MINUTE:
            raise SpaceTrackError("waiting: VYOMA's own request limit for Space-Track is reached")
        self.sent.extend([now] * n)


throttle = _Throttle()


def _read_cache(path: Path = CACHE) -> dict | None:
    if path.exists():
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else None
        except ValueError:
            return None
    return None


def _write(path: Path, d: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    tmp.replace(path)  # a crash can never leave half a cache


def _wait_file(path: Path) -> Path:
    return path.with_suffix(".wait.json")


def _check_wait(path: Path) -> None:
    w = _read_cache(_wait_file(path))
    left = (w or {}).get("until", 0) - time.time()
    if left > 0:
        raise SpaceTrackError(f"waiting {left / 60:.0f} min before asking Space-Track again (last attempt: {w.get('why', 'failed')})")


def retry_after_s(value: str | None) -> float:
    """Retry-After as seconds; the header holds either a number of seconds or an HTTP date."""
    if not value:
        return 0.0
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
        except (TypeError, ValueError):
            return 0.0


async def _query(path: str, cache: Path) -> list[dict]:
    """One query with login and logout. Any failure is remembered on disk, so the next call waits."""
    st = get_settings()
    _check_wait(cache)
    throttle.take(3)
    wait, why = 0.0, ""
    try:
        async with httpx.AsyncClient(base_url=BASE, timeout=160, headers={"User-Agent": "orbis-research-client"}) as c:
            r = await c.post("/ajaxauth/login", data={"identity": st.spacetrack_identity, "password": st.spacetrack_password})
            if r.status_code == 200 and "Failed" in r.text:
                why = "login failed (check the credentials in .env)"
            else:
                if r.status_code == 200:
                    r = await c.get(path)
                if r.status_code != 200:
                    wait, why = retry_after_s(r.headers.get("Retry-After")), f"HTTP {r.status_code}"
                else:
                    rows = r.json()
                    await c.get("/ajaxauth/logout")
                    if isinstance(rows, list) and not (rows and isinstance(rows[0], dict) and "error" in rows[0]):
                        _wait_file(cache).unlink(missing_ok=True)
                        return [x for x in rows if isinstance(x, dict)]
                    why = "the provider answered with an error message"
    except (httpx.HTTPError, ValueError) as exc:
        why = type(exc).__name__
    _write(_wait_file(cache), {"until": time.time() + max(wait, FAILURE_WAIT_S), "why": why})
    raise SpaceTrackError(f"Space-Track: {why}")


def _age(d: dict) -> float:
    return time.time() - d["fetched_utc_epoch"]


async def fetch_cdm_public(path: Path = CACHE) -> dict:
    """Return {"fetched_utc_epoch", "query_days", "rows", "stale", "age_s"}; network at most once every 8 hours."""
    st = get_settings()
    cached = _read_cache(path)
    if cached and _age(cached) < MIN_INTERVAL_S["cdm_all"]:
        return {**cached, "stale": False, "age_s": _age(cached)}
    if not st.spacetrack_configured:
        raise SpaceTrackError("Space-Track is not configured: set SPACETRACK_IDENTITY and SPACETRACK_PASSWORD in .env")
    try:
        rows = await _query(f"/basicspacedata/query/class/cdm_public/CREATED/%3Enow-{int(st.spacetrack_cdm_days)}/orderby/CREATED%20desc/format/json", path)
    except SpaceTrackError as exc:
        if cached:
            log.warning("%s; serving the stored copy", exc)
            return {**cached, "stale": True, "age_s": _age(cached)}
        raise
    out = {"fetched_utc_epoch": time.time(), "query_days": st.spacetrack_cdm_days, "rows": rows}
    _write(path, out)
    log.info("Space-Track cdm_public: %d CDMs cached", len(rows))
    return {**out, "stale": False, "age_s": 0.0}


async def fetch_gp(norad_ids: list[int], path: Path = GP_CACHE) -> list[dict]:
    """Current published element sets (class gp, OMM JSON) for the given objects, one query an hour at most.
    A changed list of objects does not start a new query inside that hour: the stored sets are served until then.
    NORAD_CAT_ID is returned as an int so the records parse exactly like CelesTrak OMM JSON."""
    ids = sorted({int(i) for i in norad_ids})[:500]
    cached = _read_cache(path)
    keep = [r for r in (cached or {}).get("rows", []) if r.get("NORAD_CAT_ID") in set(ids)]
    if not ids or not get_settings().spacetrack_configured or (cached and _age(cached) < MIN_INTERVAL_S["gp"]):
        return keep
    try:
        rows = await _query(f"/basicspacedata/query/class/gp/NORAD_CAT_ID/{','.join(map(str, ids))}/format/json", path)
    except SpaceTrackError as exc:
        log.warning("gp: %s", exc)
        return keep
    rows = [{**x, "NORAD_CAT_ID": int(x["NORAD_CAT_ID"])} for x in rows if str(x.get("NORAD_CAT_ID", "")).isdigit()]
    _write(path, {"fetched_utc_epoch": time.time(), "ids": ids, "rows": rows})
    return rows


HISTORY_FIELDS = ("EPOCH", "MEAN_MOTION", "INCLINATION", "ECCENTRICITY", "OBJECT_NAME")


HISTORY_DAYS = 730  # always asked for at once, so that a longer window never needs a second query


def _stored_history(folder: Path, norad_id: int) -> dict | None:
    """The one record of an object. Older files named <id>_<days>.json are merged into it."""
    one = _read_cache(folder / f"{norad_id}.json")
    old = [d for p in folder.glob(f"{norad_id}_*.json") if p.stem.split("_")[-1].isdigit() and (d := _read_cache(p))]
    if not old:
        return one
    parts = ([one] if one else []) + old
    rows = {str(r.get("EPOCH")): r for d in parts for r in d["rows"]}
    first = min(d["fetched_utc_epoch"] - d["days"] * 86400 for d in parts)
    newest = max(d["fetched_utc_epoch"] for d in parts)
    return {"fetched_utc_epoch": newest, "norad_id": norad_id, "days": int((newest - first) // 86400), "rows": [rows[k] for k in sorted(rows)]}


async def fetch_history(norad_id: int, days: int = 365, folder: Path = HISTORY_DIR, gp_path: Path = GP_CACHE) -> dict:
    """Element sets Space-Track published for one object over the last `days` (class gp_history), from ONE stored record.
    Space-Track allows one such query per object and lifetime: the longest window is asked for once and kept for good. Newer
    element sets are added from VYOMA's stored GP copy. `covers_days` says how far back the stored record really reaches."""
    norad_id, path = int(norad_id), folder / f"{int(norad_id)}.json"
    d = _stored_history(folder, norad_id)
    if d is None:
        if not get_settings().spacetrack_configured:
            raise SpaceTrackError("Space-Track is not configured (SPACETRACK_IDENTITY / SPACETRACK_PASSWORD in .env)")
        rows = await _query(f"/basicspacedata/query/class/gp_history/NORAD_CAT_ID/{norad_id}/EPOCH/%3Enow-{HISTORY_DAYS}/orderby/EPOCH%20asc/format/json", path)
        d = {"fetched_utc_epoch": time.time(), "norad_id": norad_id, "days": HISTORY_DAYS, "rows": [{k: x.get(k) for k in HISTORY_FIELDS} for x in rows]}
        _write(path, d)
    last = max((str(r.get("EPOCH", "")) for r in d["rows"]), default="")
    newer = [{k: r.get(k) for k in HISTORY_FIELDS} for r in (_read_cache(gp_path) or {}).get("rows", [])
             if r.get("NORAD_CAT_ID") == norad_id and str(r.get("EPOCH", "")) > last]
    if newer:
        d = {**d, "rows": d["rows"] + sorted(newer, key=lambda r: str(r["EPOCH"]))}
    if newer or not path.exists():
        _write(path, d)
    since = datetime.fromtimestamp(time.time() - days * 86400, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    return {**d, "days": int(days), "covers_days": min(int(days), int((time.time() - d["fetched_utc_epoch"]) // 86400) + d["days"]),
            "rows": [r for r in d["rows"] if str(r.get("EPOCH", "")) >= since]}


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


MIRROR_WINDOW_S = 600


SAME_EVENT_S = 60.0  # our choice: updates of one encounter move its TCA by seconds, its next meeting is half an orbit away


def parse_utc(t) -> datetime | None:
    """A provider time as an aware UTC datetime, or None when it cannot be read. Space-Track delivers every time in UTC
    without an offset; a time that does carry an offset is converted, never cut off."""
    try:
        d = datetime.fromisoformat(str(t).strip().replace(" ", "T"))
    except ValueError:
        return None
    return (d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d).astimezone(timezone.utc)


def _secs(t: str) -> float | None:
    d = parse_utc(t)
    return d.timestamp() if d else None


def time_state(t, now: datetime | None = None) -> str:
    """UPCOMING | PAST | UNKNOWN. A time that cannot be read is UNKNOWN, never upcoming."""
    d = parse_utc(t)
    return "UNKNOWN" if d is None else "UPCOMING" if d > (now or datetime.now(timezone.utc)) else "PAST"


def group_events(rows: list[dict]) -> list[dict]:
    """Group public CDMs into conjunction events: same catalogue numbers (either order) and a TCA within SAME_EVENT_S of
    the event's previous one. Names are never used: they are descriptions, not identifiers. Space-Track publishes each
    conjunction from both objects' side and updates it over time. The two mirrored copies of one update carry the same Pc
    and range but CREATED times up to about a minute apart, so a copy with the same Pc and range within MIRROR_WINDOW_S
    of the previous kept update is dropped. Events are sorted by latest Pc (highest first)."""
    ev: list[dict] = []
    by_pair: dict[tuple, list[dict]] = {}
    for r in sorted(rows, key=lambda r: (_secs(r.get("TCA")) is None, _secs(r.get("TCA")) or 0.0)):
        a, b = sorted([(str(r.get("SAT_1_ID")), r.get("SAT_1_NAME"), r.get("SAT1_OBJECT_TYPE")),
                       (str(r.get("SAT_2_ID")), r.get("SAT_2_NAME"), r.get("SAT2_OBJECT_TYPE"))], key=lambda o: o[0])
        t, known = _secs(r.get("TCA")), by_pair.setdefault((a[0], b[0]), [])
        e = next((x for x in reversed(known) if (x["_t"] is None and t is None and x["tca"] == str(r.get("TCA", "")))
                  or (x["_t"] is not None and t is not None and abs(t - x["_t"]) <= SAME_EVENT_S)), None)
        if e is None:
            e = {"object_a": {"norad_id": a[0], "name": a[1], "type": a[2]}, "object_b": {"norad_id": b[0], "name": b[1], "type": b[2]},
                 "tca": str(r.get("TCA", "")), "updates": {}, "_t": t}
            known.append(e)
            ev.append(e)
        # two updates written in the same second with different content are both kept
        e["updates"][(str(r.get("CREATED", ""))[:19], r.get("PC"), r.get("MIN_RNG"))] = {
            "created": str(r.get("CREATED", "")), "tca": str(r.get("TCA", "")), "pc": _num(r.get("PC")), "min_rng": _num(r.get("MIN_RNG")),
            "emergency_reportable": r.get("EMERGENCY_REPORTABLE") == "Y"}
    out = []
    for e in ev:
        e.pop("_t")
        hist = []
        for u in sorted(e.pop("updates").values(), key=lambda u: u["created"]):
            p = hist[-1] if hist else None
            if p and (p["pc"], p["min_rng"]) == (u["pc"], u["min_rng"]) and None not in (
                    _secs(u["created"]), _secs(p["created"])) and _secs(u["created"]) - _secs(p["created"]) <= MIRROR_WINDOW_S:
                continue  # mirrored copy of the same update
            hist.append(u)
        last = hist[-1]
        out.append({**e, "event_id": f"{e['object_a']['norad_id']}-{e['object_b']['norad_id']}-{last['tca'][:16]}", "tca": last["tca"],
                    "time_state": time_state(last["tca"]), "min_rng_unit": None, "n_updates": len(hist), "latest_pc": last["pc"], "latest_min_rng": last["min_rng"],
                    "max_pc": max((u["pc"] for u in hist if u["pc"] is not None), default=None),
                    "involves_debris": "DEBRIS" in (e["object_a"]["type"], e["object_b"]["type"]), "history": hist})
    return sorted(out, key=lambda e: -(e["latest_pc"] or 0))
