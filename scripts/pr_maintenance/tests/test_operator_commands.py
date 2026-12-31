"""Nix consumer check; uses only a disposable profile and fake release roots."""

import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.fixture
def operator_profile(tmp_path):
    profile = tmp_path / "profiles/profile"
    profile.parent.mkdir()
    yield profile
    # Nix profile generations are GC roots. Remove only this test's own leaves.
    for leaf in profile.parent.iterdir():
        leaf.unlink()


@pytest.mark.skipif(not shutil.which("nix-build"), reason="requires Nix and a nixpkgs search path")
def test_operator_commands_follow_release_roots_without_losing_worker_wrapper(tmp_path, operator_profile):
    package_file = Path(__file__).resolve().parents[3] / "nixos-config/packages/pr-maintenance-commands"
    release = tmp_path / "release with '$ characters"
    profile = operator_profile
    fallback = tmp_path / "fallback"
    fallback.mkdir()

    def endpoint(path, label, code):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"#!/bin/sh\nprintf '%s\\0' '{label}' \"$@\"\nexit {code}\n")
        path.chmod(0o755)

    endpoint(release / "package/bin/pr-maintenance", "coordinator", 17)
    endpoint(release / "package/bin/pr-worker", "raw-worker", 99)
    for version in (1, 2):
        endpoint(release / f"worker-{version}/bin/pr-worker", f"pinned-worker-{version}", 23)
    (release / "worker").symlink_to("worker-1")
    endpoint(fallback / "pr-worker", "stale-system-worker", 99)

    def nix(*args):
        return subprocess.check_output(["nix", "--offline", "profile", *args, "--profile", str(profile)], text=True)

    expression = f"""{{ releaseDirectory }}:
      let pkgs = import <nixpkgs> {{}};
      in pkgs.callPackage {package_file} {{ inherit releaseDirectory; }}
    """
    output = subprocess.check_output([
        "nix-build", "--no-out-link", "--expr", expression,
        "--argstr", "releaseDirectory", str(release),
    ], text=True).strip()
    nix("add", output)
    first_generation = profile.resolve()
    manifest = json.loads(nix("list", "--json"))["elements"]
    assert len(manifest) == 1
    entry = next(iter(manifest))

    # This PATH imitates profile precedence over the retained system commands.
    environment = {**os.environ, "PATH": f"{profile}/bin:{fallback}"}
    arguments = ["--config", "a config.json", "", "one\ntwo", "$(not-a-command)", "*"]

    def command(name):
        return subprocess.run([name, *arguments], env=environment, capture_output=True)

    coordinator = command("pr-maintenance")
    assert coordinator.returncode == 17
    assert coordinator.stdout.split(b"\0") == [b"coordinator", *(s.encode() for s in arguments), b""]
    worker = command("pr-worker")
    assert worker.returncode == 23
    assert worker.stdout.split(b"\0") == [b"pinned-worker-1", *(s.encode() for s in arguments), b""]

    (release / "worker").unlink()
    (release / "worker").symlink_to("worker-2")
    assert command("pr-worker").stdout.startswith(b"pinned-worker-2\0")
    assert profile.resolve() == first_generation

    (release / "worker").unlink()
    missing = command("pr-worker")
    assert missing.returncode != 0
    assert missing.stdout == b""  # Do not fall back to either stale or raw workers.

    # Named removal must retain unrelated packages. Profile rollback restores both.
    unrelated = subprocess.check_output([
        "nix-build", "--no-out-link", "--expr",
        '(import <nixpkgs> {}).writeShellScriptBin "unrelated-command" "exit 0"',
    ], text=True).strip()
    nix("add", unrelated)
    nix("remove", entry)
    assert (profile / "bin/unrelated-command").exists()
    assert not (profile / "bin/pr-worker").exists()
    nix("rollback")
    assert (profile / "bin/pr-worker").exists()
    assert (profile / "bin/unrelated-command").exists()
