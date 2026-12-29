import getpass
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


CLI = Path(__file__).resolve().parents[1] / "reclaim"


def age(path):
    old = time.time() - 10 * 86400
    for entry in [path, *path.rglob("*")]:
        os.utime(entry, (old, old), follow_symlinks=False)


class Reclaim(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.env = dict(HOME=str(self.home), PATH=os.environ["PATH"], TMPDIR=str(self.home))
        self.runs = self.home / f"pytest-of-{getpass.getuser()}"
        self.tree = self.home / ".t3/worktrees/project/task"

    def cli(self, *args, code=0):
        p = subprocess.run(
            [CLI, *args], input="", capture_output=True, text=True, cwd=self.home, env=self.env
        )
        self.assertEqual(p.returncode, code, (p.stderr, p.stdout))
        return json.loads(p.stdout)

    def fixture(self, number):
        root = self.runs / f"pytest-{number}"
        d = root / "test_build0"
        d.mkdir(parents=True)
        (d / "output").write_bytes(b"x" * 8192)
        (root / "test_buildcurrent").symlink_to(d)
        age(root)
        return root

    def test_inventory_selection_and_history(self):
        a, b = self.fixture(1), self.fixture(2)
        (self.runs / "pytest-current").symlink_to(b)
        args = ("--only", "tests")
        plan = self.cli(*args)
        self.assertFalse((self.home / ".local").exists())
        self.assertTrue(a.exists())
        self.assertEqual([c["target"] for c in plan["actions"]], [str(a)])
        result = self.cli(*args, "--apply")
        self.assertFalse(a.exists())
        self.assertTrue(b.exists())
        self.assertEqual(result["results"][0]["status"], "done")
        self.assertEqual(
            result["delta_bytes"],
            result["after"]["available_bytes"] - result["before"]["available_bytes"],
        )
        self.assertEqual(self.cli("--history")["runs"][0], result)
        self.assertEqual(self.cli(*args, "--apply")["results"], [])

    def test_stale_selection_aborts_whole_batch(self):
        a, b = self.fixture(1), self.fixture(2)
        args = ("--only", "tests")
        ids = [x["id"] for x in self.cli(*args)["actions"]]
        (b / "test_build0/output").write_text("changed")
        age(b)
        self.cli(*args, "--apply", "--id", ids[0], "--id", ids[1], code=1)
        self.assertTrue(a.exists() and b.exists())

    def test_busy_recent_and_unrecognized_data_survive(self):
        roots = [self.fixture(i) for i in range(6)]
        (roots[0] / "test_build0/output").touch()
        for root, name in zip(roots[1:4], (".lock", "notes", "test_build0/.env")):
            (root / name).touch()
            age(root)
        (roots[4] / "test_build0/link").symlink_to(self.home)
        age(roots[4])
        with (roots[5] / "test_build0/output").open():
            self.assertEqual(self.cli("--only", "tests", "--apply")["results"], [])
        self.assertTrue(all(r.exists() for r in roots))

    @unittest.skipUnless(shutil.which("zstd"), "needs zstd")
    def test_duplicate_requires_exact_bytes_and_explicit_selection(self):
        d = self.home / "opencode/archive"
        d.mkdir(parents=True)
        tar = d / "runtime.tar"
        tar.write_bytes(b"archive")
        subprocess.run(["zstd", "-q", str(tar)], check=True)
        age(d)
        args = ("--only", "temp")
        (item,) = self.cli(*args)["actions"]
        self.cli(*args, "--apply")
        self.assertTrue(tar.exists())
        tar.write_bytes(b"another")
        age(d)
        self.assertEqual(self.cli(*args)["actions"], [])
        tar.write_bytes(b"archive")
        age(d)
        (item,) = self.cli(*args)["actions"]
        self.cli(*args, "--apply", "--id", item["id"])
        self.assertFalse(tar.exists())
        self.assertTrue((d / "runtime.tar.zst").exists())

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.home, env=self.env, text=True).strip()

    def project(self):
        self.git("init", "-q", "-b", "main", "project")
        self.git("-C", "project", "config", "user.email", "fixture@example.org")
        self.git("-C", "project", "config", "user.name", "Fixture")
        (self.home / "project/.gitignore").write_text(".next/\ntarget/\nignored\n")
        self.git("-C", "project", "add", ".gitignore")
        self.git("-C", "project", "commit", "-qm", "base")
        self.git("clone", "-q", "--bare", "project", "remote")
        self.git("-C", "project", "remote", "add", "origin", str(self.home / "remote"))
        self.git("-C", "project", "fetch", "-q", "origin")
        self.git("-C", "project", "remote", "set-head", "origin", "main")
        self.git("-C", "project", "worktree", "add", "-qb", "feature", str(self.tree))
        age(self.tree)

    def test_git_ignored_content_and_branch_selection(self):
        self.project()
        args = ("--only", "git")
        (item,) = self.cli(*args)["actions"]
        self.cli(*args, "--apply")
        (self.tree / "ignored").touch()
        age(self.tree)
        self.cli(*args, "--apply", "--id", item["id"], code=1)
        self.assertTrue(self.tree.exists())
        (self.tree / "ignored").unlink()
        age(self.tree)
        (item,) = self.cli(*args)["actions"]
        self.cli(*args, "--apply", "--id", item["id"])
        self.assertFalse(self.tree.exists())
        self.assertIn("feature", self.git("-C", "project", "branch"))

    def test_unmerged_worktree_is_preserved(self):
        self.project()
        self.git("-C", str(self.tree), "commit", "--allow-empty", "-qm", "unique")
        age(self.tree)
        self.assertEqual(self.cli("--only", "git")["actions"], [])

    def test_build_outputs_do_not_sweep_mixed_target(self):
        self.project()
        (self.tree / "target").mkdir()
        (self.tree / "target/script.py").touch()
        (self.tree / ".next").mkdir()
        (self.tree / ".next/BUILD_ID").write_text("build")
        (self.tree / ".next/build-manifest.json").write_text("{}")
        age(self.tree)
        self.cli("--only", "builds", "--apply")
        self.assertFalse((self.tree / ".next").exists())
        self.assertTrue((self.tree / "target/script.py").exists())

    def test_failed_native_prune_is_recorded_without_image_or_volume_removal(self):
        docker = self.home / "docker"
        docker.write_text("""#!/bin/sh
echo "$*" >> "$HOME/calls"
case "$*" in
  *"context inspect"*) echo unix:///var/run/docker.sock ;;
  *"info --format"*) echo fixture ;;
  *"system df"*) echo '{"Type":"Build Cache","TotalCount":"2"}' ;;
  *"buildx prune"*) exit 5 ;;
  *) exit 9 ;;
esac
""")
        docker.chmod(0o700)
        self.env["PATH"] = f"{self.home}:{self.env['PATH']}"
        self.cli("--only", "docker", "--scan")
        calls = self.home / "calls"
        self.assertNotIn("prune", calls.read_text())
        report = self.cli("--only", "docker", "--apply", code=1)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(self.cli("--history")["runs"][0], report)
        mutations = [s for s in calls.read_text().splitlines() if "prune" in s]
        self.assertEqual(len(mutations), 1)
        self.assertIn("buildx prune", mutations[0])
        self.assertIn("until=24h", mutations[0])

    def test_only_declared_scratch_can_be_selected(self):
        root = self.home / "project/.git/splice/run"
        scratch = root / "scratch"
        scratch.mkdir(parents=True)
        record = root / "run.md"
        record.write_text("worker complete")
        age(root)
        args = ("--only", "splice")
        self.assertEqual(self.cli(*args)["actions"], [])
        record.write_text("RECLAIM: complete; scratch disposable\n")
        (item,) = self.cli(*args)["actions"]
        self.cli(*args, "--apply", "--id", item["id"])
        self.assertFalse(scratch.exists())
        self.assertTrue(record.exists())
