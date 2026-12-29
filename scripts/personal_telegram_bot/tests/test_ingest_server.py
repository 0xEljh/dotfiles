import http.client
import json
import threading
from contextlib import contextmanager
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from personal_telegram_bot.ingest_server import IngestServer, redact_token, wake_should_fire
from personal_telegram_bot.life_events import LifeEvent, LifeEventsDB

TOKEN = "test-token-123"
WIDE_WINDOW = (
    datetime(2000, 1, 1, tzinfo=timezone.utc),
    datetime(2100, 1, 1, tzinfo=timezone.utc),
)


@contextmanager
def _running_server(tmp_path, **kwargs):
    srv = IngestServer(
        bind="127.0.0.1",
        port=0,
        token=TOKEN,
        db_path=tmp_path / "life.sqlite3",
        default_tz=ZoneInfo("Asia/Singapore"),
        **kwargs,
    )
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


@pytest.fixture
def server(tmp_path):
    with _running_server(tmp_path) as srv:
        yield srv


def _request(srv, method, path, body=None, raw_body=None):
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
    payload = raw_body if raw_body is not None else (json.dumps(body) if body is not None else None)
    conn.request(method, path, payload, {"Content-Type": "application/json"})
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    return resp.status, json.loads(raw) if raw else {}


def _stored(srv):
    db = LifeEventsDB(srv.db_path)
    try:
        return db.events_between(*WIDE_WINDOW)
    finally:
        db.close()


def test_rejects_wrong_token_and_writes_nothing(server):
    status, _ = _request(
        server, "POST", "/ingest/saa/wrong-token", {"event": "sleep_tracking_started"}
    )

    assert status == 401
    assert _stored(server) == []


def test_unknown_source_is_404(server):
    status, _ = _request(server, "POST", f"/ingest/nope/{TOKEN}", {"event": "x"})

    assert status == 404
    assert _stored(server) == []


def test_malformed_path_is_404(server):
    status, _ = _request(server, "POST", "/ingest/saa", {"event": "x"})

    assert status == 404


def test_stores_saa_event(server):
    status, body = _request(
        server, "POST", f"/ingest/saa/{TOKEN}", {"event": "sleep_tracking_started"}
    )

    assert status == 200
    assert body == {"stored": True}
    events = _stored(server)
    assert len(events) == 1
    assert events[0].source == "sleep_as_android"
    assert events[0].event_type == "sleep_tracking_started"


def test_duplicate_delivery_is_idempotent(server):
    # Client-stamped event: the dedupe ID is independent of receive time.
    body = {"event": "screen_on", "ts": "2026-06-13T22:15:03"}

    _, first = _request(server, "POST", f"/ingest/macrodroid/{TOKEN}", body)
    _, second = _request(server, "POST", f"/ingest/macrodroid/{TOKEN}", body)

    assert first == {"stored": True}
    assert second == {"stored": False}
    assert len(_stored(server)) == 1


def test_phone_identifies_native_t3_by_package_and_bounds_reading(server):
    from personal_telegram_bot.providers.phone_usage import phone_hours_for_date

    def send(stamp, **fields):
        status, body = _request(server, "POST", f"/ingest/phone/{TOKEN}", {"ts": stamp, **fields})
        assert status == 200
        return body["stored"]

    native = {"app": "Localized name", "package": "com.t3tools.t3code"}
    assert send("2026-12-28T10:00:00Z", event="app_foreground", **native, url="https://example.org/private")
    assert send("2026-12-28T10:15:00Z", app="Chrome", package="com.android.chrome")
    assert not send("2026-12-28T10:00:00Z", **native)
    assert send("2026-12-28T10:20:00Z", **native)
    assert send("2026-12-28T10:22:00Z", event="screen_off", **native)

    assert "url" not in _stored(server)[0].payload
    db = LifeEventsDB(server.db_path)
    try:
        hours = phone_hours_for_date(db, date(2026, 12, 28), ZoneInfo("UTC"))
    finally:
        db.close()
    assert hours == {10: {"T3 Code": 17 * 60, "Chrome": 5 * 60}}


def test_rapid_screen_off_ends_phone_time_even_with_reordered_delivery(server):
    from personal_telegram_bot.providers.phone_usage import phone_hours_for_date

    def send(stamp, **fields):
        payload = {"ts": f"2026-12-28T{stamp}", **fields}
        status, body = _request(server, "POST", f"/ingest/phone/{TOKEN}", payload)
        assert status == 200
        return body["stored"]

    # Losing the second screen-off would count nearly 55 minutes of locked time.
    assert send("02:00:00Z", event="screen_off")
    assert send("02:00:00.950Z", event="screen_off")
    assert send("02:00:00.600Z", app="T3 Code", package="com.t3tools.t3code")
    assert send("02:00:00.325Z", event="screen_on")
    assert not send("10:00:00.950000+08:00", event="screen_off")
    assert send("02:55:00Z", event="screen_on")

    db = LifeEventsDB(server.db_path)
    try:
        hours = phone_hours_for_date(db, date(2026, 12, 28), ZoneInfo("UTC"))
    finally:
        db.close()
    assert hours == {2: {"T3 Code": 0.35}}


def test_owntracks_transition_stored_and_returns_array(server):
    status, body = _request(
        server,
        "POST",
        f"/ingest/owntracks/{TOKEN}",
        {"_type": "transition", "event": "enter", "desc": "Office", "tst": 1718340000},
    )

    assert status == 200
    assert body == []
    events = _stored(server)
    assert len(events) == 1
    assert events[0].source == "owntracks"
    assert events[0].event_type == "place_enter"
    assert events[0].state == "Office"


def test_owntracks_regionless_ping_accepted_but_not_stored(server):
    status, body = _request(
        server,
        "POST",
        f"/ingest/owntracks/{TOKEN}",
        {"_type": "location", "lat": 1.0, "lon": 2.0, "tst": 1718337600},
    )

    assert status == 200
    assert body == []
    assert _stored(server) == []


def test_bad_json_is_400(server):
    status, _ = _request(server, "POST", f"/ingest/saa/{TOKEN}", raw_body="{not json")

    assert status == 400
    assert _stored(server) == []


def test_missing_event_field_is_400(server):
    status, _ = _request(server, "POST", f"/ingest/saa/{TOKEN}", {"value1": "x"})

    assert status == 400
    assert _stored(server) == []


def test_healthz(server):
    status, body = _request(server, "GET", "/healthz")

    assert status == 200
    assert body == {"status": "ok"}


def test_redact_token_hides_secret():
    assert TOKEN not in redact_token(f"/ingest/saa/{TOKEN}")
    assert "<token>" in redact_token(f"/ingest/saa/{TOKEN}")
    line = f'"POST /ingest/saa/{TOKEN} HTTP/1.1" 200 -'
    assert TOKEN not in redact_token(line)
    assert redact_token("/healthz") == "/healthz"


@pytest.fixture
def wake_server(tmp_path):
    calls = []
    # Open the gate fully: these tests exercise the trigger wiring, not the
    # time window, and must not flake when the suite runs outside 7–11am.
    with _running_server(
        tmp_path, on_wake=lambda: calls.append(1), wake_gate_hour=0, wake_gate_hour_end=24
    ) as srv:
        srv.wake_calls = calls
        yield srv


def test_stop_tracking_fires_wake(wake_server):
    _request(wake_server, "POST", f"/ingest/saa/{TOKEN}", {"event": "sleep_tracking_stopped"})

    assert len(wake_server.wake_calls) == 1


def test_alarm_dismiss_fires_wake(wake_server):
    _request(wake_server, "POST", f"/ingest/saa/{TOKEN}", {"event": "alarm_alert_dismiss"})

    assert len(wake_server.wake_calls) == 1


def test_sleep_start_does_not_fire_wake(wake_server):
    _request(wake_server, "POST", f"/ingest/saa/{TOKEN}", {"event": "sleep_tracking_started"})

    assert wake_server.wake_calls == []


def test_screen_event_does_not_fire_wake(wake_server):
    _request(
        wake_server, "POST", f"/ingest/macrodroid/{TOKEN}", {"event": "screen_on"}
    )

    assert wake_server.wake_calls == []


def test_bad_token_does_not_fire_wake(wake_server):
    _request(wake_server, "POST", "/ingest/saa/wrong", {"event": "sleep_tracking_stopped"})

    assert wake_server.wake_calls == []


SGT = ZoneInfo("Asia/Singapore")


def _saa_event(kind, when):
    return LifeEvent(source="sleep_as_android", event_type=kind, observed_at=when)


def test_wake_floor_is_inclusive():
    e = _saa_event("alarm_alert_dismiss", datetime(2026, 6, 16, 7, 0, tzinfo=SGT))
    assert wake_should_fire(e, SGT, 7, 11)


def test_wake_blocked_before_floor():
    e = _saa_event("sleep_tracking_stopped", datetime(2026, 6, 16, 3, 0, tzinfo=SGT))
    assert not wake_should_fire(e, SGT, 7, 11)


def test_wake_predawn_alarm_dismiss_blocked():
    e = _saa_event("alarm_alert_dismiss", datetime(2026, 6, 16, 5, 0, tzinfo=SGT))
    assert not wake_should_fire(e, SGT, 7, 11)


def test_wake_ceiling_is_exclusive():
    e = _saa_event("sleep_tracking_stopped", datetime(2026, 6, 16, 11, 0, tzinfo=SGT))
    assert not wake_should_fire(e, SGT, 7, 11)


def test_wake_gate_uses_local_tz_not_naive_utc():
    # 22:30 UTC == 06:30 SGT (+8): below the 7am floor once converted, so blocked.
    early = _saa_event(
        "sleep_tracking_stopped", datetime(2026, 6, 16, 22, 30, tzinfo=timezone.utc)
    )
    assert not wake_should_fire(early, SGT, 7, 11)
    # 00:30 UTC == 08:30 SGT: inside the window.
    inside = _saa_event(
        "sleep_tracking_stopped", datetime(2026, 6, 16, 0, 30, tzinfo=timezone.utc)
    )
    assert wake_should_fire(inside, SGT, 7, 11)


@pytest.fixture
def gated_wake_server(tmp_path):
    # Keep the gate closed regardless of the wall clock.
    calls = []
    with _running_server(
        tmp_path, on_wake=lambda: calls.append(1), wake_gate_hour=0, wake_gate_hour_end=0
    ) as srv:
        srv.wake_calls = calls
        yield srv


def test_gate_blocks_live_stop_but_still_stores(gated_wake_server):
    _request(
        gated_wake_server, "POST", f"/ingest/saa/{TOKEN}", {"event": "sleep_tracking_stopped"}
    )

    assert gated_wake_server.wake_calls == []
    # The sleep reducer still needs this stop to close its interval.
    assert len(_stored(gated_wake_server)) == 1
