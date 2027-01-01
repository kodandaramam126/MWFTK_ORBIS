"""Builds encounters from their sources, runs assessments off the event loop, and keeps each result unchanged.

Three sources, never mixed: a synthetic study, a Conjunction Data Message, or a pair from the public catalogue (SGP4, no covariance).
A stored assessment is a frozen JSON text with its SHA-256: a later catalogue update cannot change what an old result says.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
import uuid
from collections import OrderedDict
from datetime import datetime, timedelta, timezone

import numpy as np

from app.conjunction.cdm import CdmError, parse_cdm
from app.live.elements import jd_of
from app.orbital_physics.frames import to_j2000
from app.orbital_physics.sgp4_prop import precession_mod_to_j2000
from app.response_feasibility import scenarios
from app.response_feasibility.contracts import PROFILES, Encounter, ExecutionError, Latency, Policy, Spacecraft
from app.response_feasibility.engine import assess

MAX_KEPT = 40
MAX_HOURS = 72.0
SOONEST_S = 1800.0


class BadRequest(ValueError):
    pass


def _make(cls, given: dict | None, default):
    """A dataclass from user numbers: unknown names, wrong types and non-finite or negative numbers are refused."""
    given = dict(given or {})
    fields = {f for f in cls.__dataclass_fields__ if f not in ("source", "provenance")}
    if set(given) - fields:
        raise BadRequest(f"unknown value: {', '.join(sorted(set(given) - fields))}")
    for k, v in given.items():
        if isinstance(v, bool) or (isinstance(v, (int, float)) and not (math.isfinite(v) and 0 <= v <= 1e7)) or (not isinstance(v, (int, float)) and k not in ("id", "name", "directions")):
            raise BadRequest(f"{k} must be a number from 0 to 10,000,000")
    if given and "source" in cls.__dataclass_fields__:
        given["source"] = "values entered by the user (others: demonstration values chosen by VYOMA)"
    return cls(**{**{f: getattr(default, f) for f in cls.__dataclass_fields__ if default is not None}, **given})


def spacecraft(given) -> Spacecraft | None:
    """None: unknown. A text: one of the synthetic profiles. A dict: values typed by the user."""
    if given in (None, "", "UNKNOWN"):
        return None
    if isinstance(given, str):
        if given not in PROFILES:
            raise BadRequest(f"unknown spacecraft profile '{given}'")
        return PROFILES[given]
    try:
        given = {**given, "id": "CUSTOM", "name": str(given.get("name") or "Your own numbers")[:60]}
        if "directions" in given:
            given["directions"] = tuple(str(d) for d in given["directions"])
        made = _make(Spacecraft, given, None)
        c = Spacecraft(**{**{f: getattr(made, f) for f in made.__dataclass_fields__}, "provenance": "entered by the user; not checked against any real spacecraft"})
    except TypeError:
        raise BadRequest("a spacecraft needs wet_mass_kg, dry_mass_kg, thrust_n and isp_s") from None
    if c.problems():
        raise BadRequest("; ".join(c.problems()))
    return c


def from_cdm(text: str, primary: int, radius_m: float | None, radius_source: str | None, replay_hours: float | None, now: datetime | None = None) -> tuple[Encounter, dict]:
    m = parse_cdm(text)
    if primary not in (1, 2):
        raise BadRequest("primary must be 1 or 2")
    if radius_m is not None and not (0.01 <= radius_m <= 200 and radius_source and radius_source.strip()):
        raise BadRequest("the combined size must be 0.01 to 200 m, together with where that number comes from")
    a, b = m["objects"][primary - 1], m["objects"][2 - primary]
    now = now or datetime.now(timezone.utc)
    left = (datetime.fromisoformat(m["tca_utc"]) - now).total_seconds()
    notes = ["The source of this message was not verified: VYOMA can check its form, not who wrote it.", *m["warnings"]]
    if replay_hours is not None:
        if not 0.5 <= replay_hours <= MAX_HOURS:
            raise BadRequest(f"replay must start 0.5 to {MAX_HOURS:g} hours before the encounter")
        left = replay_hours * 3600
        notes.append(f"REPLAY: treated as if it were {replay_hours:g} hours before the encounter.")
    elif left < SOONEST_S:
        raise BadRequest("this encounter is in the past or less than 30 minutes away; give replay_hours to study it as an exercise")
    elif left > MAX_HOURS * 3600:
        raise BadRequest(f"this encounter is more than {MAX_HOURS:g} hours away; the force model is not good enough that far ahead")
    def strip(o):
        try:
            r, v = to_j2000(o["frame"], o["r_km"], o["v_km_s"])
        except ValueError as exc:
            raise BadRequest(str(exc)) from None
        return {**{k: x for k, x in o.items() if k != "fields"}, "r_km": r, "v_km_s": v, "frame": "J2000", "frame_given": o["frame"]}
    e = Encounter(source_id=f"{m['provider']}:{m['provider_event_id']}", provenance=m["provenance"], primary=strip(a), secondary=strip(b), tca_utc=m["tca_utc"],
                  seconds_to_tca=left, radius_km=None if radius_m is None else radius_m / 1000, radius_source=radius_source, provider_pc=m["provider_pc"],
                  data_age_h=(now - datetime.fromisoformat(m["created_utc"])).total_seconds() / 3600, notes=notes)
    return e, {k: v for k, v in m.items() if k != "objects"}


def _catalogue_states(monitor, t0: datetime, skip: set[int]):
    from sgp4.api import SatrecArray
    idx = [i for i in range(len(monitor.sets)) if monitor.entries[i]["norad_id"] not in skip]
    arr = SatrecArray([monitor.sets[i].satrec for i in idx])
    jd, fr = jd_of(t0)
    m = np.array(precession_mod_to_j2000(jd + fr + 69.184 / 86400.0))

    def states_at(ts):
        e, r, v = arr.sgp4(np.full(len(ts), jd), fr + np.asarray(ts) / 86400.0)
        out = np.concatenate((r @ m.T, v @ m.T), axis=2)
        out[e != 0] = np.nan
        return out
    return idx, states_at, m


def from_live_pair(monitor, a: int, b: int, now: datetime | None = None) -> Encounter:
    from app.live.proximity import co_located, pair_tca
    if monitor is None or not monitor.entries:
        raise BadRequest("the live catalogue is not loaded yet")
    now = now or datetime.now(timezone.utc)
    start = now + timedelta(seconds=SOONEST_S)  # nothing can be prepared for an encounter that is closer in time than this
    p = pair_tca(monitor, a, b, hours=48.0, epoch=start)
    if p is None:
        raise BadRequest("choose two different objects from the live catalogue")
    if not 5 < p["tca_offset_s"] < 48 * 3600 - 5:
        raise BadRequest("these two objects have no closest approach between 30 minutes and 48 hours from now")
    left = SOONEST_S + p["tca_offset_s"]
    tca = now + timedelta(seconds=left)
    ids = [monitor.index[a], monitor.index[b]]
    joined = co_located(monitor, a, now) - {b}
    idx, others, m = _catalogue_states(monitor, tca, {a, b, *joined})
    jd, fr = jd_of(tca)
    objs = []
    for i in ids:
        err, r, v = monitor.sets[i].satrec.sgp4(jd, fr)
        if err:
            raise BadRequest("the orbit model fails for this object")
        objs.append({"name": monitor.entries[i]["name"], "catalogue_id": str(monitor.entries[i]["norad_id"]), "r_km": (m @ np.array(r)).tolist(), "v_km_s": (m @ np.array(v)).tolist(),
                     "covariance_rtn_km": None, "frame": "J2000", "covariance_method": None})

    def primary_at(ts):
        _, r, v = monitor.sets[ids[0]].satrec.sgp4_array(np.full(len(ts), jd), fr + np.asarray(ts) / 86400.0)
        return np.hstack((r @ m.T, v @ m.T))
    age = max(float(monitor.entries[i].get("epoch_age_days") or 0) for i in ids) * 24
    return Encounter(source_id=f"CATALOGUE:{a}-{b}", provenance="propagated_estimate", primary=objs[0], secondary=objs[1], tca_utc=tca.isoformat(), seconds_to_tca=left,
                     data_age_h=age, notes=["Positions are SGP4 estimates from published orbits (about 1 km off at best), not measurements. Public orbits carry no uncertainty, "
                                            "so no collision probability can be calculated and no response can be called robust.",
                                            *([f"{len(joined)} objects that stay within 5 km of {objs[0]['name']} (docked or flying together) are treated as part of it."] if joined else [])],
                     other_objects={"kind": "catalogue", "names": [f"{monitor.entries[i]['name']} ({monitor.entries[i]['norad_id']})" for i in idx], "states_at": others, "primary_at": primary_at,
                                    "description": f"{len(idx)} objects in VYOMA's live catalogue (a small part of the public catalogue; the rest was not checked)"})


def run(body: dict, monitor=None, now: datetime | None = None) -> dict:
    """Build the encounter, run the engine and wrap the result. Raises BadRequest with a plain reason."""
    src = body.get("source") or {}
    kind, message = src.get("kind"), None
    try:
        if kind == "synthetic":
            args = {k: v for k, v in src.items() if k != "kind"}
            if set(args) - {*scenarios.LIMITS, "covariance"}:
                raise BadRequest("unknown scenario value")
            e = scenarios.synthetic(**args)
        elif kind == "cdm":
            e, message = from_cdm(str(src.get("text", "")), int(src.get("primary", 1)), src.get("radius_m"), src.get("radius_source"), src.get("replay_hours"), now)
        elif kind == "live_pair":
            e = from_live_pair(monitor, int(src["a"]), int(src["b"]), now)
        else:
            raise BadRequest("source.kind must be synthetic, cdm or live_pair")
        craft = spacecraft(body.get("spacecraft"))
        res = assess(e, craft, _make(Latency, body.get("latency"), Latency()), _make(ExecutionError, body.get("execution"), ExecutionError()),
                     _make(Policy, body.get("policy"), Policy()), manual=body.get("manual"), wait=body.get("wait"))
    except CdmError as exc:
        raise BadRequest(f"this message cannot be used: {exc}") from exc
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        raise BadRequest(str(exc) or type(exc).__name__) from exc
    return {"assessment_id": f"ORFE-{uuid.uuid4().hex[:8].upper()}", "created_utc": datetime.now(timezone.utc).isoformat(), "message": message, **res}


class Store:
    """The newest assessments, as frozen text. Reviews are kept beside them, never inside them."""

    def __init__(self) -> None:
        self._items: OrderedDict[str, tuple[str, str]] = OrderedDict()
        self._reviews: dict[str, list[dict]] = {}

    def add(self, result: dict) -> dict:
        text = json.dumps(result, separators=(",", ":"), allow_nan=False, default=float)
        aid = result["assessment_id"]
        self._items[aid] = (text, hashlib.sha256(text.encode()).hexdigest())
        while len(self._items) > MAX_KEPT:
            old, _ = self._items.popitem(last=False)
            self._reviews.pop(old, None)
        return self.get(aid)

    def get(self, aid: str) -> dict:
        text, sha = self._items[aid]
        d = json.loads(text)
        tca = datetime.fromisoformat(d["encounter"]["tca_utc"])
        real = d["encounter"]["provenance"] != "synthetic_scenario" and not any(n.startswith("REPLAY") for n in d["encounter"]["notes"])
        now = datetime.now(timezone.utc)
        dec = d["window"].get("decision_by_utc")
        stale = bool(real and (now >= tca or (dec and now > datetime.fromisoformat(dec)) or (now - datetime.fromisoformat(d["created_utc"])).total_seconds() > 3600))
        return {**d, "sha256": sha, "reviews": list(self._reviews.get(aid, [])), "stale": stale}

    def list(self) -> list[dict]:
        out = []
        for aid in reversed(self._items):
            d = self.get(aid)
            out.append({"assessment_id": aid, "created_utc": d["created_utc"], "outcome": d["outcome"], "provenance": d["encounter"]["provenance"], "primary": d["encounter"]["primary"]["name"],
                        "secondary": d["encounter"]["secondary"]["name"], "tca_utc": d["encounter"]["tca_utc"], "stale": d["stale"], "reviewed": bool(d["reviews"])})
        return out

    def review(self, aid: str, candidate_id: str | None, decision: str, note: str) -> dict:
        d = self.get(aid)
        if decision not in ("ACCEPT_FOR_STUDY", "REJECT", "WAIT_FOR_DATA"):
            raise BadRequest("the decision must be ACCEPT_FOR_STUDY, REJECT or WAIT_FOR_DATA")
        if d["stale"]:
            raise BadRequest("this assessment is out of date: run it again before deciding")
        c = next((c for c in d["candidates"] if c["candidate_id"] == candidate_id), None)
        if decision == "ACCEPT_FOR_STUDY" and (c is None or c["status"] not in ("ROBUSTLY_FEASIBLE", "NOMINALLY_FEASIBLE")):
            raise BadRequest("only a response that passed the checks can be accepted")
        r = {"at_utc": datetime.now(timezone.utc).isoformat(), "decision": decision, "candidate_id": candidate_id, "note": note[:500], "assessment_sha256": d["sha256"],
             "effect": "Recorded only. No burn is scheduled and no spacecraft is commanded."}
        self._reviews.setdefault(aid, []).append(r)
        return r


def report(d: dict) -> str:
    """The assessment as a Markdown document."""
    e, w, out = d["encounter"], d["window"], []
    num = lambda v, f="{:.3g}": "not available" if v is None else f.format(v)  # noqa: E731
    out += [f"# Response feasibility report {d['assessment_id']}", "", f"Created {d['created_utc']} · result SHA-256 `{d['sha256']}`", "", f"**{d['outcome'].replace('_', ' ')}.** {d['summary']}", "", f"> {d['disclaimer']}", "",
            "## Encounter", "", f"- Source: {e['source_id']} ({e['provenance'].replace('_', ' ')})", f"- {e['primary']['name']} and {e['secondary']['name']}, closest at {e['tca_utc']}",
            f"- Distance without a response: {d['no_action']['miss_km']:.3f} km", f"- Collision probability calculated by VYOMA: {num(d['no_action']['pc'], '{:.2e}')} ({d['no_action']['risk'].get('method') or d['no_action']['risk'].get('reason')})",
            f"- Collision probability stated by the provider: {num(e['provider_pc'], '{:.2e}')}", *[f"- Note: {n}" for n in e["notes"]], *[f"- Missing: {m}" for m in d["missing"]], "", "## Time", ""]
    if w.get("robust"):
        r = w["robust"]
        out += [f"- Last listed burn that also passes with errors: {r['last_burn_utc']}; decide by {r['decision_by_utc']}", f"- {r['meaning']}"]
    if w["found"]:
        out += [f"- Last burn that works as calculated, without errors: {w['last_burn_utc']} (found to within {w['resolution_s']:.0f} s)", f"- Decision time for that burn: {w['decision_by_utc']}", f"- {w['meaning']}"]
    else:
        out.append("- No burn time works.")
    out += ["", "## Responses", ""]
    for c in d["candidates"]:
        out += [f"### {c['candidate_id']} {c['label']}: {c['status'].replace('_', ' ').lower()}", "", f"{c['why']}.", "",
                f"Burn {c['dv_m_s']:.4f} m/s {c['direction_text']}, {c['hours_before']:.2f} h before the encounter; then {c['miss_km']:.3f} km apart, probability {num(c['pc'], '{:.1e}')}.", "",
                "| Check | Result | Detail |", "|---|---|---|", *[f"| {r['check']} | {'pass' if r['passed'] else 'not known' if r['passed'] is None else 'FAIL'} | {r['detail']} |" for r in c["checks"]], ""]
    out += ["## Operator reviews", "", *([f"- {r['at_utc']}: {r['decision'].replace('_', ' ').lower()} {r['candidate_id'] or ''} {r['note']}" for r in d["reviews"]] or ["None yet."]), "", "## Settings", "",
            f"- Force model: {d['force_model']}", f"- Search: {d['search']['method']}, {d['search']['evaluations']} burns tried, seed {d['search']['seed']}; not a proven global optimum",
            f"- Spacecraft: {d['spacecraft']['name'] + ' (' + d['spacecraft']['provenance'] + ')' if d['spacecraft'] else 'not known'}", "", "| Limit | Value | Source |", "|---|---|---|",
            *[f"| {v['purpose']} | {v['value']} | {v['source']} |" for v in d["policy"].values()], ""]
    return "\n".join(out)
