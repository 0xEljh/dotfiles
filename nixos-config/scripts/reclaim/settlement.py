"""Read T3's local thread projections. Only a positive match can authorize cleanup."""

from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import time

from core import DAY, Preserve, owned, require


# Match the expression in T3's worktree path index. Include archived and deleted rows.
PATH_KEY = r"""CASE WHEN json_valid(payload_json)
    THEN lower(rtrim(replace(trim(json_extract(payload_json, '$.worktreePath')), '\', '/'), '/'))
    END"""
FINISHED = {
    "runs": {"completed", "cancelled", "failed", "interrupted", "rolled_back"},
    "runtime_requests": {"resolved", "expired", "cancelled"},
    "context_handoffs": {"ready"},
    "provider_sessions": {"stopped"},
    "provider_threads": {"idle", "not_loaded"},
    "provider_turns": {"completed", "cancelled", "failed", "interrupted"},
}


def inactive(db, key):
    for table, allowed in FINISHED.items():
        fields = "status, payload_json" if table == "provider_threads" else "status"
        sql = f"SELECT {fields} FROM orchestration_v2_projection_{table} WHERE thread_id=?"
        for row in db.execute(sql, (key,)):
            require(row[0] in allowed, f"unresolved T3 {table}")
            if table == "provider_threads":
                require(
                    not json.loads(row[1]).get("pendingBackgroundTasks"), "pending provider task"
                )
    for status, delivery in db.execute(
        "SELECT status, completion_delivery_state FROM orchestration_v2_projection_subagents "
        "WHERE thread_id=? OR child_thread_id=?",
        (key, key),
    ):
        require(
            status in {"completed", "failed", "interrupted", "cancelled"}
            and delivery in {None, "acknowledged", "delivered", "disposed"},
            "unfinished T3 delegation",
        )
    pending = db.execute(
        """SELECT 1 FROM orchestration_v2_projection_context_transfers
           WHERE (source_thread_id=:id OR target_thread_id=:id) AND status IS NOT 'consumed'
           UNION ALL SELECT 1 FROM scheduled_tasks
           WHERE (enabled AND thread_id=:id) OR pending_outcome_thread_id=:id
           UNION ALL SELECT 1 FROM pending_settle_scripts WHERE thread_id=:id""",
        {"id": key},
    )
    require(pending.fetchone() is None, "pending T3 transfer, schedule or settle script")


def timestamp(value):
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(stamp.tzinfo is not None, "missing T3 time zone")
    return stamp.timestamp()


def settlement(tree):
    """Return sorted evidence, or None for an unassociated checkout."""
    path = Path.home() / ".t3/userdata/statev2.sqlite"
    if tree.parent.parent != Path.home() / ".t3/worktrees" or not path.exists():
        return None
    owned(path)
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            rows = db.execute(
                f"""SELECT thread_id, payload_json FROM orchestration_v2_projection_threads
                    WHERE {PATH_KEY} = lower(:path)
                       OR {PATH_KEY} >= lower(:path) || '/' AND {PATH_KEY} < lower(:path) || '0'
                    ORDER BY thread_id""",
                {"path": str(tree)},
            )
            cutoff = time.time() - 3 * DAY
            evidence = []
            for key, payload in rows:
                row = json.loads(payload)
                require(row["id"] == key and row["worktreePath"] == str(tree), "ambiguous T3 path")
                require(
                    row.get("settledOverride") == "settled" and row.get("settledAt"),
                    "unsettled T3 thread",
                )
                settled = timestamp(row["settledAt"])
                require(
                    settled < cutoff and timestamp(row["updatedAt"]) < cutoff,
                    "T3 settlement or activity within 72 hours",
                )
                require(
                    not row.get("unsettledAt") or timestamp(row["unsettledAt"]) < settled,
                    "reopened T3 thread",
                )
                require(
                    not (row.get("limitRecovery") or {}).get("autoResume")
                    and not row.get("handoff"),
                    "T3 resume or handoff",
                )
                inactive(db, key)
                evidence.append((key, row["branch"], row["settledAt"], row["updatedAt"]))
            return evidence or None
    except (sqlite3.Error, ValueError, TypeError, AttributeError, KeyError, OverflowError) as error:
        raise Preserve("unreadable or incompatible T3 state") from error
