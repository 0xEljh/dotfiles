import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from pr_maintenance.common import Blocked
from pr_maintenance import retention
from pr_maintenance.worker import Worker, main
from test_git_ops import Repository, git
from test_worker import specification


@pytest.fixture
def attempt(tmp_path, monkeypatch):
    repo = Repository()
    repo.setUp()
    spec = dict(specification(), input_head_sha=repo.head, base_sha=repo.base)
    spec["pr"]["head"]["sha"] = repo.head
    spec["pr"]["base"]["sha"] = repo.base
    config = {"state_dir": str(tmp_path / "state"), "checkout_root": str(tmp_path / "checkouts"),
              "min_free_bytes": 0, "successful_checkout_retention_days": 5}
    worker = Worker(config)
    monkeypatch.setattr(Worker, "_stopped_unit_evidence", lambda self, attempt: {})
    # Keep real open-file checks without depending on unrelated host processes.
    monkeypatch.setattr(retention, "user_processes", lambda: [Path("/proc/self")])
    worker.submit(spec)
    path = worker.checkout(spec)
    path.parent.mkdir(parents=True)
    repo.ops.path.rename(path)
    repo.ops.path = path
    git(path, "remote", "set-url", "origin", worker.git(spec).remote)
    try:
        yield worker, spec, repo
    finally:
        worker.close()
        repo.doCleanups()


def success(worker, spec, **changes):
    with patch("time.time", return_value=time.time() - 6 * 86400):
        worker._update(spec["attempt_id"], **dict(
            {"state": "noop", "started": True, "quiescent": True, "publication_state": "unpublished"}, **changes))


def test_cleanup_preview_and_apply_keep_history_and_external_dependency(attempt, tmp_path, capsys):
    worker, spec, repo = attempt
    path = repo.ops.path
    external = tmp_path / "shared"
    external.mkdir()
    (path / "node_modules").symlink_to(external)
    (path / ".git/info/exclude").write_text("/node_modules\n")
    candidate = repo.candidate()
    git(path, "update-ref", "refs/pr-maintenance/observed", candidate)
    scratch = worker.scratch(spec["attempt_id"])
    evidence = scratch.parent / "result.json"
    evidence.write_text("retained")
    success(worker, spec, state="pushed", publication_state="published", candidate_sha=candidate)
    config = tmp_path / "worker.json"
    config.write_text(json.dumps(worker.config))
    command = ["--config", str(config), "cleanup"]
    assert main(command) == 0
    assert path.exists() and scratch.exists()
    assert main(command + ["--apply"]) == 0
    assert not path.exists() and not scratch.exists()
    assert evidence.read_text() == "retained" and external.exists()
    assert main(command + ["--apply"]) == 0
    assert worker.status(spec["attempt_id"])["state"] == "pushed"
    assert main(["--config", str(config), "reconcile"]) == 0
    assert spec["attempt_id"] not in capsys.readouterr().out


def test_recent_success_only_loses_scratch(attempt):
    worker, spec, repo = attempt
    scratch = worker.scratch(spec["attempt_id"])
    worker._update(spec["attempt_id"], started=True, state="noop", quiescent=True, publication_state="unpublished")
    worker.cleanup(apply=True)
    assert repo.ops.path.exists() and not scratch.exists()


def test_expired_noop_with_workspace_dependencies(attempt):
    worker, spec, repo = attempt
    path = repo.ops.path
    (path / ".git/info/exclude").write_text("node_modules/\n")
    (path / "runtime/node_modules").mkdir(parents=True)
    (path / "runtime/node_modules/generated").touch()
    success(worker, spec)
    worker.cleanup(apply=True)
    assert not path.exists()


@pytest.mark.parametrize("reason", ["blocked", "interrupted", "claim", "unit", "lock", "process",
                                    "ignored", "dirty", "stash", "swapped", "symlink"])
def test_cleanup_retains_unsafe_work(attempt, reason, tmp_path):
    worker, spec, repo = attempt
    path = repo.ops.path
    i = spec["attempt_id"]
    scratch = worker.scratch(i)
    success(worker, spec, state="blocked" if reason == "blocked" else "noop", execution_interrupted=reason == "interrupted")
    if reason == "claim":
        worker.db.execute("INSERT INTO worker_branches VALUES (?,?)", ("held", i))
    if reason == "unit":
        with patch.object(worker, "_stopped_unit_evidence", side_effect=Blocked("active")):
            worker.cleanup(apply=True)
        assert path.exists() and scratch.exists()
        return
    if reason == "lock":
        with worker.lock("attempt-" + i):
            worker.cleanup(apply=True)
        assert path.exists() and scratch.exists()
        return
    if reason == "process":
        with (scratch / "busy").open("w"):
            worker.cleanup(apply=True)
        assert path.exists() and scratch.exists()
        return
    if reason == "dirty":
        (path / "code.txt").write_text("unsaved")
    if reason == "ignored":
        (path / ".git/info/exclude").write_text("private\n")
        (path / "private").write_text("unsaved")
    if reason == "stash":
        (path / "topic.txt").write_text("unsaved")
        git(path, "stash")
    if reason in ("symlink", "swapped"):
        target = path.parent if reason == "symlink" else scratch
        target.rename(tmp_path / "original")
        if reason == "symlink":
            target.symlink_to(tmp_path / "original")
        else:
            target.mkdir()
    worker.cleanup(apply=True)
    assert path.exists() and scratch.exists()


def test_local_command_uses_private_scratch(attempt):
    worker, spec, repo = attempt
    i = spec["attempt_id"]
    worker._update(i, state="running", started=True, quiescent=False)
    log = worker.artifacts(i) / "command.log"
    command = [sys.executable, "-c", "import os,tempfile; print(tempfile.gettempdir(), os.getenv('PR_MAINTENANCE_SCRATCH'))"]
    assert worker._local_command(spec, "verification", command, repo.ops.path, log) == 0
    scratch = log.parent / "scratch"
    assert log.read_text().split() == [str(scratch)] * 2
    assert os.stat(scratch).st_mode & 0o777 == 0o700


def test_nonterminal_reconciliation_and_compact_output(attempt, capsys, tmp_path):
    worker, spec, _ = attempt
    config = tmp_path / "worker.json"
    config.write_text(json.dumps(worker.config))
    with patch.object(Worker, "_systemctl", return_value=False), patch.object(Worker, "_schedule") as schedule:
        assert main(["--config", str(config), "reconcile"]) == 0
        schedule.assert_called_once_with(spec["attempt_id"])
    assert json.loads(capsys.readouterr().out) == {"states": {"accepted": 1}}
