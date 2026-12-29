---
name: pr-triage
description: Triage open PRs by risk, eagerly stack and de-conflict them, ready qualifying drafts, and propose review and merge order.
disable-model-invocation: true
---

# PR Triage

Organize the open PR queue so it is ready for human review.

Invoking this skill authorizes reversible queue preparation: retargeting and
rebasing stacked PRs, dispatching subagents to resolve merge conflicts on PRs
slated for review, and marking qualifying draft PRs ready for review
(`gh pr ready`). Closing, deferring, and merging remain proposals for the user.

## 1. Survey and classify

Fetch all open PRs in scope (paginate past default limits; honor any filter or
priority the user provides). Inspect diffs selectively where metadata is not
enough to judge risk, overlap, verification, or disposition.

- **Risk level** (High / Medium / Low): judge by blast radius and
  reversibility, likelihood of introducing bugs or unwanted side effects, and
  whether the change touches a mission-critical feature.
- **Stacking**: note existing stacks (`baseRefName`) and identify PRs that
  should be stacked—where one builds on another or edits collide—leaving
  independent PRs parallel. Exercise judgment; stacks are cheap to adjust.
- **Review vs merge order**: separate the two. Default to **flow-first**: move
  unblocked low-risk wins and stack foundations early, group independent PRs
  into parallel batches, and pull select high-risk PRs forward in the *review*
  order so design or direction risks surface early even if they merge later.
- **Close or defer**: identify PRs that should be closed or deferred, and
  explain your reasoning for each.

## 2. Prepare the queue

Run branch updates and conflict resolution in isolated worktrees so the current
checkout stays untouched.

- **Stack eagerly**: retarget stacked PR bases and update dependent branches
  onto their new base. Where a stack base also conflicts with the default
  branch, settle the base first so dependents rebase once.
- **Resolve existing conflicts**: for PRs proposed for review that have merge
  conflicts (skipping close/defer candidates), launch parallel subagents—one
  per conflicting PR or stack chain—to rebase onto (or merge) the target base,
  resolve conflicts, verify the affected area, and push (using
  `--force-with-lease` if rebased). If a conflict is semantically ambiguous or
  the branch is not writable (such as a fork), leave the branch untouched and
  flag it.
- **Mark qualifying drafts ready**: once branch updates settle, convert draft
  PRs to ready for review when they fall in an early review phase, are
  recommended to merge (all low-risk PRs belong here), are conflict-free, and
  carry sufficient verification evidence.

## 3. Report

Account for every open PR in scope. Present:

1. **Recommended review order** and **merge order** (calling out parallel
   batches and where review order pulls high-risk PRs ahead of merge order).
2. **Risk groups** with the concrete risk driver for each PR.
3. **Stacks** (pre-existing and newly created).
4. **Actions taken**: bases retargeted, conflict-resolution subagent outcomes,
   drafts marked ready, and anything skipped or blocked.
5. **Close or defer proposals** with your reasoning for each.
