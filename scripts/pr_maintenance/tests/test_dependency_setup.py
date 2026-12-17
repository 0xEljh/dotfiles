import json
import os
import sys
from pathlib import Path

import pytest

from pr_maintenance.common import Blocked
from pr_maintenance.prompts import coding_prompt
from pr_maintenance.worker import Worker
from test_worker import specification


def test_coding_prompt_supplies_candidate_handoff_and_optional_dependencies(tmp_path):
    spec = specification()
    spec["managed_bun"] = True
    prompt = coding_prompt(spec, "diff", "skill", tmp_path, ["/trusted/pr-worker"])

    candidate = next(line.split(": ", 1)[1] for line in prompt.splitlines() if line.startswith("Candidate command ("))
    assert json.loads(candidate) == ["/trusted/pr-worker", "publish", spec["attempt_id"]]
    assert f"Result file: {tmp_path / 'result.json'}" in prompt
    assert prompt.index("node_modules") < prompt.index("PR TITLE AND DESCRIPTION:")


@pytest.fixture
def setup(tmp_path, monkeypatch):
    spec = specification()
    repository = spec["pr"]["head"]["repo"]["full_name"]
    spec["verification_profile"] = [[sys.executable, "-c",
        "from pathlib import Path; assert Path('node_modules/tool').read_text() == 'candidate'"]]
    worker = Worker({"state_dir": str(tmp_path / "state"), "checkout_root": str(tmp_path / "checkouts"),
                     "bun_repositories": [repository], "min_free_bytes": 0})
    bun = tmp_path / "bun"
    bun.write_text(f"""#!{sys.executable}
from pathlib import Path
import sys
cache = Path(__file__).parent
lock = Path('bun.lock').read_text()
if lock == 'bad':
    print('private details')
    sys.exit(1)
if lock == 'candidate':
    assert (cache / 'warm').exists()
(cache / 'warm').touch()
Path('node_modules').mkdir()
Path('node_modules/tool').write_text(lock)
""")
    bun.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    worker.submit(spec)
    worker._update(spec["attempt_id"], state="running", started=True, quiescent=False)
    checkout = worker.checkout(spec)
    checkout.mkdir(parents=True)
    (checkout / "package.json").write_text("{}")
    (checkout / "bun.lock").write_text("original")
    try:
        yield worker, spec, checkout
    finally:
        worker.close()


def test_verification_reuses_cache_but_rebuilds_from_candidate_after_agent_unlinks(setup):
    worker, spec, checkout = setup
    modules = checkout / "node_modules"
    with worker._dependencies(spec, "coding"):
        assert (modules / "tool").read_text() == "original"
        (modules / "tool").write_text("changed by agent")
        modules.unlink()
        (checkout / "bun.lock").write_text("candidate")
    with worker._dependencies(spec, "verification"):
        worker._verify(spec, "c" * 40)
    assert not os.path.lexists(modules)


def test_dangling_link_is_never_overwritten(setup):
    worker, spec, checkout = setup
    modules = checkout / "node_modules"
    modules.symlink_to("missing")
    with pytest.raises(Blocked, match="node_modules"):
        with worker._dependencies(spec, "coding"):
            pytest.fail()
    assert modules.readlink() == Path("missing")


def test_failed_install_reason_survives_repeated_reconciliation(setup):
    worker, spec, checkout = setup
    (checkout / "bun.lock").write_text("bad")
    with pytest.raises(Blocked, match="frozen") as failure:
        with worker._dependencies(spec, "coding"):
            pytest.fail()
    worker._execution_failed(spec, failure.value, local_only=False)
    first = worker.reconcile_attempt(spec["attempt_id"])
    assert first["state"] == "inspection_required"
    assert "frozen" in first["error"] and "not proved stopped" in first["error"]
    assert "private details" not in first["error"]
    assert worker.reconcile_attempt(spec["attempt_id"])["error"] == first["error"]
