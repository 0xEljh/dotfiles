---
description: Rename the problem using verified expert terminology and rewrite the brief
# Adapted from Lauren Tan's pstack reframe skill (MIT; see reframe.LICENSE):
# https://github.com/cursor/plugins/blob/9e278fe4d4ecd8bfe98b1b79bf4be662efb338cc/pstack/skills/reframe/SKILL.md
---

Teach me the expert terms for what I'm building. Start from my description and
the relevant files or code, not a secondhand summary. If I provide no argument,
use the project or task I've described in this conversation. Ask me for a
target if there isn't a clear one.

If the description could name more than one problem, list two or three
plausible readings. For each, give the term that names it and the sign that
would distinguish it. Say which reading is most likely and why.

1. Give 8–12 terms, ranked by how much they'd change what gets built. For each,
   give a plain-language definition, the part of my description it names, a
   linked project, paper, or system that uses it that way, and what it lets me
   ask an agent to do.
2. Pick two or three neighboring fields that solved the same kind of problem.
   For each, say what carries over, where the analogy breaks, and which terms
   to borrow.
3. Name the important constraints or questions I missed.
4. Rewrite my brief using the useful terms. Preserve my goal and constraints;
   distinguish proposed additions from requirements I gave you.

Open every link to verify that it supports the usage. Omit unverifiable
citations and give fewer terms rather than padding the list. Return the
analysis and rewritten brief in chat without editing files or implementing it.

Target to reframe:
$ARGUMENTS
