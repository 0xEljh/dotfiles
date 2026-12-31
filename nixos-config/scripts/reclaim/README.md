# Reclaim disk space on Linux

Run `reclaim` from the Linux profile or `scripts/reclaim/reclaim` from the checkout. The standalone command needs Python 3.10+, Bash, Git, and GNU coreutils. Docker with Buildx, uv, zstd, and cmp enable their respective checks.

```sh
reclaim --json                    # Routine inventory, read-only
reclaim --apply --json            # Run the current recommended batch
reclaim --scan --json             # Include slower investigations
reclaim --only git --json         # Review settled and merged checkouts
reclaim --only git --apply --json # Retire eligible settled checkouts
reclaim --apply --id git-…        # Use an actual ID from actions
reclaim --history --json          # Newest run first
```

In a terminal, `reclaim` shows a summary. Press **Enter** to clean, **d** to inspect targets, or **n** to cancel. With redirected input or output, the command returns JSON and never prompts. `--apply` always skips confirmation. `--scan` and `--history` never delete anything.

## Choose the scope

`--quick` is the default. The wizard and `--apply` select the same routine operations. Each invocation scans again. If you want exactly the reviewed actions, repeat `--id` for each. IDs replace the default selection. A missing or changed ID stops the batch before it starts. Repeat `--only` to limit discovery to specific categories.

| Category | Routine operations | Additional findings with `--scan` or `--only` |
| --- | --- | --- |
| `docker` | Prune unused build cache on the local default builder with `until=24h`. | Docker reports sizes for images, containers, volumes and build cache. Only build cache is pruned. |
| `tests` | Remove inactive, numbered pytest runs under `$TMPDIR` (default `/tmp`). Keep the current run. | Unrecognized contents and active runs are preserved. |
| `builds` | Remove ignored Next.js builds and Cargo incremental caches in linked T3 and OpenCode checkouts. | Mixed outputs and other `target` contents stay in place. |
| `caches` | Run `uv cache prune` on an idle cache. | Sizes of known package caches. These are not recovery estimates. |
| `temp` | By ID only. | Compare `.tar` files one to three directories below `$TMPDIR/opencode` with adjacent `.tar.zst` files byte for byte. Skip active workspaces. Remove only the expanded duplicate. |
| `git` | Outside quick cleanup. `--only git --apply` removes eligible settled T3 checkouts. | Other merged checkouts require an ID. Keep local and remote branches. |
| `splice` | By ID only. | A run under `~/*/.git/splice/` can declare its `scratch/` disposable with the exact first line `RECLAIM: complete; scratch disposable` in `run.md`. Preserve the record and all other outputs. |

Run on trusted, idle workspaces. Filesystem targets must be owned by the caller and unmodified for 24 hours. Checks cover visible same-user processes, mounts, and loop devices. They cannot lock out a new writer.

## Retire checkouts

Git discovery checks direct linked checkouts under `~/.t3/worktrees` and `~/.local/share/opencode/worktree`. It skips local edits, ignored and untracked files, hidden index entries, extra Git administrative files, unique reflog history, nested repositories, and submodules. Removal uses `git worktree remove` without force and checks the retained branch tip.

For T3, `reclaim` reads `~/.t3/userdata/statev2.sqlite` in read-only mode. All threads at the checkout path must be explicitly settled. Their latest settlement and update must both be more than 72 hours old. A branch match, an unchanged checkout registration since settlement, and no outstanding activity are required. These recommendations can include **unmerged commits**. Recreate a checkout with `git -C REPO worktree add PATH BRANCH` using the recorded `repo`, `target`, and `branch`.

Unsettled threads or unreadable T3 state block removal. Without a matching thread or database, only merged checkouts are eligible by ID. Before selecting one, verify that its task has ended and the remote-tracking default branch is current.

## Read the result

`actions` contains eligible targets, `selected` lists the planned IDs, and `preserved` explains skips. `observations` includes size data. Docker and uv select their own unused entries at execution time. Their IDs identify a policy, not individual files.

Apply reports include `results`, `before`, `after`, and signed `delta_bytes` on the home filesystem. Other writes and activity on other filesystems can make the net change differ from the selected sizes. Exit 1 indicates an error or partial run. An unavailable optional Docker daemon is a skip unless explicitly requested. Exit 2 indicates invalid arguments.

History lives in `$XDG_STATE_HOME/reclaim` (default `~/.local/state/reclaim`). An interrupted run may have an `unknown` outcome. Rescan before retrying. There is no undo.

Run the isolated checks with `python3 -m unittest discover -s scripts/reclaim/tests`.
