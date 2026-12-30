# Socratic Tutor upstream source

Imported from [Jane Street's Socratic Tutor](https://github.com/janestreet/agent_skills/tree/45a7e47ad18b692e0df94df5619bc38b482f3d51/socratic-tutor).

- Repository: `janestreet/agent_skills`
- Revision: `45a7e47ad18b692e0df94df5619bc38b482f3d51`
- Source directory: `socratic-tutor`
- License: MIT. The repository's `LICENSE.md` is included as `LICENSE`.

The only change to `SKILL.md` is `disable-model-invocation: true` in the
frontmatter. The local `agents/openai.yaml` sets `policy.allow_implicit_invocation`
to `false` for Codex. Preserve both settings when updating the skill so that
tutoring stays opt-in.
