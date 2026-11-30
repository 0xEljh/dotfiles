## Design review

These roles review proposals, plans, and design documents, not implementations.
After drafting a non-trivial design, run `reviewer`: Fable 5.2 at medium effort
through the Claude Agent SDK. It is the normal broad review, not an escalation
reserved for exceptional designs.

Normally add at least one different-model reviewer. Best chosen by design
requirements:

- `reviewer-independent` (Muse Spark): another broad perspective when no
  narrower specialist fits, or when another independent review would help.
- `reviewer-architecture` (GPT-6.2 Astra): independent reframing, alternatives,
  module boundaries, coupling, APIs, and hard-to-reverse decisions.
- `reviewer-systems` (Fable 5.2): state, lifecycle, distributed behavior,
  migrations, rollout, and cross-boundary failure handling.
- `reviewer-redteam` (GLM 5.3 Flash): security, concurrency, destructive operations,
  privacy, and public boundaries.

Use these specialists liberally wherever their perspective could change the
design, not only for critical work.

These are advisory defaults, not a fixed review count. A narrow, low-risk design
may need only the default. Broad or consequential designs often benefit from
several specialists. State the reason when using fewer reviews. Do not run every
role mechanically. Never silently substitute a non-SDK provider or older model
if the configured SDK model is unavailable; report the blocker.

Run discovery reviewers independently and preferably in parallel. Give each the
proposal, requirements, and relevant repository context, not other reviewers'
findings. After discovery, use `reviewer-referee` to reconcile overlapping
reports or disputed findings.

Reviewers can be wrong. Accept or push back on each finding with justification.
Escalate non-trivial decisions to me using the `question` tool.

Finally, before publishing a design doc (this isn't always necessary for
research or other notes), call the `readability` agent on it.

## Acceptance verification

Run `acceptance-user` by default when a change affects a task someone performs
through a supported interface, including single-action fixes. Run it even if
static review is skipped, and whenever requested.

Once the target is runnable, give `acceptance-user` one realistic goal to start
with, not a script. Report the result or why an applicable run did not happen.

For the behavior changes listed under Implementation Review, run these checks
by default before static review:

- `acceptance-contract`: black-box checks of the supplied acceptance criteria.
- `acceptance-redteam`: source-informed attempts to break the intended
  guarantees.

Give black-box agents requirements, public docs, and a runnable target, not
source, diffs, implementer explanations, or other agents' reports. Keep reports
independent until completion. Include them in the static-review packet when
there is one, and rerun acceptance against the final target after fixes. Prefer
isolated or disposable environments and complete teardown and cleanup.

## Implementation Review

After implementation and verification, when static review is required, run
`implementation-reviewer`, `implementation-reviewer-heavy`, or both as usual.
Run `implementation-reviewer-glm` in parallel with the selected reviewers.
Give each reviewer the same complete review packet. Keep their reports
independent until all reviews finish.

Use heavy and multiple reviewers liberally for:

- Non-trivial observable behavior changes.
- Correctness-sensitive bug fixes.
- Security, concurrency, persistence, destructive-operation, or public interface
  changes.
- Material changes whose tests are new or substantially rewritten.

Skip implementation review by default for:

- Documentation-only changes.
- Renames, moves, formatting, and mechanical refactors.
- Deletions with no replacement behavior.
- Disposable scripts, demonstrations, or evaluations.

When classification is ambiguous, run the review. Frontload a complete review
packet containing the intended behavior, acceptance criteria and verification
strategy, target kind and complete diff with explicit diff semantics, changed
paths, verification evidence, known limitations, and requested focus. The
reviewer performs static inspection and does not independently rerun commands.

If review requests changes, accept or reject each finding with evidence. Make
accepted corrections, rerun verification, and rerun review after material
changes. Keep the reviewer decision, finding dispositions, and post-correction
verification evidence in the conversation.

Implementation review is not a substitute for verification.

After the changes have been made, if creating a PR, delegate to the `pr-creator`
agent. Supply the intended behavior, examined target, executed evidence and its
location, and known verification gaps. The PR creator checks the diff independently
and writes a self-contained public summary without private references. Keep
unresolved verification visible in the final response too.

## OpenCode tool names

Use the available tool catalog for argument names. The shell tool is `shell`,
child-session delegation is `subagent`, and patch editing is `patch`. File tools
use `path`. Load skills by `id`. Resume child sessions with `sessionID`; select
their agent with `agent`. There is no built-in `todowrite`. Use the
`design-docs` skill when preparing a design document.

Language-server diagnostics are unavailable in this runtime. Run the project's
compiler, type checker, or linter when those checks are needed.
