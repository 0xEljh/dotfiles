from datetime import datetime
from zoneinfo import ZoneInfo

import personal_telegram_bot.digests as digests
from bot_test_helpers import capture_sends, make_config
from personal_telegram_bot.life_events import LifeEvent, LifeEventsDB, normalize_saa
from personal_telegram_bot.providers import notion_todos

TZ = ZoneInfo("Asia/Singapore")
NOW = datetime(2026, 6, 14, 9, 30, tzinfo=TZ)


def _cfg(tmp_path, **overrides):
    return make_config(tmp_path, notion_token="ntn", bread_datasource_id="ds", **overrides)


def test_delivers_once_then_dedupes(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    sent = capture_sends(monkeypatch)
    monkeypatch.setattr(notion_todos, "fetch_due_tasks", lambda *a, **k: ([], []))

    first = digests.deliver_morning_digest(cfg, trigger="wake", now=NOW)
    second = digests.deliver_morning_digest(cfg, trigger="timer", now=NOW)

    assert first is True
    assert second is False
    assert len(sent) == 1


def test_includes_sleep_line_when_available(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    life = LifeEventsDB(cfg.life_db_path)
    life.insert(
        normalize_saa({"event": "sleep_tracking_started"}, datetime(2026, 6, 13, 23, 48, tzinfo=TZ))
    )
    life.insert(
        normalize_saa({"event": "sleep_tracking_stopped"}, datetime(2026, 6, 14, 7, 21, tzinfo=TZ))
    )
    life.close()
    sent = capture_sends(monkeypatch)
    monkeypatch.setattr(notion_todos, "fetch_due_tasks", lambda *a, **k: ([], []))

    digests.deliver_morning_digest(cfg, trigger="wake", now=NOW)

    assert len(sent) == 1
    assert "Sleep: 7h33m" in sent[0]


def test_digest_sends_even_without_sleep_data(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    sent = capture_sends(monkeypatch)
    monkeypatch.setattr(notion_todos, "fetch_due_tasks", lambda *a, **k: ([], []))

    assert digests.deliver_morning_digest(cfg, trigger="timer", now=NOW) is True
    assert "Sleep:" not in sent[0]


def test_dry_run_does_not_record_or_send(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    sent = capture_sends(monkeypatch)
    monkeypatch.setattr(notion_todos, "fetch_due_tasks", lambda *a, **k: ([], []))

    digests.deliver_morning_digest(cfg, trigger="timer", dry_run=True, now=NOW)
    result = digests.deliver_morning_digest(cfg, trigger="timer", now=NOW)

    assert result is True
    assert len(sent) == 1


EVENING = datetime(2026, 6, 28, 22, 30, tzinfo=TZ)


def _home_event(when: datetime) -> LifeEvent:
    return LifeEvent(
        source="owntracks",
        event_type="place_present",
        observed_at=when,
        state="Home",
        payload={"value1": "Home"},
    )


def _ta_cfg(tmp_path):
    # No Time-Accountant secret → the deep-link resolver short-circuits to the
    # static URL with no network call.
    return _cfg(tmp_path, time_accounting_url="https://ta.example/db")


def test_standdown_fires_at_home_then_dedupes(tmp_path, monkeypatch):
    cfg = _ta_cfg(tmp_path)
    life = LifeEventsDB(cfg.life_db_path)
    life.insert(_home_event(datetime(2026, 6, 28, 21, 40, tzinfo=TZ)))
    life.close()
    sent = capture_sends(monkeypatch)

    first = digests.deliver_evening_standdown(cfg, trigger="timer", now=EVENING)
    second = digests.deliver_evening_standdown(cfg, trigger="timer", now=EVENING)

    assert first is True and second is False
    assert len(sent) == 1
    assert "Standdown" in sent[0]
    assert "https://ta.example/db" in sent[0]


def test_standdown_skipped_when_away(tmp_path, monkeypatch):
    cfg = _ta_cfg(tmp_path)
    sent = capture_sends(monkeypatch)

    assert digests.deliver_evening_standdown(cfg, trigger="timer", now=EVENING) is False
    assert sent == []


def test_standdown_skipped_outside_window(tmp_path, monkeypatch):
    cfg = _ta_cfg(tmp_path)
    life = LifeEventsDB(cfg.life_db_path)
    life.insert(_home_event(datetime(2026, 6, 28, 13, 45, tzinfo=TZ)))
    life.close()
    sent = capture_sends(monkeypatch)

    afternoon = datetime(2026, 6, 28, 14, 0, tzinfo=TZ)
    assert digests.deliver_evening_standdown(cfg, trigger="timer", now=afternoon) is False
    assert sent == []


def test_standdown_force_bypasses_gate_and_dedupe(tmp_path, monkeypatch):
    cfg = _ta_cfg(tmp_path)
    sent = capture_sends(monkeypatch)

    afternoon = datetime(2026, 6, 28, 14, 0, tzinfo=TZ)
    result = digests.deliver_evening_standdown(cfg, trigger="manual", force=True, now=afternoon)

    assert result is True
    assert len(sent) == 1
