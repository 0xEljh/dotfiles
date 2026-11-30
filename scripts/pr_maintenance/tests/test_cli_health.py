import fcntl
import json
import select
import shlex
import sqlite3
import stat
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from pr_maintenance import cli
from pr_maintenance.common import STAGES
from pr_maintenance.config import load
from pr_maintenance.coordinator import Coordinator
from pr_maintenance.reporting import Outbox
from test_coordinator import pr


@pytest.fixture
def ledger(tmp_path):
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({
        "database": str(tmp_path / "coordinator.sqlite3"),
        "execution_enabled": True,
        "rollout_acknowledged": True,
        "allow_repositories": ["EigenformAI/test"],
        "models": {stage: "provider/model" for stage in (*STAGES, "review")},
        "agents": {stage: stage for stage in (*STAGES, "review")},
        "report_command": ["not-used"],
    }))
    config = load(config_path)
    at = time.time()
    coordinator = Coordinator(config["database"], config, now=lambda: at)
    coordinator.enable(500)
    coordinator.db.execute("INSERT INTO meta VALUES ('last_tick', ?)", (str(at),))
    outbox = Outbox(coordinator.db, now=lambda: at)
    try:
        yield config_path, coordinator, outbox, at
    finally:
        coordinator.db.close()


def health(config_path, monkeypatch, capsys, *, monitor=False):
    delivered = []
    monkeypatch.setattr(cli, "_sender", lambda config: lambda text: delivered.append(text) or 1)
    result = cli.main(["--config", str(config_path), "health", *(["--monitor"] if monitor else [])])
    output = capsys.readouterr()
    assert output.err == ""
    return result, json.loads(output.out), delivered


def add_attempt(coordinator, state="running", pr_id=100):
    coordinator.observe(pr(pr_id, ref=f"feature-{pr_id}", number=pr_id), 1000)
    spec = coordinator.claim(pr_id)
    coordinator.accept_status(spec["attempt_id"], {
        "state": state, "quiescent": False, "publication_state": "not_published",
        "error": "private raw reason and diff ghp_" + "x" * 30,
    })
    return spec["attempt_id"]


def test_scheduled_health_notices_held_pr_without_paging(ledger, monkeypatch, capsys):
    config_path, coordinator, _, at = ledger
    attempt = add_attempt(coordinator, "inspection_required")
    sent = []
    monkeypatch.setattr(cli, "_sender", lambda config: lambda text: sent.append(text) or 1)
    assert cli.main(["--config", str(config_path), "health"]) == 1
    assert not sent
    capsys.readouterr()
    for check_time in (at, at + 3600):
        monkeypatch.setattr(cli.time, "time", lambda: check_time)
        coordinator.db.execute("UPDATE meta SET value=? WHERE key='last_tick'", (str(check_time),))
        assert cli.main(["--config", str(config_path), "health", "--monitor"]) == 0
        output = capsys.readouterr()
        assert output.err == ""
        status = json.loads(output.out)
        assert status["healthy"] is False and status["paging_issue_codes"] == []
    assert len(sent) == 1
    assert all(field in sent[0] for field in ("EigenformAI/test #100", "Deep modules", attempt, "status"))
    assert "private raw reason" not in sent[0] and "ghp_" not in sent[0]


def test_cancellation_escalates_after_regular_observations_not_attempt_age(ledger, monkeypatch, capsys):
    config_path, coordinator, _, at = ledger
    add_attempt(coordinator, "cancel_requested")
    coordinator.db.execute("UPDATE attempts SET created_at=?", (at - 86400,))
    for offset in (0, 1200, 1800, 2400, 3000, 3300):
        now = at + offset
        monkeypatch.setattr(cli.time, "time", lambda: now)
        coordinator.db.execute("UPDATE meta SET value=? WHERE key='last_tick'", (str(now),))
        code, result, sent = health(config_path, monkeypatch, capsys, monitor=True)
        assert code == 0 and result["pending_cancellations"] == 1
        assert result["stuck_cancellations"] == int(offset >= 3000)
        assert result["paging_issue_codes"] == []
        assert len(sent) == int(offset == 3000)
        if sent:
            assert "cancellation stuck · EigenformAI/test #100" in sent[0]


def test_monitor_prioritizes_liveness_when_sqlite_writer_is_busy(ledger, monkeypatch, capsys):
    config_path, coordinator, _, at = ledger
    add_attempt(coordinator, "inspection_required")
    coordinator.db.execute("UPDATE meta SET value=? WHERE key='last_tick'", (str(at - 1800),))
    with sqlite3.connect(coordinator.path) as writer:
        writer.execute("BEGIN IMMEDIATE")
        code, result, sent = health(config_path, monkeypatch, capsys, monitor=True)
        assert code == 1 and result["paging_issue_codes"] == ["stale_tick"]
        assert result["report_delivery"] == "deferred_database_busy" and not sent
        assert health(config_path, monkeypatch, capsys)[0] == 1
    code, result, sent = health(config_path, monkeypatch, capsys, monitor=True)
    assert code == 1 and result["report_delivery"] == "attempted" and len(sent) == 1


def test_worker_failure_threshold_keeps_manual_check_strict(ledger, monkeypatch, capsys):
    config_path, coordinator, _, _ = ledger
    for failures in (1, 2, 3):
        coordinator.db.execute("INSERT OR REPLACE INTO meta VALUES ('worker_pass_failures', ?)", (str(failures),))
        assert health(config_path, monkeypatch, capsys)[0] == 1
        code, result, sent = health(config_path, monkeypatch, capsys, monitor=True)
        assert code == int(failures == 3)
        assert result["issue_codes"] == ["worker_transport_failures"]
        assert result["paging_issue_codes"] == (["worker_transport_failures"] if failures == 3 else [])
        assert not sent


@pytest.mark.parametrize("malformed_response", [False, True])
def test_monitor_retains_notice_if_sender_cannot_validate(ledger, capsys, malformed_response):
    config_path, coordinator, outbox, _ = ledger
    add_attempt(coordinator, "inspection_required")
    config = json.loads(config_path.read_text())
    if malformed_response:
        config["report_command"] = [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'\\xff')"]
    else:
        del config["report_command"]
    config_path.write_text(json.dumps(config))
    assert cli.main(["--config", str(config_path), "health", "--monitor"]) == 0
    output = capsys.readouterr()
    assert output.err == ""
    assert json.loads(output.out)["report_delivery"] == "sender_unavailable"
    assert outbox.status()["pending_reports"] == 1


def test_strict_health_on_ledger_without_outbox(tmp_path, capsys):
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({"database": str(tmp_path / "ledger.sqlite3")}))
    config = load(config_path)
    coordinator = Coordinator(config["database"], config)
    try:
        assert cli.main(["--config", str(config_path), "health"]) == 1
        assert json.loads(capsys.readouterr().out)["issue_codes"] == ["stale_tick"]
        assert not coordinator.db.execute("SELECT 1 FROM sqlite_schema WHERE name='reports'").fetchone()
    finally:
        coordinator.db.close()


def test_strict_health_cannot_write_diagnostics_even_if_ledger_is_unreadable(ledger, capsys):
    config_path, coordinator, _, _ = ledger
    marker = "private-invalid-ledger-value"
    coordinator.db.execute("UPDATE meta SET value=? WHERE key='last_tick'", (marker,))
    for flags in ([], ["--monitor"]):
        assert cli.main(["--config", str(config_path), "health", *flags]) != 0
        output = capsys.readouterr()
        assert not output.out and marker not in output.err
        diagnostics = config_path.parent / "diagnostics"
        assert diagnostics.exists() == bool(flags)


def test_monitor_leaves_unattempted_parts_queued_when_delivery_is_slow(ledger, monkeypatch, capsys):
    config_path, coordinator, _, _ = ledger
    for pr_id in range(100, 106):
        add_attempt(coordinator, "inspection_required", pr_id)
    elapsed = 0

    def send(_text):
        nonlocal elapsed
        elapsed += 70
        return 123

    def validate(_config):
        nonlocal elapsed
        elapsed += 70
        return send

    monkeypatch.setattr(cli.time, "monotonic", lambda: elapsed)
    monkeypatch.setattr(cli, "_sender", validate)
    assert cli.main(["--config", str(config_path), "health", "--monitor"]) == 0
    assert json.loads(capsys.readouterr().out)["paging_issue_codes"] == []
    pending = coordinator.db.execute(
        "SELECT attempts FROM report_parts WHERE message_id IS NULL"
    ).fetchall()
    assert elapsed == 210 and len(pending) == 4 and all(row["attempts"] == 0 for row in pending)
    for expected_remaining in (2, 0):
        assert cli.main(["--config", str(config_path), "health", "--monitor"]) == 0
        assert json.loads(capsys.readouterr().out)["reports"]["pending_parts"] == expected_remaining + 2
        assert coordinator.db.execute(
            "SELECT COUNT(*) FROM report_parts WHERE message_id IS NULL"
        ).fetchone()[0] == expected_remaining


def test_tick_does_not_hold_operator_lock_while_sending(ledger, monkeypatch, capsys):
    from types import SimpleNamespace

    from pr_maintenance import github, service

    config_path, coordinator, outbox, at = ledger
    config = json.loads(config_path.read_text())
    config["execution_enabled"] = False
    config_path.write_text(json.dumps(config))
    monkeypatch.setattr(github, "GitHub", lambda config: SimpleNamespace(retry_at=at + 3600))
    monkeypatch.setattr(service.Service, "tick", lambda self: None)
    outbox.enqueue("existing-report", None, "A pending notice")
    lock = coordinator.path.with_suffix(".operator.lock")

    def send(_text):
        with lock.open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return 123

    monkeypatch.setattr(cli, "_sender", lambda config: send)
    assert cli.main(["--config", str(config_path), "tick"]) == 0
    assert json.loads(capsys.readouterr().out)["reports"]["pending_reports"] == 0


def test_sustained_worker_outage_and_ledger_hold_page_without_redundant_reports(ledger, monkeypatch, capsys):
    config_path, coordinator, _, at = ledger
    for pr_id in range(100, 108):
        add_attempt(coordinator, "cancel_requested", pr_id)
    coordinator.db.executemany("INSERT INTO meta VALUES (?, ?)", [
        ("worker_connect_failures", "106"), ("worker_retry_at", str(at + 900)),
        ("recovery_hold", "private recovery details ghp_" + "x" * 30),
    ])
    coordinator.db.execute("UPDATE attempts SET last_contact=?", (at - 86400,))
    monkeypatch.setattr(cli.time, "time", lambda: at)
    for _ in range(2):
        code, result, delivered = health(config_path, monkeypatch, capsys, monitor=True)
        assert code == 1
        assert result["healthy"] is False
        assert result["live"] is True
        assert result["ready"] is False
        assert set(result["issue_codes"]) == {"worker_transport_failures", "recovery_hold"}
        assert result["worker"]["transport_failures"] == 106
        assert result["worker"]["retry_at"] == at + 900
        assert result["worker"]["last_contact"] == at - 86400
        assert result["worker"]["contact_age"] == 86400
        assert result["held_attempts"] == 0
        assert result["pending_cancellations"] == 8
        assert result["recovery_hold"] is True
        assert "private" not in json.dumps(result)
        assert result["paging_issue_codes"] == ["worker_transport_failures", "recovery_hold"]
        assert delivered == []
    assert coordinator.db.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 0


@pytest.mark.parametrize("state", ["inspection_required", "deadline_exceeded", "publication_unknown"])
def test_unresolved_attempt_states_degrade_readiness(ledger, monkeypatch, capsys, state):
    config_path, coordinator, _, _ = ledger
    add_attempt(coordinator, state)
    code, result, _ = health(config_path, monkeypatch, capsys)
    assert code == 1
    assert result["live"] is True and result["ready"] is False
    assert result["issue_codes"] == [state]
    assert result["attempt_issues"] == {state: 1}
    assert result["held_attempts"] == 1


def test_coordinator_side_hold_is_not_hidden_by_running_worker_state(ledger, monkeypatch, capsys):
    config_path, coordinator, _, _ = ledger
    add_attempt(coordinator)
    coordinator.db.execute("UPDATE stages SET state='deadline_exceeded' WHERE active_attempt_id IS NOT NULL")
    code, result, _ = health(config_path, monkeypatch, capsys)
    assert code == 1
    assert result["issue_codes"] == ["deadline_exceeded"]
    assert result["held_attempts"] == 1


@pytest.mark.parametrize("source", ["worker", "stage", "merged", "closed", "operator", "all"])
def test_pending_cancellation_is_informational_without_releasing_ownership(ledger, monkeypatch, capsys, source):
    config_path, coordinator, outbox, _ = ledger
    add_attempt(coordinator, "cancel_requested" if source in {"worker", "all"} else "running")
    if source == "stage":
        coordinator.db.execute("UPDATE stages SET state='cancel_requested' WHERE active_attempt_id IS NOT NULL")
    elif source in {"merged", "closed", "all"}:
        closed = pr(ref="feature-100", number=100)
        closed.update(state="closed", merged=source != "closed")
        coordinator.observe(closed)
    elif source == "operator":
        coordinator.control("cancel", 100, reason="Human takes over")
    before = coordinator.status()
    stages = list(coordinator.db.execute("SELECT * FROM stages"))

    code, result, delivered = health(config_path, monkeypatch, capsys)

    assert code == 0
    assert result["healthy"] is True and result["live"] is True and result["ready"] is True
    assert result["issue_codes"] == [] and result["attempt_issues"] == {}
    assert result["held_attempts"] == 0 and result["pending_cancellations"] == 1
    assert delivered == [] and outbox.status()["pending_reports"] == 0
    assert coordinator.db.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 0
    assert coordinator.status() == before
    assert list(coordinator.db.execute("SELECT * FROM stages")) == stages
    assert "private" not in json.dumps(result) and "ghp_" not in json.dumps(result)


def test_terminal_attempt_is_not_a_pending_cancellation(ledger, monkeypatch, capsys):
    config_path, coordinator, _, _ = ledger
    attempt = add_attempt(coordinator)
    coordinator.accept_status(attempt, {"state": "cancelled", "quiescent": True, "publication_state": "not_published"})
    coordinator.db.execute("UPDATE workflows SET lifecycle_state='cancel_requested'")
    code, result, _ = health(config_path, monkeypatch, capsys)
    assert code == 0 and result["pending_cancellations"] == 0


@pytest.mark.parametrize("failure", ["inspection_required", "deadline_exceeded", "publication_unknown"])
def test_pending_cancellation_does_not_hide_independent_attempt_failure(ledger, monkeypatch, capsys, failure):
    config_path, coordinator, _, _ = ledger
    add_attempt(coordinator, failure)
    coordinator.control("cancel", 100, reason="Human takes over")
    code, result, delivered = health(config_path, monkeypatch, capsys)
    assert code == 1 and result["healthy"] is False and result["ready"] is False
    assert result["issue_codes"] == [failure]
    assert result["attempt_issues"] == {failure: 1}
    assert result["held_attempts"] == 1 and result["pending_cancellations"] == 1
    assert delivered == []


@pytest.mark.parametrize("terminal", [False, True])
def test_deadline_failure_survives_worker_cancellation_acknowledgement(ledger, monkeypatch, capsys, terminal):
    from pr_maintenance.service import Service

    config_path, coordinator, outbox, at = ledger
    finished = add_attempt(coordinator)
    prior = {"attempt_id": finished, "spec_hash": coordinator.attempt(finished)["spec_hash"],
             "state": "noop", "quiescent": True, "publication_state": "not_published"}
    coordinator.accept_status(finished, prior)
    attempt = coordinator.claim(100)["attempt_id"]
    running = {"attempt_id": attempt, "spec_hash": coordinator.attempt(attempt)["spec_hash"],
               "state": "running", "quiescent": False, "publication_state": "not_published",
               "started_at": at - coordinator.config["stage_deadline"] - 1}

    class Worker:
        status = running

        def request(self, operation, *args, **kwargs):
            if operation == "collect":
                return {"ledger_id": "fixture", "attempts": [prior, self.status]}
            assert operation == "cancel" and args == (attempt,)
            self.status = running | {"state": "cancelled" if terminal else "cancel_requested",
                                     "quiescent": terminal}
            return self.status

    monkeypatch.setattr(Service, "scan", lambda _: set())
    coordinator.db.execute("INSERT INTO meta VALUES ('baseline_complete', '1')")
    worker = Worker()
    service = Service(coordinator, None, worker, outbox, now=lambda: at)
    service.tick()
    service.tick()
    assert coordinator.attempt(attempt)["state"] == worker.status["state"]
    code, result, _ = health(config_path, monkeypatch, capsys)
    assert code == 1 and result["ready"] is False
    assert result["issue_codes"] == ["deadline_exceeded"]
    assert result["attempt_issues"] == {"deadline_exceeded": 1}
    assert result["held_attempts"] == 1 and result["pending_cancellations"] == int(not terminal)
    code, result, notices = health(config_path, monkeypatch, capsys, monitor=True)
    assert code == 0 and not result["paging_issue_codes"]
    assert sum("exceeded its deadline" in notice and attempt in notice for notice in notices) == 1
    assert health(config_path, monkeypatch, capsys, monitor=True)[2] == []
    if terminal:
        pull_request = coordinator.workflow(100)["pr"]
        coordinator.observe(pull_request | {"draft": True})
        coordinator.observe(pull_request | {"draft": False})
        assert coordinator.claim(100) is None
        assert health(config_path, monkeypatch, capsys)[1]["issue_codes"] == ["deadline_exceeded"]
        coordinator.control("resume", 100, reason="Deadline inspected")
        assert health(config_path, monkeypatch, capsys)[0] == 0


@pytest.mark.parametrize("publication", ["unknown", "push_in_flight"])
def test_cancellation_does_not_hide_uncertain_publication(ledger, monkeypatch, capsys, publication):
    config_path, coordinator, _, _ = ledger
    attempt = add_attempt(coordinator, "cancel_requested")
    coordinator.accept_status(attempt, {"state": "cancel_requested", "quiescent": False, "publication_state": publication})
    code, result, _ = health(config_path, monkeypatch, capsys)
    assert code == 1 and result["healthy"] is False
    assert result["issue_codes"] == ["publication_unknown"]
    assert result["attempt_issues"] == {"publication_unknown": 1}
    assert result["held_attempts"] == 1 and result["pending_cancellations"] == 1


def test_ordinary_publication_in_flight_is_not_a_cancellation_failure(ledger, monkeypatch, capsys):
    config_path, coordinator, _, _ = ledger
    attempt = add_attempt(coordinator)
    coordinator.accept_status(attempt, {"state": "running", "quiescent": False, "publication_state": "push_in_flight"})
    code, result, _ = health(config_path, monkeypatch, capsys)
    assert code == 0 and result["pending_cancellations"] == 0


@pytest.mark.parametrize("execution_enabled", [False, True])
def test_disabled_execution_or_ordinary_running_work_is_healthy(ledger, monkeypatch, capsys, execution_enabled):
    config_path, coordinator, _, at = ledger
    supplied = json.loads(config_path.read_text())
    supplied["execution_enabled"] = execution_enabled
    config_path.write_text(json.dumps(supplied))
    if execution_enabled:
        add_attempt(coordinator)
    else:
        coordinator.db.execute("INSERT INTO meta VALUES ('worker_connect_failures', '106')")
    before = coordinator.db.execute("SELECT MAX(last_contact) FROM attempts").fetchone()[0]
    code, result, delivered = health(config_path, monkeypatch, capsys)
    assert code == 0
    assert result["healthy"] is True and result["live"] is True and result["ready"] is True
    assert result["issue_codes"] == [] and result["held_attempts"] == 0
    assert result["execution_enabled"] is execution_enabled
    assert result["worker"]["last_contact"] == before
    assert coordinator.meta("last_tick") == str(at)
    assert coordinator.db.execute("SELECT MAX(last_contact) FROM attempts").fetchone()[0] == before
    assert delivered == []


def test_stale_tick_is_liveness_failure_not_invented_worker_failure(ledger, monkeypatch, capsys):
    config_path, coordinator, _, at = ledger
    coordinator.db.execute("UPDATE meta SET value=? WHERE key='last_tick'", (str(at - 1800),))
    code, result, delivered = health(config_path, monkeypatch, capsys, monitor=True)
    assert code == 1 and result["healthy"] is False
    assert result["live"] is False and result["ready"] is True
    assert result["issue_codes"] == ["stale_tick"]
    assert result["paging_issue_codes"] == ["stale_tick"]
    assert result["worker"]["last_contact"] is None
    assert delivered == []


def test_stale_pending_report_degrades_snapshot_even_if_delivery_then_succeeds(ledger, monkeypatch, capsys):
    config_path, coordinator, outbox, at = ledger
    outbox.enqueue("previous-report", None, "An existing private report")
    coordinator.db.execute("UPDATE reports SET created_at=?", (at - 1800,))
    code, result, delivered = health(config_path, monkeypatch, capsys, monitor=True)
    assert code == 1 and result["live"] is True and result["ready"] is False
    assert result["issue_codes"] == ["stale_pending_reports"]
    assert result["reports"]["oldest_pending_age"] >= 1800
    assert delivered == ["An existing private report"]
    assert outbox.status()["pending_reports"] == 0


def test_monitor_enqueues_under_tick_operator_lock(ledger, tmp_path, monkeypatch, capsys):
    config_path, coordinator, outbox, _ = ledger
    add_attempt(coordinator, "inspection_required")
    lock = Path(coordinator.path).with_suffix(".operator.lock")
    holder = subprocess.Popen([
        sys.executable, "-c",
        "import fcntl, sys; stream=open(sys.argv[1], 'a'); "
        "fcntl.flock(stream, fcntl.LOCK_EX); print('locked', flush=True); sys.stdin.read()",
        str(lock),
    ], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "locked"
        code, result, delivered = health(config_path, monkeypatch, capsys, monitor=True)
        assert code == 0 and result["report_delivery"] == "attempted"
        assert len(delivered) == 1 and "needs inspection" in delivered[0]
        assert outbox.status()["pending_reports"] == 0
        assert coordinator.db.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 1
    finally:
        holder.communicate(timeout=2)


@pytest.mark.parametrize("phase", ["validation", "delivery"])
@pytest.mark.parametrize("tick_fails", [False, True])
def test_slow_health_sender_does_not_block_tick_or_allow_a_second_sender(ledger, tmp_path, phase, tick_fails):
    config_path, coordinator, outbox, _ = ledger
    coordinator.db.execute("INSERT INTO meta VALUES ('worker_connect_failures', '106')")
    outbox.enqueue("already-pending", None, "Retained report")
    sent = tmp_path / "health-sent"
    duplicate = tmp_path / "duplicate-send"
    root = Path(__file__).resolve().parents[1]
    health_script = textwrap.dedent("""
        import sys
        from pathlib import Path
        from pr_maintenance import cli

        def wait():
            print('in-flight', flush=True)
            sys.stdin.read()

        def sender(config):
            if sys.argv[3] == 'validation':
                wait()
            def send(text):
                if sys.argv[3] == 'delivery' and not Path(sys.argv[2]).exists():
                    wait()
                with Path(sys.argv[2]).open('a') as stream:
                    stream.write(text + '\\n')
                return 1
            return send

        cli._sender = sender
        raise SystemExit(cli.main(['--config', sys.argv[1], 'health', '--monitor']))
    """)
    tick_script = textwrap.dedent("""
        import sys
        from pathlib import Path
        from types import SimpleNamespace
        from pr_maintenance import cli, github, service, transport

        def send(text):
            Path(sys.argv[2]).write_text(text)
            return 99

        class Tick:
            def __init__(self, coordinator, github, worker, outbox):
                self.outbox = outbox
            def tick(self):
                if sys.argv[3] == 'True':
                    raise RuntimeError('private tick failure')
            def notice(self, *args):
                self.outbox.enqueue(*args)

        cli._sender = lambda config: send
        github.GitHub = lambda config: SimpleNamespace(retry_at=0)
        transport.SSHWorker = lambda config: None
        service.Service = Tick
        raise SystemExit(cli.main(['--config', sys.argv[1], 'tick']))
    """)
    health_process = subprocess.Popen([
        sys.executable, "-c", health_script, str(config_path), str(sent), phase,
    ], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=root)
    try:
        assert select.select([health_process.stdout], [], [], 2)[0], "health sender did not start"
        assert health_process.stdout.readline().strip() == "in-flight"
        # Model a send that has outlived the outbox's retry backoff, without sleeping.
        coordinator.db.execute("UPDATE report_parts SET next_attempt=0 WHERE message_id IS NULL")
        started = time.monotonic()
        try:
            tick = subprocess.run([
                sys.executable, "-c", tick_script, str(config_path), str(duplicate), str(tick_fails),
            ], capture_output=True, text=True, timeout=2, cwd=root)
        except subprocess.TimeoutExpired:
            pytest.fail("slow health sender prevented tick from acquiring the operator lock")
        assert time.monotonic() - started < 2
        assert tick.returncode == int(tick_fails), tick.stderr
        assert "private tick failure" not in tick.stderr
        if not tick_fails:
            assert json.loads(tick.stdout)["tick"] == "complete"
        assert not duplicate.exists(), "tick ran a second sender while health was in flight"
        second_health = subprocess.run([
            sys.executable, "-c",
            "import sys; from pathlib import Path; from pr_maintenance import cli; "
            "cli._sender=lambda config: Path(sys.argv[2]).write_text('unexpected validation'); "
            "raise SystemExit(cli.main(['--config', sys.argv[1], 'health', '--monitor']))",
            str(config_path), str(duplicate),
        ], capture_output=True, text=True, timeout=2, cwd=root)
        assert second_health.returncode == 1, second_health.stderr
        assert json.loads(second_health.stdout)["report_delivery"] == "skipped_delivery_busy"
        assert not duplicate.exists(), "another health command bypassed the delivery lock"
    finally:
        output, errors = health_process.communicate(timeout=2)
    assert health_process.returncode == 1, errors
    assert json.loads(output)["report_delivery"] == "attempted"
    assert sent.read_text().count("Retained report") == 1


def test_unexpected_cli_error_retains_private_traceback_and_only_prints_reference(ledger, monkeypatch, capsys, caplog):
    config_path, _, _, _ = ledger
    secret = "ghp_" + "x" * 30

    def fail(*args, **kwargs):
        raise RuntimeError("private upstream payload " + secret)

    monkeypatch.setattr(cli, "Coordinator", fail)
    assert cli.main(["--config", str(config_path), "status"]) == 1
    output = capsys.readouterr()
    artifacts = [path for path in config_path.parent.rglob("*.json") if path != config_path]
    assert len(artifacts) == 1
    artifact = artifacts[0]
    retained = artifact.read_text()
    json.loads(retained)
    assert "Traceback" in retained and "RuntimeError" in retained and secret in retained
    assert stat.S_IMODE(artifact.stat().st_mode) == 0o600
    assert stat.S_IMODE(artifact.parent.stat().st_mode) == 0o700
    assert artifact.name in output.err
    assert secret not in output.err and "private upstream payload" not in output.err
    assert "Traceback" not in output.err and output.out == ""
    assert secret not in caplog.text and "Traceback" not in caplog.text


def test_cli_diagnostic_storage_failure_does_not_claim_artifact(ledger, monkeypatch, capsys):
    config_path, _, _, _ = ledger

    def fail(*args, **kwargs):
        raise RuntimeError("private error")

    monkeypatch.setattr(cli, "Coordinator", fail)
    monkeypatch.setattr(cli, "retain_diagnostic", lambda *args, **kwargs: None, raising=False)
    assert cli.main(["--config", str(config_path), "status"]) == 1
    output = capsys.readouterr()
    assert "diagnostic storage failed" in output.err
    assert "private error" not in output.err and "reference:" not in output.err


@pytest.mark.parametrize("contents,expected_code", [("{", 2), (None, 1)])
def test_config_load_failure_does_not_invent_private_artifact(tmp_path, capsys, contents, expected_code):
    config_path = tmp_path / "broken.json"
    if contents is not None:
        config_path.write_text(contents)
    assert cli.main(["--config", str(config_path), "status"]) == expected_code
    output = capsys.readouterr()
    assert "diagnostic unavailable" in output.err
    assert "configuration not loaded" in output.err
    assert "reference:" not in output.err and "Traceback" not in output.err
    assert not list(tmp_path.glob("**/diagnostics/*"))


def test_blocked_cli_error_keeps_existing_public_message(ledger, monkeypatch, capsys):
    from pr_maintenance.common import Blocked

    config_path, _, _, _ = ledger

    def fail(*args, **kwargs):
        raise Blocked("safe operator decision")

    monkeypatch.setattr(cli, "Coordinator", fail)
    assert cli.main(["--config", str(config_path), "status"]) == 2
    assert capsys.readouterr().err == "blocked: safe operator decision\n"


def test_health_notice_inspection_command_quotes_the_actual_config_path(ledger, monkeypatch, capsys):
    config_path, coordinator, _, at = ledger
    actual = config_path.with_name("coordinator's private $(config).json")
    config_path.rename(actual)
    add_attempt(coordinator, "inspection_required")
    code, result, delivered = health(actual, monkeypatch, capsys, monitor=True)
    assert code == 0 and result["issue_codes"] == ["inspection_required"]
    command = next(line for line in delivered[0].splitlines() if line.startswith("pr-maintenance "))
    assert shlex.split(command) == ["pr-maintenance", "--config", str(actual), "status"]
    assert "needs inspection" in delivered[0]


@pytest.mark.parametrize("location", ["config", "database", "host"])
@pytest.mark.parametrize("healthy", [False, True])
def test_health_survives_credential_shaped_inspection_metadata(tmp_path, monkeypatch, capsys, location, healthy):
    token = "ghp_" + "Z" * 30
    monkeypatch.setattr("socket.gethostname", lambda: token if location == "host" else "coordinator-test")
    config_path = tmp_path / (token + ".json" if location == "config" else "config.json")
    database = tmp_path / (token if location == "database" else "private") / "coordinator.sqlite3"
    config_path.write_text(json.dumps({"database": str(database), "report_command": ["not-used"]}))
    coordinator = Coordinator(database, load(config_path))
    coordinator.enable(500)
    coordinator.db.execute("INSERT OR REPLACE INTO meta VALUES ('last_tick',?)",
                           (str(time.time() if healthy else time.time() - 1800),))
    if not healthy:
        add_attempt(coordinator, "inspection_required")
    coordinator.db.close()

    code, result, delivered = health(config_path, monkeypatch, capsys, monitor=True)

    assert code == (0 if healthy else 1)
    assert result["healthy"] is healthy
    assert result["issue_codes"] == ([] if healthy else ["stale_tick", "inspection_required"])
    assert token not in json.dumps(result) + "\n".join(delivered)
    if healthy:
        assert delivered == []
    else:
        assert len(delivered) == 1 and "needs inspection" in delivered[0]
        assert "Inspect private coordinator status and diagnostics" in delivered[0]
        if location != "host":
            assert "coordinator-test" in delivered[0]
