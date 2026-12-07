import json
from datetime import datetime
from subprocess import CompletedProcess
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from personal_telegram_bot.cli import FAILURE_ALERT_WINDOW_HOURS, failure_window_key


def test_pr_worker_alert_rearms_after_successful_monitor_run(tmp_path, monkeypatch):
    from personal_telegram_bot import cli

    cfg = SimpleNamespace(db_path=tmp_path / "bot.db", tz=ZoneInfo("UTC"))
    args = SimpleNamespace(unit="pr-maintenance-health.service", dry_run=False, force=False)
    monkeypatch.setenv("MONITOR_INVOCATION_ID", "a" * 32)
    sent = []
    monkeypatch.setattr(cli, "_deliver", lambda _cfg, text, _dry_run: sent.append(text))
    monkeypatch.setattr(cli.socket, "gethostname", lambda: "sleeper-service")
    failure_time = 2_500_000
    recoveries = [(1_000_000, "success-1")]

    def journal(argv, **_kwargs):
        if f"_SYSTEMD_INVOCATION_ID={'a' * 32}" in argv:
            message = json.dumps({"paging_issue_codes": ["worker_transport_failures"]})
            output = json.dumps({"MESSAGE": message, "__REALTIME_TIMESTAMP": str(failure_time)}) if "json" in argv else message
            return CompletedProcess(argv, 0, stdout=output)
        assert "JOB_RESULT=done" in argv
        until = next((arg.removeprefix("--until=@") for arg in argv if arg.startswith("--until=@")), None)
        cursor = next(cursor for at, cursor in reversed(recoveries) if until is None or at / 1e6 <= float(until))
        return CompletedProcess(argv, 0, stdout=json.dumps({"__CURSOR": cursor}))

    monkeypatch.setattr("subprocess.run", journal)
    assert cli.send_failure(cfg, args) == 0
    assert len(sent) == 1
    recoveries.append((3_000_000, "success-2"))
    assert cli.send_failure(cfg, args) == 0  # Late delivery of the old failure.
    assert len(sent) == 1
    failure_time = 4_000_000
    assert cli.send_failure(cfg, args) == 0
    assert len(sent) == 2
    assert all("worker unreachable" in text and "contents-may-differ" in text for text in sent)


def test_pr_monitor_uses_generic_alert_for_mixed_failures(tmp_path, monkeypatch, capsys):
    from personal_telegram_bot import cli

    cfg = SimpleNamespace(db_path=tmp_path / "bot.db", tz=ZoneInfo("UTC"))
    args = SimpleNamespace(unit="pr-maintenance-health.service", dry_run=True, force=False)
    monkeypatch.setenv("MONITOR_INVOCATION_ID", "a" * 32)
    message = json.dumps({"paging_issue_codes": ["worker_transport_failures", "other_failure"]})
    report = json.dumps({"MESSAGE": message, "__REALTIME_TIMESTAMP": "2500000"})
    monkeypatch.setattr("subprocess.run", lambda argv, **_: CompletedProcess(argv, 0, stdout=report))

    assert cli.send_failure(cfg, args) == 0
    assert "journalctl -u pr-maintenance-health.service" in capsys.readouterr().out


def test_missing_recovery_history_does_not_silence_worker_failure(tmp_path, monkeypatch):
    from personal_telegram_bot import cli

    cfg = SimpleNamespace(db_path=tmp_path / "bot.db", tz=ZoneInfo("UTC"))
    args = SimpleNamespace(unit="pr-maintenance-health.service", dry_run=False, force=False)
    cli.StateDB(cfg.db_path).record_sent("unit-failure", f"{args.unit}/worker-outage/no-prior-success", 101)
    monkeypatch.setenv("MONITOR_INVOCATION_ID", "a" * 32)
    report = json.dumps({
        "MESSAGE": json.dumps({"paging_issue_codes": ["worker_transport_failures"]}),
        "__REALTIME_TIMESTAMP": "2500000",
    })

    def journal(argv, **_kwargs):
        return CompletedProcess(argv, 0, stdout="" if "JOB_RESULT=done" in argv else report)

    sent = []
    monkeypatch.setattr("subprocess.run", journal)
    monkeypatch.setattr(cli, "_deliver", lambda _cfg, text, _dry_run: sent.append(text))
    assert cli.send_failure(cfg, args) == 0
    assert cli.send_failure(cfg, args) == 0
    assert len(sent) == 1
    assert f"journalctl -u {args.unit}" in sent[0]


def test_same_window_same_key():
    a = failure_window_key("dotfiles-sync.service", datetime(2026, 6, 11, 13, 0))
    b = failure_window_key("dotfiles-sync.service", datetime(2026, 6, 11, 13, 40))
    assert a == b


def test_next_window_differs():
    a = failure_window_key("dotfiles-sync.service", datetime(2026, 6, 11, 13, 0))
    b = failure_window_key(
        "dotfiles-sync.service",
        datetime(2026, 6, 11, 13 + FAILURE_ALERT_WINDOW_HOURS, 0),
    )
    assert a != b


def test_key_scoped_per_unit():
    now = datetime(2026, 6, 11, 13, 0)
    assert failure_window_key("a.service", now) != failure_window_key("b.service", now)


def test_day_boundary_differs():
    a = failure_window_key("a.service", datetime(2026, 6, 11, 1, 0))
    b = failure_window_key("a.service", datetime(2026, 6, 12, 1, 0))
    assert a != b


def test_failure_preview_uses_local_host_without_fetching_logs(tmp_path, monkeypatch, capsys):
    import subprocess
    from dataclasses import replace
    from unittest.mock import Mock

    from personal_telegram_bot import cli
    from personal_telegram_bot.config import Config

    cfg = replace(Config.from_env({
        "TELEGRAM_BOT_TOKEN": "fake-token", "TELEGRAM_DEFAULT_CHAT_ID": "1",
    }), db_path=tmp_path / "state.sqlite3")
    monkeypatch.setattr(Config, "from_env", lambda: cfg)
    monkeypatch.setattr(cli.socket, "gethostname", lambda: "test-host")

    no_journal = Mock(side_effect=AssertionError("a notification must not read private logs"))
    monkeypatch.setattr(subprocess, "run", no_journal)
    assert cli.main(["send", "failure", "--unit", "example.service", "--dry-run"]) == 0
    no_journal.assert_not_called()
    assert capsys.readouterr().out == (
        "example.service failed on test-host\n\n"
        "Logs:\njournalctl -u example.service -n 50 --no-pager\n"
    )
