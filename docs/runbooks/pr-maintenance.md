# Operate PR maintenance

## Inspect the deployed private-organization pilot

Inspect the live scope and model settings in `/etc/pr-maintenance/coordinator.json`.
Check that `models` lists `openai/gpt-6.2-sol#medium` for `deep_modules` and
`conflicts`, and `openai/gpt-6.3-astra#low` for `feedback`. Expect `build`
under `agents` for all three stages.
The refinement stage (`deep_modules`) uses both `designing-deep-modules` and
`cleanup-basic`. Verify that the worker can read both skills in `skills_dir`.
The pilot uses best-effort observations; these cannot prove detached processes stopped.

On sleeper-service, inspect the coordinator's system units:

```sh
~/.local/share/pr-maintenance/nix/package/bin/pr-maintenance --config /etc/pr-maintenance/coordinator.json status
systemctl status pr-maintenance.timer pr-maintenance.service
journalctl -u pr-maintenance.service -n 30
```

To prevent new dispatch while inspecting an incident, stop the coordinator timer:

```sh
sudo systemctl stop pr-maintenance.timer
```

Stopping the timer does not stop an in-flight stage or revoke an existing grant.
Use the per-PR pause/cancel controls for that. An unreachable worker or interrupted
best-effort attempt retains ownership; do not delete its ledger or checkout.

Nix-generated maintenance artifacts live under
`~/.local/share/pr-maintenance/nix/` as garbage-collection roots. The coordinator
uses system units on sleeper-service. The worker uses Nix-generated user units on
contents-may-differ. Its dependency-pinned SSH wrapper is
`~/.local/share/pr-maintenance/nix/worker/bin/pr-worker`, not a bootstrap script
or an assumed executable in the worker's older `/run/current-system`.

The migration activates only maintenance-specific Nix artifacts, not a complete
NixOS generation. The coordinator's `/etc/systemd/system` is immutable, so five
links in `/etc/systemd/system.control/` select the generated coordinator units.
Two `timers.target.wants/` links and one `multi-user.target.wants/` link in that
directory preserve startup enablement. Worker links in `~/.config/systemd/user/`
select generated worker units and take precedence over `/etc/systemd/user/`.
Advance or remove these selections explicitly during a future whole-host switch.
Retain old bootstrap releases and backups; they are not the active scheduler.
Never enable both user and system coordinator timers against the same database.
No public webhook is enabled.

Before resuming dispatch after any deployment, verify the exact configured worker
command through noninteractive strict SSH. Require the expected ledger identity,
matching Python package hashes on both hosts, and only one active coordinator
timer set. A successful SSH login or an active timer is not sufficient.

On sleeper-service, verify the configured read-only transport and compare its
ledger identity with the coordinator's previously accepted identity:

```sh
python3 - <<'PY'
import json, shlex, sqlite3, subprocess

with open('/etc/pr-maintenance/coordinator.json') as stream:
    config = json.load(stream)
command = shlex.join([config['worker_executable'], '--config', config['worker_config'], 'transport'])
result = subprocess.run([
    'ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
    '-o', 'ConnectTimeout=10', '-o', 'UserKnownHostsFile=' + config['known_hosts'],
    '--', config['worker_user'] + '@' + config['worker_host'], command,
], input='{"operation":"collect"}', text=True, capture_output=True, timeout=30)
assert result.returncode == 0, 'Worker transport failed; keep dispatch stopped'
response = json.loads(result.stdout)
database = sqlite3.connect('file:' + config['database'] + '?mode=ro', uri=True)
accepted = database.execute("SELECT value FROM meta WHERE key='worker_ledger_id'").fetchone()[0]
assert response['ledger_id'] == accepted, 'Ledger identity changed; keep dispatch stopped'
print('Transport verified; accepted ledger identity matches; attempts:', len(response['attempts']))
PY
```

On contents-may-differ, compare the worker's hashes with sleeper-service's.
Every module hash must match:

```sh
sha256sum ~/.local/share/pr-maintenance/nix/package/lib/pr-maintenance/pr_maintenance/*.py
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes sleeper-service 'sha256sum ~/.local/share/pr-maintenance/nix/package/lib/pr-maintenance/pr_maintenance/*.py'
```

On sleeper-service, `systemctl list-timers 'pr-maintenance*'` must show the system
coordinator timers. `systemctl --user list-timers 'pr-maintenance*'` must not show
active bootstrap coordinator timers. On contents-may-differ,
`systemctl --user show pr-maintenance-reconcile.service -p ExecStart -p FragmentPath`
must select the Nix-built worker wrapper and generated unit. Keep dispatch stopped
if any comparison fails. Backups retain the prior unit definitions and ledgers.

### Replace the targeted selections during a whole-host switch

1. Stop coordinator timers and ticks. Pause worker reconciliation, inspect active
   attempt units, and take consistent ledger, configuration, and unit backups.
   Do not restart the shared OpenCode server or delete retained attempts.
2. Build and inspect the intended full host generations. Keep dispatch stopped
   while replacing the targeted selections.
3. On sleeper-service, remove only the five backed-up `pr-maintenance*` unit links
   in `/etc/systemd/system.control/` and their three backed-up target-wants links.
   Preserve unrelated `.control` files. Remove the backed-up targeted
   `/etc/pr-maintenance/coordinator.json` link before the generation installs its
   own configured leaf.
4. On contents-may-differ, remove only the backed-up `pr-maintenance@.service`,
   `pr-maintenance-reconcile.service`, and `pr-maintenance-reconcile.timer` links
   from `~/.config/systemd/user/`. Remove the backed-up targeted worker JSON link
   before the generation installs its configured leaf. Preserve timer enablement
   and all private state.
5. Activate the intended generations and reload the managers. Advance the stable
   `~/.local/share/pr-maintenance/nix/worker` GC root to the newly built worker
   wrapper, or explicitly configure the coordinator to use the now-installed
   `/run/current-system/sw/bin/pr-worker`. Do not silently leave SSH on an older
   package while worker units select the new one.
6. Repeat exact transport, accepted-ledger identity, module-hash, and single-
   scheduler checks before starting timers. Confirm `FragmentPath`, `DropInPaths`,
   and `ExecStart` select the intended generation, not a stale targeted override.

## Provision a worker for a new repository

Obtain organization approval for GitHub App read access to Metadata, Contents,
Pull requests, and Checks. Keep the App key and bot token on sleeper-service, outside
the Nix store. Obtain the worker SSH host key through a trusted channel.

Use a private disposable PR to check the actual worker account's credentials,
tools, and session history before enabling dispatch. Use the existing OpenCode
server on WSL; a second server can put sessions in the wrong history. Keep
timers and public webhooks off during a supervised test. Inspect the session,
its children, and running tools after interruption. A successful supervised
push does not establish safe unattended cancellation or recovery.

## Inspect a delayed or blocked workflow

Use the strict `health` command for a read-only diagnosis:

```sh
~/.local/share/pr-maintenance/nix/package/bin/pr-maintenance --config /etc/pr-maintenance/coordinator.json health
```

Check `paging_issue_codes` to see which issues trigger the systemd alert. Read
`journalctl -u pr-maintenance-health.service -n 50 --no-pager`.
If the worker connection is the only paging issue and the journal shows a
previous successful run, Telegram sends one alert until the monitor succeeds
again. Missing history and other failures use the regular four-hour alert window.

If `feedback` is waiting, check whether `feedback_delay` has elapsed since
eligibility (900 seconds by default). Then check GitHub for outstanding review
requests, Codex `eyes` reactions, and pending review checks. The coordinator
waits for those signals to clear even after the delay expires. An empty comment
list does not skip the stage. The `feedback` agent independently reviews the
entire PR and fixes valid findings, including those from external reviewers.

For a private Telegram hold notice, inspect the named attempt. Marking the PR
draft and ready again does not clear the pause.

1. Run `pr-maintenance --config /etc/pr-maintenance/coordinator.json status` on
   sleeper-service. Record the PR ID, stage, attempt ID, and paused reason.
2. Inspect the coordinator journal and the worker's corresponding user unit.
   Keep logs private. Do not copy raw diffs, review bodies, or credentials into
   Telegram or public issues.
3. Open the recorded session in the configured OpenCode instance. Inspect its
   children, pending inputs, tools, and background processes as well as the
   supervising CLI.
4. Inspect the retained automation checkout and candidate commit. Compare the
   remote head with the recorded input and candidate. A candidate reachable from
   the remote head is published even if the push acknowledgement was lost.
5. For missing dependencies or inadequate verification, complete the reported
   setup as for an ordinary OpenCode task. Record verification in `result.json`.
6. After execution has stopped and publication is known, resume or explicitly
   retry the selected stage with an audit reason. Retained unpublished work is not
   silently replayed on a different remote head.

For a publication incident, `resume` also queues a fresh-epoch acknowledgement to
the worker. Confirm delivery in `status`; a local resume alone does not release
the worker's branch claim. The incident remains recorded after acknowledgement.

Before deploying, confirm that coordinator `publish_ttl` does not exceed worker
`authorization_max_seconds`. Transport and scheduling consume this window. An expired grant
requires a fresh handshake for the retained candidate, not another coding attempt
or a larger lifetime to compensate for clock skew.

The worker never switches or cleans a developer checkout. Do not delete failed
attempt directories to release ownership. No automatic retry is safe while an
earlier attempt might still edit or publish.

## Release inspected best-effort ownership

Inspect `status.attempts` for execution and publication status. For
`waiting_same_branch`, resolve the earlier owner's claim before an audited
`resume` on the waiting PR. Use best-effort recovery only if you accept that a
detached process could still be running.

1. Stop the coordinator timer on sleeper-service and wait for its current tick to
   finish. Stop the worker reconciliation timer and wait for reconciliation to
   finish. Do not stop the shared OpenCode server.
2. Back up both ledgers using SQLite's backup API. Preserve the owned checkout,
   candidate, sessions, and logs.
3. On sleeper-service, run the coordinator's `cancel PR_ID --reason '...'` command
   for the held workflow. This revokes future grants. Cancellation remains pending
   until worker ownership is resolved.
4. Inspect all recorded sessions, their inboxes and child sessions, registered
   shells and terminals, the worker unit, and the recorded verification process
   group. Inspect the retained candidate and remote branch.
5. On contents-may-differ, run:

   ```sh
   ~/.local/share/pr-maintenance/nix/worker/bin/pr-worker \
     --config /etc/pr-maintenance/worker.json resolve-interrupted ATTEMPT_ID \
     --accept-best-effort --reason 'Inspected retained work; accept detached-process uncertainty'
   ```

   Expect `state: blocked`, `quiescent: true`, `publication_state: not_published`,
   and an `operator_recovery` record. This command never starts a prompt or pushes.
   Contention refuses the command. Retry after the competing operation finishes.
6. Reconcile the worker ledger on the coordinator before allowing new dispatch.
   Confirm that the cancelled workflow finishes and its unresolved claim clears.
   A lost acknowledgement is safe: repeated worker recovery returns the same
   recorded decision. Do not clear a coordinator claim or bypass a recovery hold
   to compensate for an unavailable worker.
7. Restore the previously active timers. Confirm the next eligible workflow can
   start. Do not resume or re-enroll merged or out-of-scope work.

### Recover an inspected setup failure without a session

For a historical held attempt with no recorded session, inspect its original unit
journal, retained checkout, artifacts, and host processes. Follow the same timer
freeze and ledger-backup steps above. If you accept the missing session observations
as well as detached-process uncertainty, add `--accept-sessionless`:

```sh
~/.local/share/pr-maintenance/nix/worker/bin/pr-worker \
  --config /etc/pr-maintenance/worker.json resolve-interrupted ATTEMPT_ID \
  --accept-best-effort --accept-sessionless \
  --reason 'Inspected setup failure and host processes; accept missing session observations'
```

Missing session observations do not prove non-execution. Do not use this option
to dismiss evidence that the prompt, checkout, or verification ran.

### Recover an unpublished candidate after its PR branch was deleted

Normal recovery refuses a missing head branch. If you have inspected a closed PR
whose branch was deleted, add `--accept-deleted-branch` to the normal
`resolve-interrupted --accept-best-effort --reason ...` command. The separate
acknowledgement does not relax session ownership or quiet checks.

Check the current base, not the historical `base.sha` on a closed PR. The
recovery record is evidence about the original PR head and current base at the
time of inspection. It does not establish that nobody published the candidate
elsewhere. Retain the candidate and reconcile both ledgers normally.

## Distinguish checkout routing from missing dependencies

Each maintenance attempt has its own checkout. An OpenCode project may show the
development checkout as its canonical directory while the session uses a separate
attempt directory. Inspect the session's `location.directory`, the attempt's
reported checkout, `git remote get-url origin`, and `git rev-parse HEAD` together.
Project membership does not share node_modules or other ignored files.

The worker's optional `dependency_sources` JSON setting maps an exact head
repository full name to an absolute development checkout hint:

```json
{
  "dependency_sources": {
    "EigenformAI/geocluster-native-ui": "/home/elijah/geocluster-fe-restructure"
  }
}
```

For a no-op without verification evidence, inspect the retained `result.json`
and unresolved findings. Historical no-ops can include reported blockers.

## Back up and restore state

1. Pause dispatch and revoke new publication grants. Wait for execution and any
   in-flight push to reconcile. If the worker is unreachable, keep the hold.
2. Back up both SQLite databases with SQLite's backup API or a consistent stopped
   copy. Copy each database with its WAL when you cannot guarantee a checkpoint.
   Preserve owned checkouts, candidate commits, and private verification artifacts.
3. Restrict backup access to the service owner. Apply an explicit retention policy.
   Do not delete normal OpenCode history as routine cleanup.
4. After restoring, compare worker ledger identity and every known attempt before
   authorizing new work. Unknown worker attempts, missing accepted attempts, or a
   same-ID/different-spec collision require an operator reconciliation decision.
5. Leave a recovery hold in place until the ledgers, sessions, processes, and
   remote branch state agree. There is no automatic command to erase this hold.
   Back up the conflicting records before an audited repair.

## Inspect a filtered notification

1. Read the notification's `Host`, `File`, and `Line` fields. Connect to that
   host as the service account and inspect that line in the named private file.
   The line belongs to a retained notification, not necessarily a repository file.
2. Check whether the match is a real credential. The outbound filter is a pattern
   check, not a repository secret scanner. For a real credential, revoke or rotate
   it at its provider and remove it from the original source.
3. If retention failed, repair free-space, directory-permission, or retained-file
   UTF-8 encoding problems. A later coordinator tick can retain and report the text.
   Do not rerun coding to recover a notification.
4. Treat `withheld-reports/` beside the configured coordinator database as sensitive
   private state. Files contain the first rejected notification per report identity
   and may contain real credentials. Keep their owner-only permissions and include
   them in the private backup and retention policy. Never publish their contents.

## Rotate credentials and recover reports

1. Pause dispatch before replacing App, webhook, SSH, or OpenCode credentials.
2. Update only the host-local secret source. Keep secret contents out of Nix
   settings, command arguments, URLs, Git, and operator audit reasons.
3. Validate read access, strict SSH identity, the selected OpenCode server, and the
   private bot destination before resuming. The destination must be the configured
   allowlisted private owner, not a group.
4. Inspect pending report age with `status`. The coordinator retries its durable
   outbox independently of coding. A send timeout can produce a labeled duplicate.
   Never rerun coding or fall back to a PR comment because Telegram failed.

If Telegram is unavailable, use the local journal and pending outbox. For
`publication_rejected` or a transport failure, inspect the diagnostic named in
the journal as the service account. Files under `diagnostics/` beside the
coordinator database can contain credentials. Never paste them into Telegram
or public issues. For `not retained`, check permissions and free space.
