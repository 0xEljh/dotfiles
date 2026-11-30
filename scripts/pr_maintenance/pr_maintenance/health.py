from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass

from .common import STAGES, TERMINAL, canonical, digest, first_secret
from .coordinator import DEADLINE_PAUSE
from .reporting import stage_title


HELD_STATES = frozenset({"inspection_required", "deadline_exceeded", "publication_unknown"})
ATTEMPT_REASONS = {
    "inspection_required": "The worker retained this attempt because it could not establish a safe outcome.",
    "deadline_exceeded": "The attempt exceeded its deadline and still needs inspection.",
    "publication_unknown": "The worker could not confirm whether the candidate was published.",
    "stuck_cancellation": "Cancellation still has not confirmed that the attempt stopped and released ownership.",
}
# Publication authorization rejection already has its own coordinator notice.
NON_PAGING_ISSUES = {*ATTEMPT_REASONS, "publication_rejected"}
MAX_CANCELLATION_SAMPLE_GAP = 900


@dataclass
class AttemptObservation:
    id: str
    pr_id: int
    repository: str
    number: int
    stage: str
    issues: set[str]
    cancelling: bool


def attempt_observations(coordinator) -> list[AttemptObservation]:
    observations = []
    for row in coordinator.db.execute("""
        SELECT a.id, a.pr_id, a.stage, a.state, a.result, s.state AS stage_state,
               w.lifecycle_state, w.paused_reason, w.repository, w.number, d.value AS deadline_attempt
        FROM attempts a
        LEFT JOIN stages s ON s.active_attempt_id=a.id AND s.pr_id=a.pr_id AND s.kind=a.stage
        JOIN workflows w ON w.pr_id=a.pr_id
        LEFT JOIN meta d ON d.key='deadline_pause:' || w.pr_id
        ORDER BY a.created_at, a.id
    """):
        issues = {row["state"], row["stage_state"]} & HELD_STATES
        # Even a terminal acknowledgement does not clear the operator's inspection pause.
        if (row["deadline_attempt"] == row["id"] and row["lifecycle_state"] == "paused"
                and row["paused_reason"] == DEADLINE_PAUSE):
            issues.add("deadline_exceeded")
        cancelling = row["state"] not in TERMINAL and "cancel_requested" in (
            row["state"], row["stage_state"], row["lifecycle_state"]
        )
        if cancelling:
            # Cancellation can replace the worker state without resolving a push.
            if json.loads(row["result"]).get("publication_state") in {"unknown", "push_in_flight"}:
                issues.add("publication_unknown")
        if issues or cancelling:
            observations.append(AttemptObservation(row["id"], row["pr_id"], row["repository"],
                                                   row["number"], row["stage"], issues, cancelling))
    return observations


def stuck_cancellations(coordinator, observations, *, at, record=False) -> set[str]:
    previous = json.loads(coordinator.meta("health_cancellation_observations", "{}"))
    checked = previous.get("checked_at")
    continuous = checked is not None and 0 <= at - checked <= MAX_CANCELLATION_SAMPLE_GAP
    since = previous.get("since", {}) if continuous else {}
    current = {row.id: since.get(row.id, at) for row in observations if row.cancelling}
    if record:
        if current:
            coordinator.db.execute("INSERT OR REPLACE INTO meta VALUES ('health_cancellation_observations', ?)",
                                   (canonical({"checked_at": at, "since": current}),))
        elif previous:
            coordinator.db.execute("DELETE FROM meta WHERE key='health_cancellation_observations'")
    return {attempt for attempt, start in current.items()
            if at - start >= coordinator.config.get("cancellation_notice_after", 1800)}


def snapshot(coordinator, reports: dict, *, at: float, observations=None, stuck=None) -> dict:
    """Describe ledger evidence; only allowlisted codes and counts leave in JSON."""
    config = coordinator.config
    last_tick = coordinator.meta("last_tick")
    last_tick = float(last_tick) if last_tick is not None else None
    tick_age = max(0, at - last_tick) if last_tick is not None else None
    live = tick_age is not None and tick_age <= config.get("health_stale_after", 900)
    failures = int(coordinator.meta("worker_pass_failures", coordinator.meta("worker_connect_failures", "0")))
    retry_at = coordinator.meta("worker_retry_at")
    last_contact = coordinator.db.execute("SELECT MAX(last_contact) FROM attempts").fetchone()[0]
    recovery_hold = bool(coordinator.meta("recovery_hold"))
    if observations is None:
        observations = attempt_observations(coordinator)
    if stuck is None:
        stuck = stuck_cancellations(coordinator, observations, at=at)
    counts = Counter(issue for row in observations for issue in row.issues)
    operational = []
    if config["execution_enabled"] and failures > 0:
        operational.append("worker_transport_failures")
    if recovery_hold:
        operational.append("recovery_hold")
    if coordinator.db.execute("""
        SELECT 1 FROM meta m JOIN attempts a ON m.key='publication_rejected:' || a.id
        JOIN stages s ON s.active_attempt_id=a.id
        JOIN workflows w ON w.pr_id=a.pr_id
        WHERE a.state='ready_to_publish' AND w.lifecycle_state='active' LIMIT 1
    """).fetchone():
        operational.append("publication_rejected")
    operational.extend(sorted(counts))
    if "deadline_exceeded" not in counts and coordinator.db.execute("""
        SELECT 1 FROM workflows WHERE lifecycle_state='paused' AND paused_reason=? LIMIT 1
    """, (DEADLINE_PAUSE,)).fetchone():
        # A pause from an older tick has no reliable attempt identity. The
        # coordinator's workflow-level pause notice still covers it.
        operational.append("deadline_exceeded")
    report_age = reports["oldest_pending_age"]
    if report_age is not None and report_age > config.get("report_stale_after", 900):
        operational.append("stale_pending_reports")
    if stuck:
        operational.append("stuck_cancellation")
    issue_codes = ([] if live else ["stale_tick"]) + operational
    paging = [code for code in issue_codes if code not in NON_PAGING_ISSUES and (
        code != "worker_transport_failures" or failures >= config.get("worker_failure_page_after", 3)
    )]
    return {
        "healthy": live and not operational,
        "live": live,
        "ready": not operational,
        "issue_codes": issue_codes,
        "paging_issue_codes": paging,
        "execution_enabled": bool(config["execution_enabled"]),
        "tick": {"last_completed_at": last_tick, "age": tick_age},
        "worker": {
            "transport_failures": failures,
            "retry_at": float(retry_at) if retry_at is not None else None,
            "last_contact": last_contact,
            "contact_age": max(0, at - last_contact) if last_contact is not None else None,
        },
        "held_attempts": sum(bool(row.issues) for row in observations),
        "attempt_issues": dict(sorted(counts.items())),
        "pending_cancellations": sum(row.cancelling for row in observations),
        "stuck_cancellations": len(stuck),
        "recovery_hold": recovery_hold,
        "reports": reports,
    }


def enqueue_attempt_notices(outbox, observations, stuck, inspection):
    for row in observations:
        issues = row.issues | ({"stuck_cancellation"} if row.id in stuck else set())
        if not issues:
            continue
        repo = row.repository
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo) or first_secret(repo):
            repo = "PR"
        label = f"{repo} #{row.number}"
        stage = stage_title(row.stage) if row.stage in STAGES else "Unknown stage"
        identity = row.id if re.fullmatch(r"[0-9a-f-]{36}", row.id) else "withheld"
        for issue in sorted(issues):
            headline = "cancellation stuck" if issue == "stuck_cancellation" else "needs inspection"
            text = (f"PR maintenance: {headline} · {label}\n"
                    f"Stage: {stage}\nAttempt: {identity}\n\n{ATTEMPT_REASONS[issue]}\n"
                    f"Work is retained. Check the attempt before retrying or publishing.\n\n{inspection}")
            outbox.enqueue(f"health-attempt:{digest(row.id)}:{issue}", row.pr_id, text)
