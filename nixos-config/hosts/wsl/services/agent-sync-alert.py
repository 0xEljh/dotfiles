"""Send Claude Agent validation and runtime failure alerts to the private owner."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile


PROBLEMS = {
    "model_unavailable": "model unavailable in the installed plugin",
    "variant_unavailable": "effort unavailable in the installed plugin",
    "agent_not_allowed": "agent not allowed by the installed plugin",
    "catalog_unavailable": "could not read the installed Claude Agent SDK catalog",
}
CATALOG_UNAVAILABLE = ("catalog", "-", "catalog_unavailable")
RUNTIME_ERRORS = {
    "routing": (
        r"Agent (?:[\w./-]+|<missing>) is not allowed to use Claude Agent",
        "Wrong agent selected. Launch the named reviewer, not a generic agent with the Claude model.",
    ),
    "model_policy": (
        r"Model policy violation: unsupported claude-agent model [^\r\n]+",
        "The Claude Agent reviewer requested an unsupported model.",
    ),
    "login_status": (
        r"The Nix-provided Claude executable did not report a login status"
        r"|OPENCODE_CLAUDE_CLI must name the Nix-provided Claude executable",
        "Claude login status could not be checked. Run `claude auth status` on the review host.",
    ),
    "signed_out": (
        r"Run `claude auth login` before using Claude Agent",
        "Claude is signed out or not using a Claude account login. Run `claude auth login`.",
    ),
    "integration": (
        r"Connect the Claude Agent integration"
        r"|Claude Agent (?:could not resolve its (?:connection|credential)"
        r"|could not report its login status|authentication sentinel is missing)",
        "OpenCode could not authenticate the Claude Agent integration. Check `/connect`.",
    ),
    "tools": (
        r"Claude Agent does not accept OpenCode tool declarations",
        "OpenCode sent incompatible tool declarations to the Claude reviewer.",
    ),
}
RUNTIME_LINE = re.compile(
    r'^timestamp=(\S+) level=ERROR run=[a-f0-9]+ message="Failed to drain Session" '
    r'cause="(?:Error|Session\.StepFailedError): (.*?)" role=server sessionID=[\w-]+$'
)
LOG_WINDOW = timedelta(minutes=15)
COOLDOWN = timedelta(minutes=30)
MAX_LOG_BYTES = 4 * 1024 * 1024


def safe_label(value):
    if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/#-]{0,119}", value):
        return value
    return "(see journal)"


def issues_from(raw):
    rows = json.loads(raw)
    if not isinstance(rows, list):
        raise ValueError("expected an issue list")
    issues = set()
    for row in rows:
        if (
            not isinstance(row, list)
            or len(row) != 3
            or any(not isinstance(item, str) for item in row)
            or row[2] not in PROBLEMS
        ):
            raise ValueError("invalid issue")
        issues.add(tuple(row))
    if any(row[2] == "catalog_unavailable" for row in issues) and issues != {
        CATALOG_UNAVAILABLE
    }:
        raise ValueError("invalid catalog outage result")
    return issues


def confirm_delivery(raw):
    def decode_ack(pairs):
        if len(pairs) != 1 or pairs[0][0] != "message_id":
            raise ValueError("invalid delivery acknowledgement")
        return dict(pairs)

    ack = json.loads(raw, object_pairs_hook=decode_ack)
    if (
        not isinstance(ack, dict)
        or type(ack["message_id"]) is not int
        or ack["message_id"] <= 0
    ):
        raise ValueError("invalid delivery acknowledgement")


def remember(path, data):
    with NamedTemporaryFile(
        mode="w", dir=path.parent, encoding="utf-8", delete=False
    ) as stream:
        staged = Path(stream.name)
        try:
            json.dump(data, stream, sort_keys=True)
            stream.close()
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def send(sender, lines):
    result = subprocess.run(
        [sender], input="\n".join(lines), capture_output=True, text=True, timeout=70
    )
    if result.returncode:
        raise ValueError("Telegram sender failed")
    confirm_delivery(result.stdout)


def recent_runtime_failures(log, now):
    try:
        with log.open("rb") as stream:
            size = stream.seek(0, os.SEEK_END)
            start = max(0, size - MAX_LOG_BYTES)
            stream.seek(max(0, start - 1))
            partial = start > 0 and stream.read(1) != b"\n"
            lines = stream.read(size - start).split(b"\n")
    except FileNotFoundError:
        return set()

    failures = set()
    # Ignore the truncated first record and the uncommitted last record.
    for raw in lines[partial:-1]:
        if b' message="Failed to drain Session" cause=' not in raw:
            continue
        match = RUNTIME_LINE.fullmatch(raw.decode("utf-8", errors="replace"))
        if not match:
            continue
        try:
            when = datetime.fromisoformat(match[1])
        except ValueError:
            continue
        if when.tzinfo is None or not now - LOG_WINDOW <= when <= now:
            continue
        cause = match[2].split(r"\n", 1)[0]
        for code, (pattern, _) in RUNTIME_ERRORS.items():
            if re.fullmatch(pattern, cause):
                failures.add(code)
                break
    return failures


def notify_runtime(log, sender, state, host):
    now = datetime.now(timezone.utc)
    failures = recent_runtime_failures(log, now)
    if not failures:
        return
    try:
        delivered = json.loads(state.read_text(encoding="utf-8"))
        if not isinstance(delivered, dict) or any(
            key not in RUNTIME_ERRORS or type(value) is not int
            for key, value in delivered.items()
        ):
            raise ValueError("invalid runtime delivery state")
    except FileNotFoundError:
        delivered = {}
    cutoff = (now - COOLDOWN).timestamp()
    batch = [key for key in sorted(failures) if delivered.get(key, 0) <= cutoff]
    if not batch:
        return
    send(sender, [
        f"Claude review failed on {safe_label(host)}",
        *(RUNTIME_ERRORS[key][1] for key in batch),
        "Details: ~/.local/share/opencode/log/opencode.log",
    ])
    delivered.update(dict.fromkeys(batch, math.ceil(datetime.now(timezone.utc).timestamp())))
    remember(state, delivered)
    print(f"Telegram accepted {len(batch)} Claude review failure reason(s)")


def notify(validator, sender, state, host):
    # The validator doesn't need Telegram credentials (including for failures).
    result = subprocess.run(
        [validator, "--check", "--json"],
        env={"HOME": os.environ["HOME"], "PATH": os.defpath},
        capture_output=True,
        text=True,
        timeout=10,
    )
    issues = issues_from(result.stdout)
    if result.returncode != bool(issues):
        raise ValueError("could not complete validation")
    current = {
        hashlib.sha256(json.dumps(issue).encode()).hexdigest(): issue
        for issue in sorted(issues)
    }

    try:
        saved = json.loads(state.read_text(encoding="utf-8"))
        if not isinstance(saved, list) or any(
            not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{64}", key)
            for key in saved
        ):
            raise ValueError("invalid delivery state")
        previous = set(saved)
    except FileNotFoundError:
        previous = set()
    # An unreadable catalog says nothing about whether a prior pin was fixed.
    delivered = (
        previous if issues == {CATALOG_UNAVAILABLE} else previous & current.keys()
    )
    if delivered != previous:
        remember(state, sorted(delivered))

    # Ten bounded rows fit comfortably in one private Telegram message.
    batch = [key for key in current if key not in delivered][:10]
    if not batch:
        return
    lines = [f"Claude Agent validation on {safe_label(host)}"]
    for key in batch:
        agent, pin, code = current[key]
        if code == "catalog_unavailable":
            lines.append(PROBLEMS[code])
        else:
            lines.append(f"{safe_label(agent)} · {safe_label(pin)}: {PROBLEMS[code]}")
    lines += [
        "Sync continues; no model was substituted.",
        "Details: journalctl --user -u ai-agent-sync",
    ]
    send(sender, lines)
    remember(state, sorted(delivered | set(batch)))
    print(f"Telegram accepted {len(batch)} new Claude Agent validation issue(s)")


if __name__ == "__main__":
    try:
        if sys.argv[1:2] == ["--runtime"]:
            log, sender, state, host = sys.argv[2:]
            notify_runtime(Path(log), sender, Path(state), host)
        else:
            validator, sender, state, host = sys.argv[1:]
            notify(validator, sender, Path(state), host)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        RecursionError,
        subprocess.SubprocessError,
    ):
        # Do not echo validator output, sender output, or Telegram credentials.
        sys.exit(
            "Could not check Claude Agent alerts or confirm Telegram delivery; see local logs"
        )
