---
name: cleanup-extreme
description: Leave no stone unturned in finding and removing codebase slop.
disable-model-invocation: true
---

I'm sending you deep on a SLOP AUDIT. Use a workflow with tons of subagents. Leave no stone unturned.

1. Search the web for real examples of the junk LLMs add to codebases and turn them into a catalog: tests that can't fail, wrappers that do nothing, comments that repeat the code, "legacy" support nobody needs, handling for cases that can't happen, the same logic written three times.
2. Read every source and test file in full against that catalog. No sampling.
3. Give every finding to a second agent whose job is to prove the code is needed. Imports aren't the only callers. Check config, entry points, build scripts, dynamic loading and anything other people install or fork.
4. Merge duplicates so each line is only counted once.

Remove the slop. Verify that the codebase still works. Come back with the types of slop, where they were, how many lines went, how risky each group was and any real bugs you found along the way.

Follow [Splice](../splice/SKILL.md).
