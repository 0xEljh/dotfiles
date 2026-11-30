"""Send new, unresolved Claude Agent validation issues to the private owner."""

import hashlib
import json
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
    "wrong_provider": "agent requires the Claude Agent SDK provider",
    "catalog_unavailable": "could not read the installed Claude Agent SDK catalog",
}
CATALOG_UNAVAILABLE = ("catalog", "-", "catalog_unavailable")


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


def remember(path, issues):
    with NamedTemporaryFile(
        mode="w", dir=path.parent, encoding="utf-8", delete=False
    ) as stream:
        staged = Path(stream.name)
        try:
            json.dump(sorted(issues), stream)
            stream.close()
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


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
        remember(state, delivered)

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
    result = subprocess.run(
        [sender], input="\n".join(lines), capture_output=True, text=True, timeout=70
    )
    if result.returncode:
        print(
            "Telegram delivery failed; unresolved issues will be retried",
            file=sys.stderr,
        )
        return 1
    confirm_delivery(result.stdout)
    remember(state, delivered | set(batch))
    print(f"Telegram accepted {len(batch)} new Claude Agent validation issue(s)")


if __name__ == "__main__":
    try:
        validator, sender, state, host = sys.argv[1:]
        sys.exit(notify(validator, sender, Path(state), host))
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
            "Could not read agent validation state or confirm Telegram delivery; see local logs"
        )
