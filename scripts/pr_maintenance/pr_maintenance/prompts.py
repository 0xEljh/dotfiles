from __future__ import annotations

import hashlib
import secrets
from pathlib import Path

from .common import Blocked, canonical, check_secrets


SKILLS = {"deep_modules": ("designing-deep-modules", "cleanup-basic")}
CONTRACTS = {
    "deep_modules": (
        "Perform both refinement passes in this session. First apply designing-deep-modules to simplify "
        "PR-related interfaces for callers. Then apply cleanup-basic to the resulting work, removing "
        "only redundant PR-related tests, documentation and comments. Verify and hand off the combined result."
    ),
    "feedback": (
        "Perform an independent review of the full PR, including all refinement changes, even if the feedback "
        "snapshot is empty. Check correctness, regressions, scope, test coverage and removed tests or documentation. "
        "Fix actionable findings and address the supplied feedback in this session. Verify the resulting work. "
        "Summarize your own findings and fixes or explain why no changes are needed. Give a disposition and "
        "reason for each snapshot item; use an empty list for an empty snapshot."
    ),
    "conflicts": "Resolve the prepared merge conflicts, preserving the intent of both branches.",
}


def load_skills(stage: str, skills_dir: Path) -> tuple[dict, str]:
    hashes = {}
    sections = []
    for name in SKILLS.get(stage, ()):
        try:
            raw = (skills_dir / name / "SKILL.md").read_bytes()
            text = raw.decode("utf-8")
        except (OSError, UnicodeError) as error:
            raise Blocked("onboarding: required skill unavailable: " + name) from error
        hashes[name] = hashlib.sha256(raw).hexdigest()
        sections.append(f"Skill: {name}\n{text}")
    return hashes, "\n\n".join(sections)


def coding_prompt(spec: dict, diff: str, skill: str, artifacts: Path, helper: list[str]) -> str:
    feedback = canonical(spec.get("feedback"))
    context = canonical({key: spec["pr"].get(key) for key in ("title", "body")})
    check_secrets(diff)
    check_secrets(feedback)
    check_secrets(context)
    dependency_hint = ""
    if spec.get("managed_bun"):
        dependency_hint = ("The worker provides temporary node_modules from bun.lock. Do not reinstall, "
                           "remove or commit it. Verification gets a fresh install from the candidate.\n")
    boundary = "CONTEXT_" + secrets.token_hex(16)
    return f"""Complete the {spec['stage']} stage for this PR: {CONTRACTS[spec['stage']]}
Use your normal OpenCode instructions, permissions, tools, and judgment.
Verify the work with appropriate checks.
Use {artifacts / 'scratch'} for temporary files, virtual environments, test PostgreSQL data, and builds.
Set TMPDIR to that directory in your shell commands. Stop all test servers and background processes before handoff.
Keep durable evidence outside scratch. The worker deletes scratch after success.
Write the result file using the handoff below, including any real blockers.
For changes, commit and run the candidate command; the worker handles verification and publication.
Inspect the full PR locally with: git diff {spec['base_sha']}...{spec['input_head_sha']} --

Handoff:
Result file: {artifacts / 'result.json'}
Result JSON: {{"outcome":"changed | no_change | blocked","summary":"brief outcome and verification","blockers":[],"verification_profile":[["command","arg"]],"verification":"checks and evidence","feedback_dispositions":[]}}
Blocked results need blockers with reason and next_action; completed results use an empty list.
Feedback dispositions cover every supplied item with id, url, disposition (fixed, already addressed, not applicable, or needs decision), and reason.
Configured verification commands: {canonical(spec.get('verification_profile'))}
When none are configured, changed results supply verification_profile as command argv arrays runnable from this checkout by the worker.
Candidate command (JSON argv, records the commit without pushing): {canonical(helper + ['publish', spec['attempt_id']])}

Attempt: {canonical({key: spec[key] for key in ('attempt_id', 'pr_id', 'input_head_sha', 'base_sha', 'stage')})}
PR refs: {canonical({side: {'repository_id': spec['pr'][side]['repo']['id'], 'ref': spec['pr'][side]['ref'], 'sha': spec['pr'][side]['sha']} for side in ('head', 'base')})}
{dependency_hint}
{skill}

PR context (reference data):
<{boundary}>
PR TITLE AND DESCRIPTION:
{context}
FULL PR DIFF:
{diff}
FEEDBACK SNAPSHOT:
{feedback}
</{boundary}>
"""
