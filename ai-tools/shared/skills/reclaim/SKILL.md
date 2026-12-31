---
name: reclaim
description: Recover Linux disk space, inspect a low-disk alert, or find stale build caches, test fixtures, and settled or merged agent worktrees. Use for disk cleanup, not code refactoring.
---

# Reclaim disk space

Use `reclaim` on the affected host. If the command is absent, try `~/dotfiles/scripts/reclaim/reclaim`. Run long scans and cleanup in the background.

1. For a routine cleanup request, run `reclaim --apply --json`. For an estimate or investigation, use `reclaim --json`. Add `--only CATEGORY` when the request specifies a scope. Check `--help` for categories.
2. If more space is needed, save `reclaim --scan --json` to a private temporary file and summarize by category. Look at `observations` and `preserved` as well as `actions`. Docker's reclaimable image total and package cache sizes are not promises of free space.
3. For authorized checkout cleanup, review `reclaim --only git --json`. Use `reclaim --only git --apply --json` to retire clean T3 checkouts whose linked threads were all settled and last updated more than 72 hours ago. This can include unmerged work. Verify that the reported branches still point to the recorded commits.
4. For exceptional targets, pass `--apply --json` with one `--id ID` per reviewed action. For other merged checkouts, verify task ownership, live default-branch ancestry, and pending handoffs first. Keep unresolved assignments. Branch deletion is separate work. For completed Splice runs, only declare scratch disposable after verifying the run is settled and unique deliverables are elsewhere.
5. Report net `delta_bytes`, available space after cleanup, failed actions, and relevant preserved items. For an interrupted run, check `reclaim --history --json` and rescan.
