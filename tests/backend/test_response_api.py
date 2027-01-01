"""Response feasibility over HTTP: sources, refusals, frozen results, operator review."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import operator
from app.main import app
from app.response_feasibility import service as S
from tests.backend.test_live_inspect_whatif import _monitor

KVN = (Path(__file__).parents[1] / "physics" / "data" / "cdm" / "ccsds-508-example.kvn").read_text()
OP = {"X-Operator-Token": "test-operator-token"}
SYN = {"source": {"kind": "synthetic", "hours_to_tca": 4}, "spacecraft": "SYN-CHEM"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def done(client):
    r = client.post("/api/response-feasibility/assess", json=SYN)
    assert r.status_code == 200, r.text
    return r.json()


def test_a_result_is_complete_and_frozen(client, done):
    aid = done["assessment_id"]
    for k in ("encounter", "no_action", "envelope", "window", "candidates", "missing", "spacecraft", "latency", "policy", "search", "force_model", "disclaimer", "sha256"):
        assert k in done
    assert done["encounter"]["provenance"] == "synthetic_scenario" and not done["stale"]
    again = client.get(f"/api/response-feasibility/{aid}").json()
    assert again == done
    assert client.get(f"/api/response-feasibility/{aid}/envelope").json()["envelope"] == done["envelope"]
    cid = done["candidates"][0]["candidate_id"]
    assert client.get(f"/api/response-feasibility/{aid}/candidate/{cid}").json() == done["candidates"][0]
    assert client.get("/api/response-feasibility/NOPE").status_code == 404 and client.get(f"/api/response-feasibility/{aid}/candidate/R99").status_code == 404
    text = client.get(f"/api/response-feasibility/{aid}/report").text
    assert done["sha256"] in text and "no spacecraft is commanded" in text and "nasa.gov" in text


def test_review_needs_the_operator_and_commands_nothing(client, done):
    url = f"/api/response-feasibility/{done['assessment_id']}/review"
    ok = next(c["candidate_id"] for c in done["candidates"] if c["status"] == "ROBUSTLY_FEASIBLE")
    operator.guard._wrong.clear()
    assert client.post(url, json={"decision": "ACCEPT_FOR_STUDY", "candidate_id": ok}).status_code == 403
    assert client.post(url, json={"decision": "LAUNCH"}, headers=OP).status_code == 422
    assert client.post(url, json={"decision": "ACCEPT_FOR_STUDY", "candidate_id": "R99"}, headers=OP).status_code == 422
    r = client.post(url, json={"decision": "ACCEPT_FOR_STUDY", "candidate_id": ok, "note": "looks right"}, headers=OP)
    assert r.status_code == 200 and "No burn is scheduled" in r.json()["effect"] and r.json()["assessment_sha256"] == done["sha256"]
    after = client.get(f"/api/response-feasibility/{done['assessment_id']}").json()
    assert after["sha256"] == done["sha256"] and len(after["reviews"]) == 1  # the review sits beside the result, not inside it
    s = client.app.state.sessions.default
    assert s.schedule == [] and any(e["kind"] == "RESPONSE_REVIEWED" for e in s.events) if hasattr(s, "events") else s.schedule == []


@pytest.mark.parametrize("body,says", [
    ({"source": {"kind": "synthetic", "miss_km": -1}}, "miss_km"), ({"source": {"kind": "synthetic", "hours_to_tca": "soon"}}, "hours_to_tca"), ({"source": {"kind": "synthetic", "secret": 1}}, "unknown scenario"),
    ({"source": {"kind": "magic"}}, "source.kind"), ({"source": {"kind": "cdm", "text": "hello"}}, "cannot be used"), ({"source": {"kind": "cdm", "text": KVN}}, "in the past"),
    ({"source": {"kind": "cdm", "text": KVN, "replay_hours": 24, "radius_m": 10}}, "where that number comes from"), ({"source": {"kind": "synthetic"}, "spacecraft": "ISS"}, "unknown spacecraft"),
    ({"source": {"kind": "synthetic"}, "spacecraft": {"wet_mass_kg": 10}}, "needs wet_mass_kg"), ({"source": {"kind": "synthetic"}, "spacecraft": {"wet_mass_kg": 10, "dry_mass_kg": 20, "thrust_n": 1, "isp_s": 200}}, "dry mass"),
    ({"source": {"kind": "synthetic"}, "policy": {"pc_target": -1}}, "pc_target"), ({"source": {"kind": "synthetic"}, "latency": {"nap_min": 5}}, "nap_min"), ({"source": {"kind": "live_pair", "a": 1, "b": 2}}, "catalogue")])
def test_bad_requests_say_what_is_wrong(client, body, says):
    r = client.post("/api/response-feasibility/assess", json=body)
    assert r.status_code == 422 and says in r.json()["detail"], r.text


def test_a_message_without_a_size_gives_no_probability():
    e, m = S.from_cdm(KVN, 1, None, None, 6.0)
    assert m["raw"] == KVN and e.provenance == "provider_conjunction_message" and any("REPLAY" in n for n in e.notes)
    r = S.run({"source": {"kind": "cdm", "text": KVN, "replay_hours": 6}, "spacecraft": None})
    assert r["no_action"]["pc"] is None and r["goal"] == "distance" and any("size" in m for m in r["missing"]) and r["message"]["raw_sha256"] == m["raw_sha256"]


def test_a_message_with_a_stated_size_is_calculated_separately_from_the_provider():
    text = KVN.replace("OBJECT                    = OBJECT1", "COLLISION_PROBABILITY = 4.835E-05\nOBJECT                    = OBJECT1")
    r = S.run({"source": {"kind": "cdm", "text": text, "replay_hours": 6, "radius_m": 10, "radius_source": "assumed for this test"}, "spacecraft": "SYN-CHEM"})
    assert r["encounter"]["provider_pc"] == 4.835e-05 and r["no_action"]["pc"] != r["encounter"]["provider_pc"]
    assert r["no_action"]["risk"]["provenance"] == "independently_calculated" and r["encounter"]["hard_body_radius_source"] == "assumed for this test"
    json.dumps(r, allow_nan=False, default=float)


def test_a_catalogue_pair_is_never_called_robust():
    m = _monitor()
    for i, e in enumerate(m.entries):
        e.update(norad_id=90001 + i, epoch_age_days=0.1)
    now = datetime.now(timezone.utc)
    r = S.run({"source": {"kind": "live_pair", "a": 90001, "b": 90002}, "spacecraft": "SYN-CHEM", "latency": {"assessment_min": 0, "review_min": 0, "command_min": 0, "uplink_min": 0, "reserve_min": 0}}, m, now)
    assert r["encounter"]["provenance"] == "propagated_estimate" and r["no_action"]["pc"] is None
    assert abs((datetime.fromisoformat(r["encounter"]["tca_utc"]) - now).total_seconds() - r["encounter"]["seconds_to_tca"]) < 1e-3
    assert all(c["status"] != "ROBUSTLY_FEASIBLE" for c in r["candidates"])
    if r["secondary"]:
        assert r["secondary"]["objects"] == 1 and "not the full public catalogue" in r["secondary"]["description"]


def test_docked_modules_are_not_new_encounters():
    """Found with the real Space Station: its docked modules are separate catalogue entries and made every burn fail."""
    from types import SimpleNamespace
    from app.live.proximity import co_located
    from app.live.whatif import whatif
    from tests.backend.test_live_inspect_whatif import _sat
    m = _monitor()
    for i, e in enumerate(m.entries):
        e.update(norad_id=90001 + i, epoch_age_days=0.1)
    m.sets.append(SimpleNamespace(satrec=_sat(90004, 51.0, 1e-5)))  # 70 m behind satellite 1, on the same orbit
    m.entries.append({"name": "SYNTH-A MODULE", "norad_id": 90004, "epoch_age_days": 0.1})
    m.index[90004] = 3
    now = datetime.now(timezone.utc)
    assert co_located(m, 90001, now) == {90004} and co_located(m, 90003, now) == set()
    r = S.run({"source": {"kind": "live_pair", "a": 90001, "b": 90002}, "spacecraft": "SYN-CHEM"}, m, now)
    assert any("docked" in n for n in r["encounter"]["notes"])
    w = whatif(m, 90001, 90002, lead_s=120.0, target_km=2.5)
    assert w["status"] == "PASSED_CHECKS" and w["other_approaches"] == []


def test_an_old_result_about_real_data_cannot_be_accepted(done):
    st = S.Store()
    old = {k: v for k, v in done.items() if k not in ("sha256", "reviews", "stale")}
    old = {**old, "encounter": {**old["encounter"], "provenance": "propagated_estimate"}, "created_utc": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()}
    d = st.add(old)
    assert d["stale"]
    with pytest.raises(S.BadRequest, match="out of date"):
        st.review(d["assessment_id"], d["candidates"][0]["candidate_id"], "ACCEPT_FOR_STUDY", "")
    for i in range(S.MAX_KEPT + 3):
        st.add({**old, "assessment_id": f"X{i}"})
    assert len(st.list()) == S.MAX_KEPT
