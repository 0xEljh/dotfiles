import json
import os
import re
import subprocess

UNIT = "pr-maintenance-health.service"


def _latest(*args: str) -> str:
    return subprocess.run(
        ["journalctl", "-q", "-n1", "--no-pager", *args],
        check=True, capture_output=True, text=True, timeout=10,
    ).stdout.strip()


def worker_outage_key() -> str | None:
    invocation = os.environ.get("MONITOR_INVOCATION_ID", "")
    if not re.fullmatch(r"[a-fA-F0-9]{32}", invocation):
        return None
    try:
        entry = json.loads(_latest("-o", "json", "--output-fields=MESSAGE", f"_SYSTEMD_UNIT={UNIT}",
                                   f"_SYSTEMD_INVOCATION_ID={invocation}"))
        report = json.loads(entry["MESSAGE"])
        if report.get("paging_issue_codes") != ["worker_transport_failures"]:
            return None
        # A late notifier must not consume the alert for an outage after recovery.
        seconds, micros = divmod(int(entry["__REALTIME_TIMESTAMP"]) - 1, 1_000_000)
        last_ok = _latest(f"--until=@{seconds}.{micros:06d}", "-o", "json", "--output-fields=JOB_RESULT", f"UNIT={UNIT}",
                          "MESSAGE_ID=39f53479d3a045ac8e11786248231fbf", "JOB_RESULT=done")
        if not last_ok:
            return None
        cursor = json.loads(last_ok)["__CURSOR"]
        return f"{UNIT}/worker-outage/{cursor}"
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError, KeyError, TypeError):
        return None  # Missing evidence must not suppress a failure alert.
