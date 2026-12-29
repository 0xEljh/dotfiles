"""Shared discovery and execution checks for Linux cleanup actions."""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import time
from typing import Callable


DAY = 86400


class Preserve(Exception):
    """A target is outside the cleanup policy."""


def require(condition, reason):
    if not condition:
        raise Preserve(reason)


def run(*args, timeout=60, env=None):
    result = subprocess.run(
        args,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout,
        text=True,
        errors="surrogateescape",
    )
    if result.returncode:
        # Avoid putting arbitrary command output (URLs, credentials) in history.
        raise Preserve(f"{args[0]} exited {result.returncode}")
    return result.stdout.strip()


def identity(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def owned(path):
    require(path.is_absolute() and path.resolve(strict=True) == path, "indirect path")
    st = path.lstat()
    require(st.st_uid == os.getuid(), "different owner")
    return st


def activity():
    """Index ancestors once so a file descriptor deep in a tree protects the root."""
    require(Path("/proc/self/fd").is_dir(), "procfs unavailable")
    paths = set()
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            paths.add(os.readlink(proc / "cwd"))
            paths.add(os.readlink(proc / "exe"))
            for fd in (proc / "fd").iterdir():
                try:
                    paths.add(os.readlink(fd))
                except OSError:
                    continue
            paths.update(re.findall(r" +(/.*)$", (proc / "maps").read_text(errors="replace"), re.M))
            for arg in (proc / "cmdline").read_bytes().split(b"\0"):
                paths.add(os.fsdecode(arg.split(b"=", 1)[-1]))
        except OSError:
            # Some processes (including systemd) hide procfs or exit during inspection.
            continue
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        for value in line.split()[3:5]:
            paths.add(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), value))
    for backing in Path("/sys/block").glob("loop*/loop/backing_file"):
        paths.add(backing.read_text().rstrip("\n"))
    busy = set()
    for path in paths:
        if path.startswith("/"):
            path = os.path.normpath(path.removesuffix(" (deleted)"))
            while path not in busy and path != "/":
                busy.add(path)
                path = os.path.dirname(path)
    return busy


def snapshot(path, busy, *, pytest=False, git=False):
    """Bind an action to the complete, old, single-owner tree seen at discovery."""
    root = owned(path)
    require(str(path) not in busy, "active, mounted or loop-backed")
    cutoff = time.time() - DAY
    digest = hashlib.blake2b(digest_size=16)
    size = 0
    pending = [path]
    while pending:
        p = pending.pop()
        st = p.lstat()
        require(st.st_dev == root.st_dev and st.st_uid == os.getuid(), "device or owner changed")
        require(st.st_mtime < cutoff, "modified within 24 hours")
        if p.name == ".git":
            require(git and p.parent == path and stat.S_ISREG(st.st_mode), "nested Git data")
        if not git:
            require(not p.name.startswith(".env") and p.name != ".lock", "environment or lock")
        if stat.S_ISDIR(st.st_mode):
            pending.extend(sorted(p.iterdir()))
        elif stat.S_ISLNK(st.st_mode):
            require(
                pytest
                and p.parent == path
                and p.name.endswith("current")
                and p.resolve(strict=True).parent == path,
                "symbolic link",
            )
        else:
            require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, "special or shared file")
        digest.update(os.fsencode(p.name) + b"\0" + repr(identity(st)).encode())
        size += st.st_blocks * 512
    return {"bytes": size, "identity": digest.hexdigest()}


def remove(path, info):
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    require(not os.path.lexists(path), "path remains after removal")


@dataclass
class Action:
    category: str
    target: Path | str
    reason: str
    check: Callable
    execute: Callable = remove
    recommended: bool = True

    def inspect(self, busy):
        data = dict(
            category=self.category,
            target=str(self.target),
            reason=self.reason,
            recommended=self.recommended,
            **self.check(self.target, busy),
        )
        key = json.dumps(data, sort_keys=True).encode()
        data["id"] = self.category + "-" + hashlib.blake2b(key, digest_size=10).hexdigest()
        data.pop("identity", None)
        return data


ERRORS = (OSError, Preserve, subprocess.TimeoutExpired, ValueError, RuntimeError)


def explain(error):
    if isinstance(error, subprocess.TimeoutExpired):
        return f"{error.cmd[0]} timed out"
    return str(error)


class Inventory:
    def __init__(self):
        self.busy = activity()
        self.actions = {}
        self.preserved = []
        self.observations = []
        self.errors = []

    def offer(self, action):
        try:
            item = action.inspect(self.busy)
            self.actions[item["id"]] = (item, action)
        except ERRORS as e:
            self.keep(action.category, action.target, explain(e))

    def keep(self, category, target, reason):
        self.preserved.append(dict(category=category, target=str(target), reason=reason))
