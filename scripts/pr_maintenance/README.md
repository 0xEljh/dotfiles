# PR maintenance

See [Operate PR maintenance](../../docs/runbooks/pr-maintenance.md) for deployment,
health checks, private diagnostics, backups, and recovery. The coordinator runs
on sleeper-service. The worker runs as the developer on contents-may-differ:
agents, hooks, and tests have access to that account's ambient credentials.

From this directory, run `uv run --group dev pytest -q` for local checks.

The operator-command test also builds Nix launchers and installs them into a
disposable profile. When Nix is available, provide the deployment's pinned
Nixpkgs through `NIX_PATH=nixpkgs=/path/to/nixpkgs`. It skips when Nix is absent.
It never changes your normal profile, maintenance roots, or schedulers.

## Configure the hosts

Start with the disabled examples: [coordinator](config.example.json) and
[worker](worker.example.json). For deployment, use the Nix modules for
[sleeper-service](../../nixos-config/hosts/sleeper-service/services/pr-maintenance.nix)
and [the worker](../../nixos-config/hosts/wsl/services/pr-maintenance.nix).
Use the generated `report_command`. Keep credentials out of JSON and Nix settings.

- For GitHub App authentication, supply `GITHUB_APP_ID`, `GITHUB_INSTALLATION_ID`,
  and `GITHUB_APP_PRIVATE_KEY_FILE` on the coordinator. For signed ingress,
  also supply `GITHUB_WEBHOOK_SECRET_FILE` or `GITHUB_WEBHOOK_SECRET`.
- To use host-local personal authentication, set `github_auth: "gh"` and
  `personal_auth_acknowledged: true`. Pin the repository names and numeric
  repository and PR IDs. For organization-wide scope, pin the organization ID
  and set `private_repositories_only: true`. Empty allowlists in this mode
  include **all** private repositories in the organization.
- In personal-auth mode, set `recent_interaction_days: 7` to restrict discovery
  to repositories where the configured account contributed during the last seven
  days **and** in its latest 300 feed events. GitHub can delay events by up to six
  hours; a commit pushed by someone else may be missing. If the feed is
  unavailable, new discovery stops. Tracked workflows continue. Set `null` to
  disable the filter.
- Set `models` and `agents` for the three stages below. The example reserves
  Astra for the full PR review in `feedback`. It uses Sol for refinement and
  conflict resolution, and `build` for all three stages.
  For CLI-managed authentication, set `opencode_connection: "managed"` and pin
  `opencode_server` to the expected loopback URL.
- To prescribe verification commands for a repository, use argv arrays in
  `verification_profiles`. Otherwise the worker runs the stage's checks from
  `result.json`. Set `stage_deadline` and `verification_deadline` to bound
  execution time.
- Set `bun_repositories` on the worker to a list of exact head repository names.
  This replaces `dependency_sources`. Use it for standalone projects with a
  root `package.json`, `bun.lock`, and a Git ignore rule matching the
  `/node_modules` symlink. The worker stages only those two files and runs
  `bun install --frozen-lockfile --ignore-scripts --backend=copyfile`.
  Attempts share Bun's package cache. Coding and verification each get a
  private copy. Conflict resolution defers installation until verification.
  Allow space for one tree per concurrent attempt, plus retained failures.
  For a held attempt, inspect `dependencies-*.log` and any `bun-*` directory
  in its private artifacts before recovery.

### Check the stage configuration

1. `deep_modules` refines the PR in one pass. Make both `designing-deep-modules`
   and `cleanup-basic` available in the worker's `skills_dir`.
2. `feedback` waits for `feedback_delay` (default 900 seconds from eligibility)
   and for visible GitHub review requests, Codex `eyes` reactions, and pending
   review checks to clear. The agent independently reviews the entire PR,
   evaluates external feedback, and fixes valid issues. It reviews the PR even
   when nobody comments. Do not configure a separate review agent.
3. `conflicts` resolves merge conflicts with the base branch.

### Preview and run worker cleanup

On the worker host, preview the counts before enabling the daily timer:

```sh
pr-worker --config /etc/pr-maintenance/worker.json cleanup
pr-worker --config /etc/pr-maintenance/worker.json cleanup --apply
```

`pr-maintenance-cleanup.timer` runs the second command daily. The WSL
configuration sets `successful_checkout_retention_days` to 5. Other
installations must set a positive number of days to enable cleanup.
The WSL worker blocks new work below `min_free_bytes` (20 GiB).

The next sweep removes `attempts/<id>/scratch` after a confirmed push or
no-change result. Local commands receive that path in `PR_MAINTENANCE_SCRATCH`
and `TMPDIR`. The shared coding service receives the path in its prompt.
Keep verification evidence in the attempt directory outside scratch.

The worker measures checkout age from completion. It skips claimed, interrupted,
busy, or modified work. Unexpected files and extra local Git history also
prevent removal. Inspect the counts with
`journalctl --user -u pr-maintenance-cleanup.service`. The minute timer logs
only unfinished attempt counts. Use coordinator status for individual results.

### Verify that interrupted work has stopped

The default `quiescence_mode: "strict"` requires trusted host probes. Configure
fixed argv arrays and validate them against a disposable PR:

- `runner_quiescence_argv` accepts `{session_id}` and `{server}`. Return JSON
  with the matching `session_id`, `quiescent: true`, and `descendants_quiescent: true`.
- `worker_quiescence_argv` accepts `{attempt_id}` and `{unit}`. Return JSON with
  the matching `attempt_id` and `descendants_quiescent: true`. Exclude the
  inspecting supervisor.

Cover background shells, descendants, and local Git and verification processes.
An idle foreground session is insufficient. If accepting observations that
cannot rule out detached processes, set `quiescence_mode: "best_effort"` and
`best_effort_acknowledged: true`. Do not set `runner_contract_verified` just to
use this mode. Interrupted attempts still require inspection.

## Control a workflow

Use the coordinator CLI as the service account. Supply the immutable PR ID
from `status`, not the PR number:

```sh
pr-maintenance --config /etc/pr-maintenance/coordinator.json status
pr-maintenance --config /etc/pr-maintenance/coordinator.json pause 123456 --reason 'Inspect verification evidence'
pr-maintenance --config /etc/pr-maintenance/coordinator.json resume 123456 --reason 'Evidence accepted'
pr-maintenance --config /etc/pr-maintenance/coordinator.json cancel 123456 --reason 'Human takes over'
pr-maintenance --config /etc/pr-maintenance/coordinator.json enroll 123456 --reason 'Approved disposable pilot'
pr-maintenance --config /etc/pr-maintenance/coordinator.json retry-stage 123456 deep_modules --reason 'Dependency is now installed'
```

Use `enroll` for a ready PR excluded at startup. Before `retry-stage`, confirm
that the prior execution stopped and its publication outcome is known. A pending
cancellation can coexist with healthy service checks; neither confirms that
work stopped. A push already in flight cannot be recalled.
