---
name: splice
description:
  Break a task list or large task into verifiable workstreams and coordinate
  full-workflow OpenCode workers through T3, without requiring pull requests.
disable-model-invocation: true
---

# Splice

Give each independently verifiable outcome a full-workflow worker and an explicit
deliverable. The coordinator handles decomposition, dependencies, handoffs, and
final integration. Workers own their normal end-to-end workflow and may use helpers.

## Start

Invoking Splice authorizes the work. Take reversible actions without asking for
approval.

If the user asks only for a proposed breakdown, present it without launching
workers. Otherwise, proceed with execution. Preserve supplied approvals without
treating raw task notes as approved designs. Leave task-specific decisions to the
worker with the relevant context.

Use full words in branch names, workstream names, worker titles, and summaries.
Avoid acronyms, shorthand, and invented tracking identifiers.

Name branches for the change, following repository conventions; otherwise use
short kebab-case names such as `fix-session-timeout`. Keep tool and agent identity
in orchestration records rather than branch prefixes. Use the same branch name
locally and on the remote.

## Split by verifiable outcome

Read the task list or large task and relevant sources. Group work by independently
verifiable outcomes. When useful, one worker can own research or content that
another worker applies and delivers. Hand it off as a dependency input; the
delivering worker verifies the combined result. Keep tightly coupled work together
when splitting would break intermediate states or repeatedly rewrite an interface.
Use one coherent workstream when it fits better.

Account for the requested work in the breakdown, including anything deferred or
excluded and why. For each workstream, note:

- Outcome, scope, and acceptance checks.
- Dependencies and inputs needed before execution.
- Deliverable (local by default), accessible output location, and applicable workflow.
- Setup or shared resources that need coordination.
- Final integration or synthesis, when the overall outcome needs it.

Run independent work in parallel. Add workers for promising independent approaches
as they emerge.

When multiple code workers contribute to one combined outcome, include
an integration workstream that combines their changes in its own worktree and
verifies the result. One code worker needs no separate integrator. Leave independent
outputs separate when requested, and add synthesis only when the outcome needs it.

## Coordinate expensive phases

When workers could contend, check current headroom on the shared host for the
resources that matter: processors, memory, disk space, or scarce devices. In each
affected brief, assign a share or a turn. For example, split build jobs between
two workers if both builds fit in memory; otherwise start the second build after
the first finishes. Keep lightweight work moving in parallel. Count background
jobs against their share until they stop, and reassess if conditions change.

Assign a shared expensive check, such as a baseline suite, to one worker.
Pass the verified result to others only when the command, inputs, and environment
are equivalent and independence is not required.
Keep independent acceptance, branch checks, and final verification
on their respective targets. If required output is lost, recover it or rerun
the affected check before claiming success, even after a zero exit status.

## Run the workstreams

Follow [T3 mechanics](references/t3.md) and use the
[worker brief](references/worker-brief.md). Use managed tasks with
`isolation: "worktree"` and ordinary OpenCode workers, not restricted native
`general` agents.

Give workers the context and setup needed to use the normal workflow applicable
to their task, including helpers and warranted reviews. Do not recursively create
delivery workstreams unless requested. Keep scheduling bookkeeping with the
coordinator. Account for shared services separately; worktrees do not isolate them.

Prefer existing harness support over extra coordination scripts or manual
procedures. Keep bookkeeping focused on handoffs and recovery rather than
duplicating complete task histories. Never require full commit IDs or file
digests for agent orchestration. Use branch names, worker links, and accessible
artifact paths for handoffs.

Keep a coordinator-owned run record using the T3 procedure. Track descriptive
workstream names, worker links, outputs, and status. Before launching dependent
work, check acceptance evidence, outstanding helper work, and access to its inputs.

Use completion wakes as the primary trigger. While work is unfinished, arrange
hourly fallback check-ins unless the user specifies another cadence. Reconcile
the whole flow: uncollected results, questions, handoffs, and integration.

On resume, reconcile existing workers and outputs before launching more.
If a worker is blocked or fails, address the affected work and continue unrelated
work where possible.

## Settle questions

Act as the first responder for worker questions, including workflow escalations
normally addressed to the user. Recover answers from the coordinator conversation,
accepted decisions, and task sources. Supply missing context and make reasonable
task-local decisions within the requested outcome and acceptance criteria. Leave
task-specific choices with the worker unless it needs a decision to proceed.

Bring the user in for facts only they can supply and decisions they have reserved.

Keep user-only requests pending. During unattended work, keep the coordinator
available for check-ins by reporting new or changed blockers as text. Continue
unaffected work and carry settled decisions into affected briefs and handoffs.

## Hand off

Summarize delivered and unfinished work, verification results, and anything that
needs the user's attention. Link workers and deliverables. Distinguish independent
outputs from the verified final result and state where that result lives.
Include material decisions made on the user's behalf and their basis.
