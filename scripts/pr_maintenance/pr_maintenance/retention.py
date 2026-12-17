"""Local-only cleanup of disposable worker directories, never recovery evidence."""

import math
import os
import shutil
import stat
from pathlib import Path

from .common import Blocked
from .git_ops import GitOps, sha


class Retain(Blocked):
    """A fixed, content-free reason for keeping an attempt."""


def identity(path: Path) -> list[int]:
    info = path.lstat()
    if path.resolve() != path or not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise Retain("unexpected_path")
    return [info.st_dev, info.st_ino]


def successful(attempt: str, spec: dict, data: dict) -> bool:
    return (attempt == spec["attempt_id"] == data["attempt_id"] and data.get("started") is True
            and data.get("quiescent") is True and not data.get("execution_interrupted")
            and not data.get("local_pgid") and not data.get("operator_recovery")
            and 0 < data["updated_at"] and math.isfinite(data["updated_at"])
            and ((data["state"] == "noop" and data["publication_state"] == "unpublished"
                  and not data.get("candidate_sha"))
                 or (data["state"] == "pushed" and data["publication_state"] == "published"
                     and bool(data.get("candidate_sha")))))


def user_processes():
    return Path("/proc").glob("[0-9]*")


def check_unused(paths: tuple[Path, ...]) -> None:
    # A shared OpenCode server can have descendants outside the attempt unit.
    # Check visible references, including open files with a different cwd.
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        mount = Path(line.split()[4].replace("\\040", " ").replace("\\134", "\\"))
        if any(mount.is_relative_to(path) for path in paths):
            raise Retain("mounted")
    for proc in user_processes():
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            if (proc / "stat").read_text().rsplit(") ", 1)[1].startswith("Z "):
                continue
            argv = (proc / "cmdline").read_bytes()
            if any(os.fsencode(path) in argv for path in paths):
                raise Retain("in_use")
            for link in (proc / "cwd", proc / "exe", *(proc / "fd").iterdir()):
                try:
                    target = os.readlink(link)
                except FileNotFoundError:
                    continue
                if target.startswith("/") and any(Path(target).is_relative_to(path) for path in paths):
                    raise Retain("in_use")
        except (FileNotFoundError, ProcessLookupError):
            continue
        except PermissionError:
            # The user manager and its PAM helper are not ptrace-readable.
            try:
                if (proc / "stat").read_text().rsplit(") ", 1)[1].startswith("Z "):
                    continue
                if (proc / "comm").read_text().strip() not in ("systemd", "(sd-pam)"):
                    raise Retain("unobservable_process") from None
            except (FileNotFoundError, ProcessLookupError):
                continue


def check_checkout(git: GitOps, spec: dict, data: dict) -> None:
    directory = git.path / ".git"
    identity(directory)
    for name in ("worktrees", "modules", "objects/info/alternates", "index.lock",
                 "MERGE_HEAD", "rebase-apply", "rebase-merge", "CHERRY_PICK_HEAD"):
        if os.path.lexists(directory / name):
            raise Retain("extra_git_state")
    git.assert_remote()
    commits = {"input": sha(spec["input_head_sha"]), "base": sha(spec["base_sha"])}
    if data["state"] == "pushed":
        commits["observed"] = sha(data["candidate_sha"])
    expected = commits.get("observed", commits["input"])
    if git.head() != expected or (directory / "HEAD").read_text().strip() != expected:
        raise Retain("unexpected_head")
    refs = dict(line.split() for line in git.run("for-each-ref", "--format=%(refname) %(objectname)").stdout.decode().splitlines())
    for name, commit in commits.items():
        if refs.pop("refs/pr-maintenance/" + name, None) != commit:
            raise Retain("unexpected_refs")
    if any(not ref.startswith("refs/remotes/origin/") or value not in commits.values() for ref, value in refs.items()):
        raise Retain("unexpected_refs")
    if git.run("rev-list", "--max-count=1", "--all", "--reflog", "HEAD", "--not", *commits.values()).stdout:
        raise Retain("extra_history")
    if not git.clean():
        raise Retain("dirty")
    # git.clean() deliberately ignores generated files. Do not discard arbitrary
    # ignored paths (local secrets, notes, etc.) along with known build output.
    generated = {".next", ".build", "test-results", "next-env.d.ts",
                 "tsconfig.tsbuildinfo", ".typescript-build.lock"}
    entries = git.run("status", "--porcelain=v1", "-z", "--ignored=matching").stdout.split(b"\0")
    for entry in filter(None, entries):
        path = Path(os.fsdecode(entry[3:]))
        if not entry.startswith(b"!! ") or not (
            path.parts[0] in generated or {"__pycache__", ".pytest_cache", ".ruff_cache", "node_modules"}.intersection(path.parts)
        ):
            raise Retain("unexpected_files")


def remove(path: Path, expected: list[int]) -> None:
    # Pin the parent while deleting; rmtree uses fd-relative, no-follow traversal.
    parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        if (not shutil.rmtree.avoids_symlink_attacks or not stat.S_ISDIR(info.st_mode)
                or [info.st_dev, info.st_ino] != expected):
            raise Retain("unexpected_path")
        shutil.rmtree(path.name, dir_fd=parent)
    finally:
        os.close(parent)


def clean(worker, spec: dict, data: dict, cutoff: float, *, apply: bool) -> list[str]:
    """Called under the same nonblocking attempt lock used by execution."""
    attempt = spec["attempt_id"]
    checkout = worker.checkout(spec)
    scratch = worker.root / "attempts" / attempt / "scratch"
    targets = {}
    if os.path.lexists(scratch):
        if identity(scratch) != data.get("scratch_identity"):
            raise Retain("unexpected_path")
        targets["scratch"] = scratch
    if data["updated_at"] <= cutoff and os.path.lexists(checkout):
        targets["checkout"] = checkout
    if not targets:
        return []
    observed = {}
    for path in (checkout, scratch):
        if os.path.lexists(path):
            observed[path] = identity(path)
    if checkout in observed and data.get("checkout_identity", observed[checkout]) != observed[checkout]:
        raise Retain("unexpected_path")
    if Path(worker.config["checkout_root"]).absolute() != checkout.parents[2]:
        raise Retain("unexpected_path")
    worker._stopped_unit_evidence(attempt)
    if checkout in observed:
        check_checkout(worker.git(spec), spec, data)
    check_unused(tuple(observed))
    if apply:
        if worker._row(attempt) != (spec, data) or worker.db.execute(
            "SELECT 1 FROM worker_branches WHERE attempt_id=?", (attempt,)
        ).fetchone():
            raise Retain("changed")
        for path in targets.values():
            remove(path, observed[path])
    return list(targets)
