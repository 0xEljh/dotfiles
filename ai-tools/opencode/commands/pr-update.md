---
description: Update an open PR or stack
---

Update in place: $ARGUMENTS
If no target is given, use the current branch's PR only if there's one match.
Stick to the requested PRs and scope.

1. Fetch the head and base. Compare the PR's intent and diff with what's
   landed. Treat unmerged replacements as dependencies. Drop only proven
   overlap. If nothing is left, link the replacement, recommend closing,
   and stop. Ask before changing the goal.
2. Resolve conflicts in a clean worktree. For a stack, start at the base.
   Follow repo conventions and coordinate with other writers. Check the diff
   for lost changes or old code brought back. Retarget or rewrite published
   history only with approval. Pin `--force-with-lease` to the original remote
   head. Fix review or CI issues only if they persist and are in scope.
3. Rerun affected checks and fill evidence gaps on the final revision. Follow
   the usual acceptance rules. Test dependent stack layers together. Use `pr`
   to choose what to capture.
4. Send `pr-creator` the URL, expected head and base, exact commit to push (if
   any), tested revisions, evidence, and gaps. Report the link and what's left.
