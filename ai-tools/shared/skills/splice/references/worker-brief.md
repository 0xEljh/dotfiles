# Brief a worker

Give the worker the context needed to deliver its outcome. Include source
excerpts if they are unavailable from its checkout.

```markdown
# [Outcome]

[Outcome, relevant context and accepted decisions, and acceptance criteria.]

## Scope

[Areas to work on, exclusions, and coordination needed with other workers.]

## Delivery

- Deliverable: [result and accessible output location].
- Inputs: [prerequisite findings, files, or code branches, and how to use them].
- Workspace: [assigned isolated worktree and intended starting point].
- Verification: [task-specific checks beyond the repository's normal workflow].
- If sharing resources: [expensive phases, your share or start condition, and
  checks to provide or obtain]. Include helpers and background jobs in your
  share. Report jobs still running and give the command, inputs, environment,
  and result for shared checks.

The user has authorized the work in this brief. Take reversible actions without
asking for approval. Use your assigned worktree and normal workflow, including
helpers and warranted reviews. Own the outcome, verification, and review responses.
The coordinator manages delivery workstreams and scope changes.

The coordinator handles clarification and ordinary workflow escalations within
this brief. Own implementation decisions and resolve helpers' questions where
possible. Surface remaining questions with context and a recommendation; pass
answers back to helpers and reuse settled answers. Keep questions needing the
user separate from questions the coordinator can settle.

Use full words in branch names and summaries. Avoid acronyms, shorthand, and
invented tracking identifiers.

Before the first push or code handoff, rename any harness-generated branch to
a descriptive name for the change, following repository conventions rather than
using a tool or agent prefix. Pass the actual branch name to delivery helpers.
Preserve existing published branch names unless a rename is requested.

Return the deliverable or its accessible location, a short summary, checks and
their results, and blockers or unfinished work. For code handoffs, commit the
intended changes and return the actual branch with no deliverable work left
uncommitted. If commits are prohibited, report that another handoff is needed.
For files, explain where to find them. Report any outstanding helper work.
```

When a worker's outcome, scope, inputs, or delivery requirements change, send a
complete replacement brief that says it supersedes the earlier one. Answer routine
clarifications without replacing the brief.

For dependent work, explain how to obtain and use the prerequisite results before
starting. Include the findings, accessible files, or branches needed, along with
repeatable setup steps and shared-resource restrictions. Have the worker report
missing or unexpected inputs rather than silently substitute another result.

For integration, name the contributing branches, permitted conflict-resolution
scope, producer checks, and additional checks needed for the combined outcome.
