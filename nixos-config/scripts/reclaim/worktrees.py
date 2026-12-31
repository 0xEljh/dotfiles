"""Linked checkout discovery, build caches and optional worktree retirement."""

import os
from pathlib import Path
import re
import time

from core import Action, DAY, ERRORS, Preserve, explain, owned, require, run, snapshot
from settlement import settlement, timestamp


def git(path, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
    return run(
        "git",
        "--no-optional-locks",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.untrackedCache=false",
        "-C",
        path,
        *args,
        env=env,
    )


def trees():
    home = Path.home()
    for base in (home / ".t3/worktrees", home / ".local/share/opencode/worktree"):
        if not base.is_dir() or base.resolve() != base:
            continue
        for group in sorted(base.iterdir()):
            if not group.is_symlink() and group.is_dir():
                for tree in sorted(group.iterdir()):
                    if not tree.is_symlink() and (tree / ".git").is_file():
                        yield tree


def registration(tree, busy):
    owned(tree)
    require(str(tree) not in busy, "active or mounted checkout")
    marker = tree / ".git"
    require(owned(marker).st_mtime < time.time() - DAY, "new checkout")
    pointer = marker.read_text().rstrip("\n")
    require(pointer.startswith("gitdir: "), "unknown Git pointer")
    admin = Path(pointer[8:])
    owned(admin)
    common = admin.parent.parent
    require(
        admin.parent.name == "worktrees"
        and common.name == ".git"
        and (admin / "gitdir").read_text().rstrip("\n") == str(marker)
        and (admin / "commondir").read_text().strip() == "../..",
        "registration mismatch",
    )
    require(str(admin) not in busy and not any(admin.glob("*.lock")), "busy Git checkout")
    require(
        not any(
            (admin / name).exists()
            for name in (
                "locked",
                "modules",
                "MERGE_HEAD",
                "CHERRY_PICK_HEAD",
                "REVERT_HEAD",
                "rebase-apply",
                "rebase-merge",
                "sequencer",
                "BISECT_START",
            )
        ),
        "locked, unfinished or nested checkout",
    )
    require(git(tree, "rev-parse", "--show-toplevel") == str(tree), "Git root mismatch")
    return common.parent


def checkout(tree, busy, *, settled=False):
    repo = registration(tree, busy)
    require(not (tree / ".gitmodules").exists(), "submodules need review")
    admin = Path(git(tree, "rev-parse", "--absolute-git-dir"))
    require(admin == Path((tree / ".git").read_text().rstrip("\n")[8:]), "Git directory mismatch")
    known = {
        "HEAD",
        "ORIG_HEAD",
        "commondir",
        "gitdir",
        "index",
        "logs",
        "refs",
        "COMMIT_EDITMSG",
        "FETCH_HEAD",
    }
    require(all(p.name in known for p in admin.iterdir()), "extra Git administrative files")
    ref = git(tree, "symbolic-ref", "HEAD")
    branch = ref.removeprefix("refs/heads/")
    head = git(tree, "rev-parse", "HEAD^{commit}")
    require(
        ref.startswith("refs/heads/")
        and branch not in {"main", "dev", "master"}
        and git(repo, "show-ref", "--verify", "--hash", ref) == head,
        "protected or unverified local branch",
    )
    info = dict(repo=str(repo), branch=branch, head=head)
    if not settled:
        base = git(repo, "symbolic-ref", "refs/remotes/origin/HEAD")
        require(
            base.startswith("refs/remotes/origin/")
            and branch != base.removeprefix("refs/remotes/origin/"),
            "protected branch",
        )
        tip = git(repo, "rev-parse", base)
        try:
            git(repo, "merge-base", "--is-ancestor", head, tip)
        except Preserve:
            raise Preserve("not verified merged into " + base) from None
        info.update(base=base, tip=tip)
    entries = git(tree, "ls-files", "-vz").split("\0")
    require(all(entry.startswith("H ") for entry in entries if entry), "hidden index entries")
    require(
        not any(
            s.startswith("160000 ") for s in git(tree, "ls-files", "--stage", "-z").split("\0")
        ),
        "submodules need review",
    )
    require(
        not git(
            tree,
            "status",
            "--porcelain",
            "--ignored",
            "--untracked-files=all",
            "--ignore-submodules=none",
        ),
        "dirty, ignored or nested files",
    )
    require(
        not git(tree, "for-each-ref", "refs/worktree", "refs/bisect", "refs/rewritten"),
        "worktree-specific references",
    )
    history = set(git(tree, "reflog", "show", "--format=%H", "HEAD").splitlines())
    if history:
        require(
            not git(
                repo,
                "rev-list",
                "--max-count=1",
                *history,
                "--not",
                "--branches",
                "--tags",
                "--remotes",
            ),
            "unique reflog history",
        )
    info.update(snapshot(tree, busy, git=True))
    evidence = settlement(tree)
    if settled:
        require(evidence and any(item[1] == branch for item in evidence), "T3 branch mismatch")
        latest = max(evidence, key=lambda item: timestamp(item[2]))[2]
        require(
            (tree / ".git").stat().st_mtime <= timestamp(latest),
            "checkout changed after settlement",
        )
        info.update(settled_at=latest, threads=len(evidence), identity=(info["identity"], evidence))
    else:
        require(evidence is None, "T3 association changed")
    return info


def settled_checkout(tree, busy):
    return checkout(tree, busy, settled=True)


def retire(tree, item):
    repo = item["repo"]
    git(repo, "worktree", "remove", "--", str(tree))
    require(
        not os.path.lexists(tree)
        and f"worktree {tree}\0" not in git(repo, "worktree", "list", "--porcelain", "-z")
        and git(repo, "show-ref", "--verify", "--hash", "refs/heads/" + item["branch"])
        == item["head"],
        "registration remains or branch changed",
    )


def worktrees(inv, quick):
    for tree in trees():
        try:
            settled = settlement(tree) is not None
        except ERRORS as error:
            inv.keep("git", tree, explain(error))
            continue
        inv.offer(
            Action(
                "git",
                tree,
                "T3 settled over 72h; keep branch"
                if settled
                else "merged checkout; verify task is finished; keep branch",
                settled_checkout if settled else checkout,
                retire,
                recommended=settled,
            )
        )


def build(path, busy):
    nextjs = path.name == ".next"
    tree = path.parent if nextjs else path.parents[2]
    registration(tree, busy)
    rel = str(path.relative_to(tree))
    require(not git(tree, "ls-files", "--", rel), "tracked build files")
    git(tree, "check-ignore", "-q", "--", rel + "/")
    if nextjs:
        require(
            (path / "BUILD_ID").is_file() and (path / "build-manifest.json").is_file(),
            "unrecognized Next.js build",
        )
        known = {
            "BUILD_ID",
            "cache",
            "server",
            "static",
            "types",
            "diagnostics",
            "dev",
            "trace",
            "trace-build",
            "build",
            "standalone",
            "export",
            "turbopack",
        }
        require(
            all(
                p.name in known
                or p.name.endswith(("-manifest.json", ".nft.json"))
                or p.name
                in {
                    "package.json",
                    "required-server-files.json",
                    "required-server-files.js",
                    "export-marker.json",
                    "next-server.js",
                    "routes-manifest.json",
                }
                for p in path.iterdir()
            ),
            "mixed Next.js output",
        )
    else:
        tag = tree / "target/CACHEDIR.TAG"
        owned(tag)
        require(
            tag.read_bytes().startswith(b"Signature: 8a477f597d28d172789f06886806bc55")
            and (tree / "Cargo.toml").is_file(),
            "unrecognized Cargo cache",
        )
        require(
            all(
                p.is_dir() and re.fullmatch(r"[\w-]+-[a-z0-9]{8,}", p.name) for p in path.iterdir()
            ),
            "mixed Cargo cache",
        )
    return snapshot(path, busy)


def builds(inv, quick):
    for tree in trees():
        for rel in (".next", "target/debug/incremental", "target/release/incremental"):
            path = tree / rel
            if path.is_dir():
                inv.offer(Action("builds", path, "ignored build output inactive for 24h", build))
