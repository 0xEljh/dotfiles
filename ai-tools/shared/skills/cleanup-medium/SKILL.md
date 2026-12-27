---
name: cleanup-medium
description: Hunt down and remove codebase slop.
disable-model-invocation: true
---

I'm sending you on a SLOP HUNT. Use parallel subagents.

1. Search the web for recent real examples of the junk LLMs add to codebases and turn them into a catalog: tests that can't fail, wrappers that do nothing, comments that repeat the code, "legacy" support nobody needs, handling for cases that can't happen, the same logic written three times.
2. Search across the codebase against that catalog. Follow promising leads wherever they take you.
3. Try to prove the code is needed before deleting it. Imports aren't the only callers. Check config, entry points, build scripts, dynamic loading and anything other people install or fork.
4. Merge duplicates so each line is only counted once.

Remove the slop. Verify that the codebase still works. Come back with the types of slop, where they were, how many lines went, how risky each group was and any real bugs you found along the way.
