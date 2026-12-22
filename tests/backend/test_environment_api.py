import copy

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.environment import service
from app.main import app


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def load(client, sid="SYN-A"):
    s = app.state.sessions.default
    s.load_scenario(sid)
    return s


def test_state_uses_the_session_clock_and_does_not_change_the_session(client):
    s = load(client)
    before = (s.revision, s.generation, s.clock.sim_time, copy.deepcopy([(o.r, o.v) for o in s.objects.values()]))
    body = client.get("/api/environment/state").json()
    assert body["clock"] == "simulation_clock" and body["utc"][:16] == s.scenario.epoch_utc[:16]
    assert set(body["planets"]) >= {"mercury", "earth", "neptune"} and body["provenance"] == "approximate_ephemeris"
    assert 0.98 < body["earth_sun_au"] < 1.02 and 356_000 < body["earth_moon_km"] < 407_000
    oid = next(iter(s.objects))
    i = client.get(f"/api/environment/illumination/{oid}?hours=3").json()
    assert i["provenance"] == "hypothetical_simulation" and i["state"] in ("sunlight", "penumbra", "umbra")
    assert i["irradiance_w_m2"] == pytest.approx(i["irradiance_unshadowed_w_m2"] * i["visible_sun_fraction"], abs=0.2)
    assert (s.revision, s.generation, s.clock.sim_time, [(o.r, o.v) for o in s.objects.values()]) == before


def test_unknown_objects_and_bad_windows(client):
    load(client)
    assert client.get("/api/environment/illumination/nope").status_code == 404
    assert client.get("/api/environment/illumination/nope?hours=99").status_code == 422


def test_dates_outside_the_model_are_unavailable(client, monkeypatch):
    monkeypatch.setattr(service, "session_jd", lambda s: (2500000.0, "simulation_clock"))
    assert client.get("/api/environment/state").status_code == 503
    assert client.get("/api/environment/orbits").status_code == 503


def test_flags_disable_the_endpoints(client, monkeypatch):
    for f in ("extended_solar_system", "eclipse_visualization"):
        monkeypatch.setattr(get_settings(), f"orbis_feature_{f}", False)
    assert client.get("/api/environment/config").json()["features"]["extended_solar_system"] is False
    for p in ("state", "orbits", "illumination/x"):
        assert client.get(f"/api/environment/{p}").status_code == 404
    assert client.get("/api/health").status_code == 200


def test_ephemeris_table(client):
    load(client)
    b = client.get("/api/environment/ephemeris?offset_days=0&days=10&step_days=0.5").json()
    s = client.get("/api/environment/state").json()
    assert len(b["bodies"]["earth"]) == 63 and b["step_s"] == 43200 and set(b["rotation"]) >= {"sun", "mars"}
    assert b["bodies"]["mars"][:3] == pytest.approx(s["planets"]["mars"]["r_au"], abs=1e-5)
    assert client.get("/api/environment/ephemeris?days=4000&step_days=1").status_code == 422


def test_orbits(client):
    load(client)
    b = client.get("/api/environment/orbits").json()
    assert len(b["orbits"]) == 8 and len(b["orbits"]["earth"]) == 257
    assert all(355_000 < sum(c * c for c in p) ** 0.5 < 408_000 for p in b["moon_path_km"])
