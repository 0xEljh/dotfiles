from __future__ import annotations

import argparse
import fcntl
import json
import logging
import os
import shlex
import socket
import sqlite3
import sys
import time
import traceback
from pathlib import Path

from .common import Blocked, canonical, check_secrets, first_secret, sqlite_busy, transaction
from .config import load
from .coordinator import Coordinator
from .diagnostics import retain_diagnostic
from .health import attempt_observations, enqueue_attempt_notices, snapshot, stuck_cancellations


MONITOR_DELIVERY_BUDGET = 240  # Leave time for the ledger check within the five-minute interval.


def parser():
    result = argparse.ArgumentParser(description="Private PR maintenance coordinator (no deployment)")
    result.add_argument("--config", required=True)
    sub = result.add_subparsers(dest="command", required=True)
    for command in ("tick", "status", "serve", "inventory"):
        sub.add_parser(command)
    sub.add_parser("health").add_argument("--monitor", action="store_true",
                                         help="enqueue private notices and fail only for service-wide issues")
    for command in ("pause", "resume", "cancel", "enroll", "retry-stage"):
        child = sub.add_parser(command)
        child.add_argument("pr_id", type=int, help="immutable numeric GitHub pull request ID, not PR number")
        if command == "retry-stage":
            child.add_argument("stage", choices=("deep_modules", "cleanup", "feedback", "conflicts"))
        child.add_argument("--reason", required=True)
    return result


def _sender(config):
    from .reporting import BotSender, PermanentDeliveryError

    command = config.get("report_command")
    if not isinstance(command, list) or not command or any(not isinstance(v, str) for v in command):
        raise PermanentDeliveryError("configure a fixed private bot report_command before running the service")
    return BotSender(command)


def _deliver(config, outbox, sender=None, *, start_before=None):
    # Outbox retry backoff can expire before a slow sender returns. Keep a
    # separate process lock across validation and delivery, not just the DB CAS.
    lock = Path(config["database"]).with_suffix(".delivery.lock")
    with lock.open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        outbox.deliver(sender if sender is not None else _sender(config), start_before=start_before)
    return True


def _inspection(config, config_path):
    host = socket.gethostname()
    text = (f"Private status on {host}:\n"
            f"pr-maintenance --config {shlex.quote(str(Path(config_path).resolve()))} status\n"
            f"Private diagnostics: {Path(config['database']).resolve().parent / 'diagnostics'}")
    if first_secret(text):
        host = "the coordinator (host withheld)" if first_secret(host) else host
        return f"Inspect private coordinator status and diagnostics on {host}. Inspection paths withheld."
    return text


def _health_snapshot(config):
    from .reporting import Outbox

    c = Coordinator(config["database"], config, connection_timeout=1, readonly=True)
    try:
        c.db.execute("BEGIN")
        return snapshot(c, Outbox(c.db, initialize=False).status(), at=time.time())
    finally:
        c.db.close()


def _monitor(config, c, outbox, config_path):
    from .reporting import REPORT_REQUEST_TIMEOUT, PermanentDeliveryError, TransientDeliveryError

    # The tick's file lock protects PR control, not health reporting. Commit
    # the observation and its notices together before taking the delivery lock.
    with transaction(c.db):
        at = time.time()
        observations = attempt_observations(c)
        stuck = stuck_cancellations(c, observations, at=at, record=True)
        result = snapshot(c, outbox.status(), at=at, observations=observations, stuck=stuck)
        enqueue_attempt_notices(outbox, observations, stuck, _inspection(config, config_path))
        next_attempt = outbox.status()["next_attempt"]
    if next_attempt is None or next_attempt > time.time():
        result["report_delivery"] = "idle" if next_attempt is None else "deferred"
    else:
        try:
            # Start the budget before destination validation. Only claim another
            # part if there is time for its full request timeout.
            start_before = time.monotonic() + MONITOR_DELIVERY_BUDGET - REPORT_REQUEST_TIMEOUT
            delivered = _deliver(config, outbox, start_before=start_before)
        except (PermanentDeliveryError, TransientDeliveryError):
            result["report_delivery"] = "sender_unavailable"
        else:
            result["report_delivery"] = "attempted" if delivered else "skipped_delivery_busy"
    return result


def _health(config, config_path, *, monitor):
    from .reporting import Outbox

    if not Path(config["database"]).is_file():
        raise Blocked("coordinator database is missing; inspect service startup")
    if not monitor:
        result = _health_snapshot(config)
        print(canonical(result))
        return int(not result["healthy"])

    c = None
    try:
        c = Coordinator(config["database"], config, connection_timeout=1)
        result = _monitor(config, c, Outbox(c.db, now=lambda: time.time()), config_path)
    except sqlite3.OperationalError as error:
        if not sqlite_busy(error):
            raise
        result = _health_snapshot(config)
        result["report_delivery"] = "deferred_database_busy"
    finally:
        if c is not None:
            c.db.close()
    print(canonical(result))
    return int(bool(result["paging_issue_codes"]))


def _diagnostic_reference(config, command, error):
    if config is None:
        return "private diagnostic unavailable (configuration not loaded)"
    try:
        reference = retain_diagnostic(config["database"], "coordinator_exception", command=command,
                                      exception_type=type(error).__name__, traceback=traceback.format_exc())
    except Exception:
        reference = None
    if reference is None:
        return "private diagnostic storage failed"
    return f"private diagnostic reference: {reference.name}"


def _run_tick(config, config_path, c, outbox, lock):
    from .github import GitHub
    from .service import Service
    from .transport import SSHWorker

    sender = _sender(config)  # Validate before dispatch, outside the operator lock.
    with lock.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        worker = SSHWorker(config) if config["execution_enabled"] else None
        github = GitHub(config | {"github_retry_at": float(c.meta("github_retry_at", "0"))})
        service = Service(c, github, worker, outbox)
        try:
            service.tick()
        except Exception as error:
            failure = error
            # External diagnostics may contain private URLs, payloads, or credentials.
            service.notice(f"tick-failed:{int(time.time() // 3600)}", None,
                           "PR maintenance: poll failed\n"
                           "Attempts and publication state retained. Inspect them and GitHub integration access before retrying.\n\n"
                           + _inspection(config, config_path))
        else:
            failure = None
        finally:
            c.db.execute("INSERT OR REPLACE INTO meta VALUES ('github_retry_at',?)", (str(github.retry_at),))
    _deliver(config, outbox, sender)
    if failure is not None:
        raise failure
    print(canonical({"tick": "complete", "execution_enabled": config["execution_enabled"], "reports": outbox.status()}))
    return 0


def main(argv=None):
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = parser().parse_args(argv)
    config = None
    c = None
    try:
        config = load(args.config)
        if args.command == "health":
            return _health(config, args.config, monitor=args.monitor)
        c = Coordinator(config["database"], config)
        if args.command == "serve":
            from .webhook import serve

            # The webhook owns a connection per request, not the shared tick connection.
            def apply(delivery_id, event, payload, received_at):
                coordinator = Coordinator(config["database"], config, connection_timeout=2)
                try:
                    return coordinator.delivery(delivery_id, event, payload, received_at)
                finally:
                    coordinator.db.close()

            return serve(config, apply)
        from .reporting import Outbox

        outbox = Outbox(c.db)
        if args.command == "status":
            print(json.dumps(c.status() | {"reports": outbox.status()}, indent=2))
            return 0
        # Serialize complete tick/control operations, but not webhook acknowledgement.
        lock = Path(config["database"]).with_suffix(".operator.lock")
        if args.command == "tick":
            return _run_tick(config, args.config, c, outbox, lock)
        with lock.open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            if args.command in {"pause", "resume", "cancel", "enroll", "retry-stage"}:
                check_secrets(args.reason)
                c.control(args.command, args.pr_id, getattr(args, "stage", None), args.reason)
                print(canonical({"pr_id": args.pr_id, "state": c.workflow(args.pr_id)["lifecycle_state"]}))
                return 0
            if args.command == "inventory":
                c.db.execute("INSERT OR REPLACE INTO meta VALUES ('inventory_required','1')")
                print("Full open-PR inventory requested; next tick applies the existing enablement watermark.")
                return 0
    except (Blocked, ValueError) as error:
        # Only our content-free operator diagnostics are printed.
        if isinstance(error, Blocked):
            print(f"blocked: {error}", file=sys.stderr)
        elif args.command == "health" and not args.monitor:
            print("health check failed: invalid configuration or ledger", file=sys.stderr)
        else:
            print("invalid configuration or external response; " + _diagnostic_reference(config, args.command, error), file=sys.stderr)
        return 2
    except Exception as error:
        if args.command == "health" and not args.monitor:
            print("health check failed: could not read coordinator ledger", file=sys.stderr)
        else:
            print("coordinator failed; " + _diagnostic_reference(config, args.command, error), file=sys.stderr)
        return 1
    finally:
        if c is not None:
            c.db.close()


if __name__ == "__main__":
    raise SystemExit(main())
