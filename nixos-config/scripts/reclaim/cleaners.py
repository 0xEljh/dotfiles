"""Category policies. Each candidate supplies the same check for scan and apply."""

import json
import os
from pathlib import Path
import pwd
import re
import subprocess

from core import Action, identity, owned, require, run, snapshot
from worktrees import builds, worktrees


def temp_root():
    return Path(os.environ.get("TMPDIR") or "/tmp")


def fixture(path, busy):
    owned(path)
    owned(path.parent)
    require((path.parent / "pytest-current").resolve() != path, "current pytest run")
    require(
        path.is_dir()
        and all(
            p.name.startswith(("test_", "popen-")) and (p.is_dir() or p.is_symlink())
            for p in path.iterdir()
        ),
        "unrecognized fixture",
    )
    return snapshot(path, busy, pytest=True)


def tests(inv, quick):
    root = temp_root() / f"pytest-of-{pwd.getpwuid(os.getuid()).pw_name}"
    for path in sorted(root.glob("pytest-*")):
        if re.fullmatch(r"pytest-\d+", path.name):
            inv.offer(Action("tests", path, "old pytest run, inactive for 24h", fixture))


def duplicate(path, busy):
    root = temp_root() / "opencode"
    workspace = root / path.relative_to(root).parts[0]
    require(str(workspace) not in busy, "active temporary workspace")
    compressed = path.with_suffix(".tar.zst")
    require(path.is_file() and compressed.is_file(), "missing archive")
    source = snapshot(compressed, busy)
    info = snapshot(path, busy)
    with subprocess.Popen(
        ["zstd", "-dcq", "--", compressed], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as proc:
        try:
            cmp = subprocess.run(["cmp", "-s", "-", path], stdin=proc.stdout, timeout=600)
            proc.stdout.close()
            require(cmp.returncode == 0 and proc.wait(timeout=10) == 0, "archive mismatch")
        finally:
            proc.kill()
    require(
        snapshot(compressed, busy) == source and snapshot(path, busy) == info,
        "changed during comparison",
    )
    return dict(info, retained=str(compressed), source=source["identity"])


def archives(directory, depth=0):
    for path in directory.iterdir():
        if path.is_symlink():
            continue
        if depth and path.suffix == ".tar" and path.is_file():
            if path.with_suffix(".tar.zst").is_file():
                yield path
        elif (
            depth < 3
            and path.name not in {".git", "node_modules", ".venv", "target"}
            and path.is_dir()
        ):
            yield from archives(path, depth + 1)


def temporary(inv, quick):
    root = temp_root() / "opencode"
    if not root.exists():
        return
    owned(root)
    for path in sorted(archives(root)):
        inv.offer(
            Action(
                "temp", path, "byte-identical to retained .tar.zst", duplicate, recommended=False
            )
        )
    large = [(p.lstat().st_blocks * 512, p) for p in root.iterdir() if p.is_file()]
    for size, p in sorted(large, reverse=True)[:10]:
        inv.observations.append(dict(category="temp", target=str(p), bytes=size))


def scratch(path, busy):
    record = path.parent / "run.md"
    owned(record)
    require(
        record.read_text().splitlines()[:1] == ["RECLAIM: complete; scratch disposable"],
        "no completion declaration",
    )
    require(str(path.parent) not in busy and path.is_dir(), "run active or missing scratch")
    return snapshot(path, busy)


def splice(inv, quick):
    for root in Path.home().glob("*/.git/splice"):
        if root.resolve() != root:
            continue
        for run_dir in sorted(root.iterdir()):
            if run_dir.is_dir() and not run_dir.is_symlink():
                if (run_dir / "scratch").is_dir():
                    inv.offer(
                        Action(
                            "splice",
                            run_dir / "scratch",
                            "declared disposable by completed run",
                            scratch,
                            recommended=False,
                        )
                    )
                else:
                    inv.keep("splice", run_dir, "preserve run record and undeclared outputs")


def docker_cli(*args, timeout=60):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DOCKER_", "BUILDX_"))}
    return run("docker", "--context", "default", *args, env=env, timeout=timeout)


def builder(target, busy):
    require(
        os.environ.get("DOCKER_HOST", "unix:///var/run/docker.sock")
        == "unix:///var/run/docker.sock"
        and os.environ.get("DOCKER_CONTEXT", "default") == "default",
        "non-default Docker endpoint",
    )
    endpoint = docker_cli("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    require(endpoint == "unix:///var/run/docker.sock", "not the local Docker daemon")
    daemon = docker_cli("info", "--format", "{{.ID}}")
    require(daemon, "cannot identify Docker daemon")
    return dict(identity=daemon)


def prune_builder(target, item):
    docker_cli(
        "buildx", "prune", "--builder", "default", "--filter", "until=24h", "--force", timeout=900
    )


def docker(inv, quick):
    builder(None, None)
    rows = docker_cli("system", "df", "--format", "{{json .}}", timeout=120)
    for line in rows.splitlines():
        row = json.loads(line)
        require(
            isinstance(row, dict) and "Type" in row and "TotalCount" in row,
            "unknown Docker df format",
        )
        inv.observations.append(dict(category="docker", usage=row))
        if row["Type"] == "Build Cache" and str(row["TotalCount"]) != "0":
            inv.offer(
                Action(
                    "docker",
                    "local default builder",
                    "prune unused build cache (until=24h)",
                    builder,
                    prune_builder,
                )
            )


def uv_cache(path, busy):
    st = owned(path)
    require(str(path) not in busy, "active uv cache")
    tag = path / "CACHEDIR.TAG"
    owned(tag)
    require(
        tag.read_bytes().startswith(b"Signature: 8a477f597d28d172789f06886806bc55"),
        "unrecognized uv cache",
    )
    run("uv", "--version")
    return dict(identity=identity(st)[:2])


def prune_uv(path, item):
    run("uv", "--no-config", "cache", "prune", "--cache-dir", path, timeout=900)


def caches(inv, quick):
    home = Path.home()
    base = Path(os.environ.get("XDG_CACHE_HOME", home / ".cache"))
    uv = Path(os.environ.get("UV_CACHE_DIR", base / "uv"))
    if uv.is_dir():
        inv.offer(Action("caches", uv, "uv prune unreachable cache entries", uv_cache, prune_uv))
    if not quick:
        for path in (
            uv,
            base / "pip",
            home / ".npm/_cacache",
            home / ".local/share/pnpm/store",
            base / "nix",
            home / ".bun/install/cache",
            base / "ms-playwright",
        ):
            if path.is_dir() and path.resolve() == path:
                size = int(run("du", "-sxB1", path, timeout=120).split()[0])
                inv.observations.append(dict(category="caches", target=str(path), bytes=size))


CLEANERS = dict(
    docker=docker,
    tests=tests,
    builds=builds,
    caches=caches,
    temp=temporary,
    git=worktrees,
    splice=splice,
)
QUICK = ("docker", "tests", "builds", "caches")
