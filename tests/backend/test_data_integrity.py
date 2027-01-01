"""Regression tests for the data defects found by the 2027-01-01 audit (docs/ENGINEERING_AUDIT.md)."""
import asyncio
import json
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.live import debris as D, proximity as P, spacetrack as ST, whatif as W
from tests.backend.test_live_inspect_whatif import _monitor

BASE = {"SAT_1_ID": "1", "SAT_1_NAME": "A", "SAT1_OBJECT_TYPE": "PAYLOAD", "SAT_2_ID": "2", "SAT_2_NAME": "X DEB", "SAT2_OBJECT_TYPE": "DEBRIS",
        "PC": "0.001", "MIN_RNG": "90", "CREATED": "2026-12-11 10:00:00"}


@pytest.fixture
def provider(monkeypatch):
    """A fake Space-Track: `answer` is what the data query returns; `calls` lists every request path."""
    st = ST.get_settings()
    monkeypatch.setattr(st, "spacetrack_identity", "someone")
    monkeypatch.setattr(st, "spacetrack_password", "secret-not-real")
    monkeypatch.setattr(ST, "throttle", ST._Throttle())
    state = type("S", (), {"calls": [], "answer": httpx.Response(200, json=[])})()

    def handle(req):
        state.calls.append(req.url.path)
        return httpx.Response(200, text='""') if "ajaxauth" in req.url.path else state.answer
    real = httpx.AsyncClient
    monkeypatch.setattr(ST.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), base_url=ST.BASE))
    return state


def _queries(p):
    return [c for c in p.calls if "query" in c]


def _stored(path, age_s, **more):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"fetched_utc_epoch": time.time() - age_s, "query_days": 3, "rows": [], **more}))


def test_all_conjunctions_are_asked_for_every_eight_hours_not_every_hour(provider, tmp_path):
    p = tmp_path / "cdm.json"
    _stored(p, 7.9 * 3600)
    asyncio.run(ST.fetch_cdm_public(p))
    assert provider.calls == []
    _stored(p, 8.1 * 3600)
    assert asyncio.run(ST.fetch_cdm_public(p))["age_s"] == 0 and len(_queries(provider)) == 1


def test_orbit_history_is_downloaded_once_and_then_only_extended_locally(provider, tmp_path):
    gp = tmp_path / "gp.json"
    day = lambda n: (datetime.now(timezone.utc) - timedelta(days=n)).strftime("%Y-%m-%dT%H:%M:%S")  # noqa: E731
    provider.answer = httpx.Response(200, json=[{"EPOCH": day(600), "MEAN_MOTION": "15.0"}, {"EPOCH": day(60), "MEAN_MOTION": "15.1"}])
    assert len(asyncio.run(ST.fetch_history(7, 365, tmp_path, gp))["rows"]) == 1
    f = tmp_path / "7.json"
    d = json.loads(f.read_text())
    f.write_text(json.dumps({**d, "fetched_utc_epoch": time.time() - 400 * 86400}))  # a year later: still not asked again
    _stored(gp, 0, rows=[{"NORAD_CAT_ID": 7, "EPOCH": day(1), "MEAN_MOTION": "15.2"}])
    for _ in range(2):
        assert [r["MEAN_MOTION"] for r in asyncio.run(ST.fetch_history(7, 365, tmp_path, gp))["rows"]] == ["15.1", "15.2"]
    assert len(asyncio.run(ST.fetch_history(7, 30, tmp_path, gp))["rows"]) == 1  # shorter and longer windows come from the same record
    assert len(asyncio.run(ST.fetch_history(7, 730, tmp_path, gp))["rows"]) == 3
    assert len(_queries(provider)) == 1


def test_history_files_of_the_earlier_version_are_merged_not_downloaded_again(provider, tmp_path):
    day = lambda n: (datetime.now(timezone.utc) - timedelta(days=n)).strftime("%Y-%m-%dT%H:%M:%S")  # noqa: E731
    for n, rows in ((365, [day(300), day(20)]), (100, [day(20), day(2)])):
        (tmp_path / f"9_{n}.json").write_text(json.dumps({"fetched_utc_epoch": time.time() - 86400, "norad_id": 9, "days": n, "rows": [{"EPOCH": r} for r in rows]}))
    d = asyncio.run(ST.fetch_history(9, 730, tmp_path, tmp_path / "gp.json"))
    assert len(d["rows"]) == 3 and 360 <= d["covers_days"] <= 367 and _queries(provider) == []  # it says what it covers instead of asking


@pytest.mark.parametrize("answer,least_wait", [
    (httpx.Response(429, headers={"Retry-After": "7200"}), 7100), (httpx.Response(500), 800),
    (httpx.Response(200, json=[{"error": "You've violated your query rate limit"}]), 800),
    (httpx.Response(200, json={"error": "You've violated your query rate limit"}), 800)])
def test_a_refusal_waits_serves_the_old_copy_and_survives_a_restart(provider, tmp_path, answer, least_wait):
    p = tmp_path / "cdm.json"
    _stored(p, 9 * 3600, rows=[BASE])
    provider.answer = answer
    for _ in range(3):  # the second and third calls read the waiting time from disk, as after a restart
        d = asyncio.run(ST.fetch_cdm_public(p))
        assert d["stale"] and d["rows"] == [BASE]
    assert len(_queries(provider)) == 1
    assert json.loads((tmp_path / "cdm.wait.json").read_text())["until"] - time.time() > least_wait


def test_an_error_answer_never_replaces_stored_orbits(provider, tmp_path):
    p = tmp_path / "gp.json"
    good = [{"NORAD_CAT_ID": 5, "EPOCH": "2026-12-30T00:00:00"}]
    _stored(p, 2 * 3600, rows=good)
    provider.answer = httpx.Response(200, json={"error": "limit"})
    assert asyncio.run(ST.fetch_gp([5], p)) == good and json.loads(p.read_text())["rows"] == good


def test_requests_stay_below_the_published_limits():
    t = ST._Throttle()
    t.take(ST.PER_MINUTE)
    with pytest.raises(ST.SpaceTrackError, match="request limit"):
        t.take(1)
    assert ST.PER_MINUTE < 30 and ST.PER_HOUR < 300
    assert ST.retry_after_s("120") == 120 and ST.retry_after_s("nonsense") == 0 and ST.retry_after_s(None) == 0


def test_a_time_that_cannot_be_read_is_unknown_not_upcoming():
    now = datetime(2026, 12, 12, tzinfo=timezone.utc)
    assert [ST.time_state(t, now) for t in ("2026-12-13T00:00:00", "2026-12-11 00:00:00", "garbage", "", None)] == [
        "UPCOMING", "PAST", "UNKNOWN", "UNKNOWN", "UNKNOWN"]
    r = D.analyse(ST.group_events([{**BASE, "TCA": "garbage"}]), now)
    assert r["summary"]["upcoming"] == 0 and r["summary"]["time_unknown"] == 1 and D.watch_roles(r) == {}


def test_a_time_with_an_offset_is_converted_not_cut():
    assert ST.parse_utc("2026-12-12T12:00:00+05:30") == datetime(2026, 12, 12, 6, 30, tzinfo=timezone.utc)
    assert ST.parse_utc("2026-12-12 12:00:00.250") == datetime(2026, 12, 12, 12, 0, 0, 250000, tzinfo=timezone.utc)


def test_events_follow_catalogue_numbers_and_time_not_names():
    rows = [{**BASE, "TCA": "2026-12-12T12:27:58.9"}, {**BASE, "TCA": "2026-12-12T12:28:03.1", "CREATED": "2026-12-11 18:00:00", "SAT_1_NAME": "A (RENAMED)"},
            {**BASE, "TCA": "2026-12-12T13:15:00", "PC": "0.5"}, {**BASE, "SAT_2_ID": "3", "TCA": "2026-12-12T12:27:58.9"}]
    ev = ST.group_events(rows)
    assert len(ev) == 3  # one updated encounter, the pair's next meeting, and another pair
    assert sorted(e["n_updates"] for e in ev) == [1, 1, 2] and len({e["event_id"] for e in ev}) == 3
    assert all(e["min_rng_unit"] is None for e in ev)  # Space-Track does not state the unit


def test_whatif_uses_one_reference_epoch(monkeypatch):
    """The TCA search takes time. States read at a later `now` than the offset was counted from moved the burn and the TCA."""
    real = P.pair_tca

    def slow(*a, **k):
        out = real(*a, **k)
        time.sleep(1.5)
        return out
    monkeypatch.setattr(W, "pair_tca", slow)
    epoch = datetime.now(timezone.utc)
    w = W.whatif(_monitor(), 90001, 90002, lead_s=120.0, target_km=2.5, epoch=epoch)
    assert w["reference_epoch_utc"] == epoch.isoformat()
    assert datetime.fromisoformat(w["burn_utc"]) == epoch + timedelta(seconds=120)
    gap = datetime.fromisoformat(w["original"]["tca_utc"]) - datetime.fromisoformat(w["sgp4_reference"]["tca_utc"])
    assert abs(gap.total_seconds()) < 1.0


def test_whatif_result_is_shown_only_when_every_check_passes(monkeypatch):
    ok = W.whatif(_monitor(), 90001, 90002, lead_s=120.0, target_km=2.5)
    assert ok["status"] == "PASSED_CHECKS" and all(c["passed"] for c in ok["constraints"])
    monkeypatch.setattr(W, "_others_after", lambda *a: [{"name": "OTHER", "miss_km": 0.2, "new": True}])
    bad = W.whatif(_monitor(), 90001, 90002, lead_s=120.0, target_km=2.5)
    assert bad["optimizer"]["success"] and bad["status"] == "REJECTED" and bad["revised"] is None and bad["trajectory_revised"] == []
    old = _monitor()
    old.entries[0]["epoch_age_days"] = 30.0
    monkeypatch.undo()
    assert W.whatif(old, 90001, 90002, lead_s=120.0, target_km=2.5)["status"] == "REJECTED"


def test_wrong_operator_tokens_are_slowed_down():
    from app.core.operator import MAX_WRONG, OperatorDenied, OperatorGuard
    g = OperatorGuard()
    for _ in range(MAX_WRONG):
        with pytest.raises(OperatorDenied) as e:
            g.check("guess", "right", "10.0.0.5")
        assert not e.value.paused
    with pytest.raises(OperatorDenied) as e:
        g.check("right", "right", "10.0.0.5")  # even the right token waits
    assert e.value.paused
    g.check("right", "right", "10.0.0.6")  # another laptop is not affected
    with pytest.raises(OperatorDenied):
        g.check("", "", "10.0.0.7")
