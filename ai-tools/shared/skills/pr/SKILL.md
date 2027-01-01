---
name: pr
description: "Use when writing a PR body."
metadata:
  credits: mattpocock,roshansada
---

Write for a reviewer deciding whether to accept the change. Every sentence
should help them understand what changes, why, what trade-offs it makes,
or how much confidence to place in it.

The agent's handoff belongs in chat. Separate limitations of the change
and its evidence from the circumstances of the work:

- PR: Delivery was tested against a simulated receiver. Live delivery
  remains unverified.
- Chat: The staging credentials were unavailable, CI was blocked by
  billing, and the independent reviewer exhausted its quota.

Apply the same distinction to PR comments and updates.

Use this template for a PR body:

```markdown
## Summary

<diagram, diff-sketch, tree, or image>

## Intent

## Evidence

## Design Choices

## Blast Radius

## Related changes (optional)
```

## Sections

Skip preambles and use concise prose.

### Summary

Pick the smallest view that makes the key point clear.

- Prefer the `statechart` skill for changes to state transitions, lifecycle,
  recovery, or bug paths. Use another view when states are not the key point.
  For inline GitHub Mermaid, follow the skill's GitHub guidance: omit the legend
  and express important distinctions in words, not colors.

- Show logic or an algorithm as pseudocode:

```text
on(save)
  if content is unchanged
    return cached result
  write new content
  return fresh result
```

- Show runtime control flow as a call tree:

```text
submitForm
  createSession
    persistPrompt
    launchAgent
  navigateToSession
```

- Show UI structure as a component tree, including state and module boundaries
  that matter:

```text
<SessionPage> (apps/example/src/routes/session.tsx)
  useSessionEvents()
  <SessionToolbar>
    <RunSkillButton> (packages/ui)
```

- Show file responsibility or a broad refactor as a shallow file tree:

```text
src/
├── commands/       # parses user actions
├── sessions/       # owns session state
└── transport/      # sends API requests
```

- Show component interaction, control flow, or data flow with Mermaid: Use
  `mermaid-check pr-body.md` to validate Mermaid code fences before publishing.

```mermaid
sequenceDiagram
    participant User
    participant UI
    participant Daemon
    User->>UI: choose command
    UI->>Daemon: send expanded prompt
    Daemon-->>UI: stream result
```

- Use `diff` when the point is what changes and the surrounding shape already
  exists. Match the diff shape to the topic.

For a component change:

```diff
 <SessionPage>
   useSessionEvents()
   <SessionToolbar>
+    <RunSkillButton />
   <SessionTimeline>
+    <SkillResultCard />
```

For a file-layout change:

```diff
 src/
 ├── commands/
+│   └── show-me.ts       # expands the slash command
 ├── sessions/
-└── transport.ts
+└── transport/
+    ├── client.ts
+    └── stream.ts
```

For a call-tree or call-stack change:

```diff
 submitForm
   createSession
     persistPrompt
+    expandSkillMention
     launchAgent
-  navigateToSession
+  navigateToSession
+    subscribeToEvents
```

For a state or control-flow change:

```diff
 on(save)
-  write content
+  if content is unchanged
+    return cached result
+  write new content
+  invalidate cache
```

- Show the whole block when most of it is new, when omitted context would hide
  ownership or order, or when the user needs a copyable target shape:

```ts
function expandSkill(command: string): string {
  const skillName = command.slice(1);
  return `use the ${skillName} skill`;
}
```

### Intent

Use the `why` skill to do this.

### Evidence

For changes to visible UI, include screenshots in the PR body:

- Existing UI: show before and after under comparable conditions.
- New UI: show the rendered result.
- When interaction or timing matters, include a short clip.

Reuse screenshots from verification when available. Otherwise, capture them
from the running application. Use `github-attachments` to publish the media
and verify that it appears in the PR body.

Don't spam. The fact that all tests pass is expected. The approach taken to
write the code is internal. Do not cite internal documentation or notes. Those
aren't necessary to a reviewer and not only do they likely not have access but
they do not have time to be going over these. And nobody cares about the sheer
number of tests being written and passing!

Instead, we want to highlight and describe concisely the most critical pieces of
evidence about the change that would earn trust. This can be an integration test
flow via playwright, supporting screenshots, benchmark results, or the number of
surfaces eliminated during testing. Describe the test(s) qualitatively and what
they prove about the implementation. The point is to answer the question of "why
should we trust this code?"

In general, this section should have no more than 12 sentences. There's usually
only about 2-3 pieces of key evidence.

### Design Choices

Again, don't spam. There's usually only about 2-3 critical decisions. But make
sure that a reviewer is provided with sufficient context to understand the
decision (that is contained within the PR text, and not simply name dropped;
internal docs don't count). Acknowledge any trade-offs that were accepted.

### Blast Radius

Help a reviewer gauge risk and catch scope drift without hunting through the
diff or screenshots:

- **Door:** `two-way` (cheap to roll back) or `one-way` (destructive migration,
  public contract/API removal, or hard-to-reverse data/state change), with a
  one-line reason when `one-way`.
- **Surfaces & risk:** the user-facing or downstream surfaces touched and what
  could break (layout shifts, mobile/keyboard regressions, sibling-surface
  drift, API consumers).
- **Incidental changes:** every user-visible, copy, styling, layout, or
  behavioral edit in the diff outside the headline goal. Write `None` when the
  diff is strictly scoped.

### Related changes

Help reviewers navigate related work. Distinguish dependencies from
overlap: sharing a file does not imply a required merge order.

- For a stack, show the review order near the top of the Summary:
  `#123 → **#124 (this PR)** → #125`.
- For a single relationship, a linked sentence usually suffices.
- For several independent relationships, use a compact table:
  `PR | Relationship | Implication`.

Describe integration risks in terms of behavior that must survive the
combined changes. Leave the mechanics of reconciliation to agent chat.

Use a dedicated section when the relationships warrant one. Avoid
repeating information already clear from the Summary.

---

## Be creative; enable understanding

Again, this is a guide. It outlines the floor, not the ceiling. You can deviate
from it, but do so with intent. The main purpose is to facilitate understanding
within a limited amount of time. For diagrams and high-level summaries,
shooting for 100% clarity, 80% accuracy is a good rule of thumb (never omit
changed surfaces from Blast Radius). Look at the diff and ask what
representation would actually help. A tiny state diagram, a before/after call
graph, a table of input→output pairs, a timeline of commits, a confidence
annotation per file, a single large callout with everything else collapsed —
whatever fits the change.
