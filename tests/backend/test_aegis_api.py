import copy

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def test_config_lists_nine_labelled_scenarios(client):
    b = client.get("/api/aegis/config").json()
    assert [s["id"] for s in b["scenarios"]] == list("ABCDEFGHI")
    for s in b["scenarios"]:
        for k, (lo, hi) in b["limits"].items():
            assert lo <= s["params"][k] <= hi, (s["id"], k)
    assert b["others"]["laser"]["status"] == "concept" and b["others"]["abep"]["status"] == "experimental"


def test_an_experiment_never_touches_the_mission(client):
    s = app.state.sessions.default
    s.load_scenario("SYN-A")
    before = (s.revision, s.generation, len(s.manoeuvres), copy.deepcopy([(o.r, o.v) for o in s.objects.values()]))
    r = client.post("/api/aegis/run", json={"scenario": "C"})
    assert r.status_code == 200 and r.json()["provenance"] == "hypothetical_simulation" and r.json()["assumptions"]
    assert (s.revision, s.generation, len(s.manoeuvres), [(o.r, o.v) for o in s.objects.values()]) == before


def test_weights_change_the_choice_not_the_physics(client):
    run = lambda w: client.post("/api/aegis/run", json={"scenario": "B", "weights": w}).json()  # noqa: E731
    zero = dict.fromkeys(("risk", "propellant", "energy", "disruption", "orbit_change"), 0)
    fuel, power = run({**zero, "propellant": 1}), run({**zero, "energy": 1})
    assert fuel["selection"]["chosen"] == "ion" and power["selection"]["chosen"] == "chemical"
    assert [s["pc"] for s in fuel["strategies"]] == [s["pc"] for s in power["strategies"]]


@pytest.mark.parametrize("bad", [{"mass_kg": 5}, {"mass_kg": True}, {"nope": 1}, {"thrusters": ["warp"]}, {"thrusters": [[]]}, {"miss_rtn_m": [1, 2]},
                                 {"sigma_sat_rtn_m": [0, 1, 1]}, {"area_min_m2": 10}, {"abep": 1}])
def test_bad_parameters_are_refused(client, bad):
    assert client.post("/api/aegis/run", json={"scenario": "A", "params": bad}).status_code == 422


def test_unknown_scenario_weights_and_flag(client, monkeypatch):
    assert client.post("/api/aegis/run", json={"scenario": "Z"}).status_code == 404
    assert client.post("/api/aegis/run", json={"scenario": "C", "weights": {"luck": 1}}).status_code == 422
    monkeypatch.setattr(get_settings(), "orbis_feature_aegis_lab", False)
    assert client.get("/api/aegis/config").status_code == 404


def test_lluvia_can_explain_the_latest_experiment(client):
    from app.agent.tools import run_tool
    client.post("/api/aegis/run", json={"scenario": "C"})
    out, commands = run_tool("get_aegis_experiment", {}, app.state.sessions.default, app.state.live)
    r = out["result"]
    assert not commands and r["hypothetical"] and r["scenario"] == "C" and r["selection"]["verdict"] == "no_feasible_mitigation"


@pytest.mark.parametrize("path,body,key", [("timing", {}, "epochs"), ("lifetime", {}, "policies"), ("breakup", {"years": 1, "altitude_km": 600}, "stats"), ("reentry", {}, "curves"), ("cascade", {}, "runs")])
def test_studies_answer_are_labelled_and_valid_json(client, path, body, key):
    import json
    r = client.post(f"/api/aegis/{path}", json=body)
    assert r.status_code == 200 and r.json()["provenance"] == "hypothetical_simulation" and r.json()[key]
    json.loads(r.text, parse_constant=lambda x: pytest.fail(f"{x} is not JSON"))


@pytest.mark.parametrize("path,body", [("breakup", {"years": 500}), ("breakup", {"kind": "magic"}), ("lifetime", {"engine": "warp"}), ("cascade", {"objects": -1}), ("timing", {"tracking": 0}), ("recover", {"scenario": "C", "strategy": "hall"}),
                                       ("recover", {"scenario": "G", "strategy": "hall"})])
def test_studies_refuse_what_they_cannot_do(client, path, body):
    assert client.post(f"/api/aegis/{path}", json=body).status_code == 422


def test_spacecraft_launch_and_proof_are_served(client):
    craft, flight, proof = (client.get(f"/api/aegis/{x}").json() for x in ("spacecraft", "launch", "proof"))
    assert craft["provenance"] == "design_study" and len(craft["parts"]) >= 20 and flight["provenance"] == "hypothetical_simulation"
    assert flight["events"][0]["id"] == "liftoff" and proof["rows"] and proof["gaps"]
    r = client.post("/api/aegis/run", json={"scenario": "A", "params": {**client.get("/api/aegis/config").json()["craft"], "warning_h": 6}})
    assert r.status_code == 200 and r.json()["selection"]["verdict"] == "strategy_found"


def test_the_veil_answers_and_refuses_the_impossible(client):
    r = client.post("/api/aegis/veil", json={})
    b = r.json()
    assert r.status_code == 200 and b["provenance"] == "hypothetical_simulation"
    assert b["gap_low_m"] < b["gap_after_m"] < b["gap_high_m"] and len(b["curve"]) == 72
    assert client.post("/api/aegis/veil", json={"case": "nowhere"}).status_code == 422
    assert client.post("/api/aegis/veil", json={"xenon_kg": 50}).status_code == 422


def test_the_dodging_satellite(client):
    d = client.get("/api/aegis/manta").json()
    assert d["name"] == "AEGIS-02" and len(d["layers"]) == 6 and len(d["parts"]) == 23
    r = client.post("/api/aegis/dodge", json={}).json()
    assert r["provenance"] == "hypothetical_simulation" and r["count"] == 14_000_605 and r["best_hits"] <= r["limit"]
    assert client.post("/api/aegis/dodge", json={"minutes": 0}).status_code == 422
    assert client.post("/api/aegis/wind", json={"altitude_km": 300}).json()["drag_mn"] > 0
    assert client.post("/api/aegis/wind", json={"altitude_km": 20}).status_code == 422
