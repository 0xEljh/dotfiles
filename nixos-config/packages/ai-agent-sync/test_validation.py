import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class ValidationTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = root / "source"
        self.home = root / "home"
        self.catalog = root / "claude-agent.json"
        self.catalog.write_text(
            json.dumps(
                {
                    "models": ["fable"],
                    "variants": ["medium", "high"],
                    "agents": ["reviewer", "reviewer-systems"],
                }
            )
        )
        (self.source / "shared/agents").mkdir(parents=True)
        (self.source / "opencode/agents").mkdir(parents=True)

    def agent(self, name, model, extra=""):
        path = self.source / "opencode/agents" / f"{name}.md"
        path.write_text(f"---\nmodel: {model}\n{extra}---\n\nPrompt\n")
        return path

    def run_sync(self, *args):
        return subprocess.run(
            [
                sys.executable,
                Path(__file__).with_name("sync_agents.py"),
                "--source-root",
                self.source,
                "--home",
                self.home,
                "--claude-agent-catalog",
                self.catalog,
                *args,
            ],
            capture_output=True,
            text=True,
        )

    def test_check_reports_missing_model_variant_and_role_without_writes(self):
        self.agent("reviewer", "claude-agent/new-fable#medium")
        self.agent("reviewer-systems", "claude-agent/fable#xhigh")
        self.agent("other", "claude-agent/fable#high")
        self.agent("all-mismatches", "claude-agent/missing#missing")
        result = self.run_sync("--check")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("claude-agent/new-fable#medium", result.stderr)
        combined = next(
            line for line in result.stderr.splitlines() if "'all-mismatches'" in line
        )
        for expected in [
            "model unavailable",
            "variant unavailable",
            "agent not allowed",
        ]:
            self.assertIn(expected, combined)
        self.assertFalse(self.home.exists())

    def test_checks_shared_pins_and_keeps_sync_advisory(self):
        native = self.agent("reviewer", "claude-agent/fable", "variant: medium\n")
        self.agent("another", "openai/model#high")
        (self.source / "shared/agents/other.md").write_text(
            "---\nname: other\ndescription: Shared\nharnesses:\n"
            "  opencode:\n    model: {providerID: claude-agent, model: fable, variant: high}\n"
            "---\n\nPrompt\n"
        )
        check = self.run_sync("--check")
        self.assertIn("agent not allowed", check.stderr)
        self.assertNotIn("reviewer", check.stderr)
        self.assertEqual(check.returncode, 1)
        self.assertFalse(self.home.exists())

        sync = self.run_sync()
        self.assertEqual(sync.returncode, 0, sync.stderr)
        self.assertIn("agent not allowed", sync.stderr)
        agents = self.home / ".config/opencode/agents"
        self.assertEqual((agents / "reviewer.md").resolve(), native)
        self.assertTrue((agents / "other.md").is_file())

    def test_sdk_allowlist_does_not_reserve_roles_for_claude(self):
        self.agent("reviewer", "claude-agent/fable#medium")
        self.agent("reviewer-systems", "claude-agent/fable#high")
        result = self.run_sync("--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.home.exists())

        self.agent("reviewer", "antigravity/gemini-4-neon-high")
        self.agent("reviewer-systems", "openai/gpt-6.3-astra#high")
        result = self.run_sync("--check")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_malformed_catalog_fails_check_but_does_not_block_sync(self):
        self.agent("reviewer", "claude-agent/fable#high")
        for content, detail in (
            (
                '{"models":[],"models":["fable"],"variants":["high"],'
                '"agents":["reviewer"]}',
                "duplicate JSON key",
            ),
            ("[" * 10000 + "]" * 10000, "maximum recursion depth"),
        ):
            with self.subTest(detail=detail), tempfile.TemporaryDirectory() as folder:
                self.home = Path(folder) / "home"
                self.catalog.write_text(content)
                check = self.run_sync("--check")
                self.assertEqual(check.returncode, 1, check.stderr)
                self.assertIn("Claude Agent validation unavailable", check.stderr)
                self.assertIn(detail, check.stderr)
                self.assertFalse(self.home.exists())

                sync = self.run_sync()
                self.assertEqual(sync.returncode, 0, sync.stderr)
                self.assertIn("Claude Agent validation unavailable", sync.stderr)
                self.assertTrue(
                    (self.home / ".config/opencode/agents/reviewer.md").is_file()
                )

    def test_machine_readable_check_separates_results_from_progress(self):
        (self.source / "shared/agents/shared.md").write_text(
            "---\nname: shared\ndescription: Shared\n---\n\nPrompt\n"
        )
        self.agent("reviewer", "claude-agent/wrong#high")
        result = self.run_sync("--check", "--json")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            [
                ["reviewer", "claude-agent/wrong#high", "model_unavailable"],
            ],
        )
        self.assertFalse(self.home.exists())

    def test_shared_agents_install_as_antigravity_subagents(self):
        (self.source / "shared/agents/shared.md").write_text(
            "---\nname: shared\ndescription: Shared\nharnesses:\n"
            "  antigravity:\n    tools: [read_file]\n---\n\nPrompt\n"
        )
        result = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        installed = (self.home / ".gemini/config/agents/shared.md").read_text()
        self.assertIn("name: shared", installed)
        self.assertIn("subagent: true", installed)
        self.assertIn("- read_file", installed)
        self.assertTrue(installed.endswith("Prompt\n"))

    def test_antigravity_rejects_fields_it_would_silently_drop(self):
        # Antigravity skips the whole agent when these fields are not lists.
        for field in ("tools: read_file, write_file", "mcpServers:\n      exa: {}"):
            with self.subTest(field=field):
                (self.source / "shared/agents/shared.md").write_text(
                    "---\nname: shared\ndescription: Shared\nharnesses:\n"
                    f"  antigravity:\n    {field}\n---\n\nPrompt\n"
                )
                result = self.run_sync()
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("must be a YAML list", result.stderr)
                self.assertFalse(
                    (self.home / ".gemini/config/agents/shared.md").exists()
                )


if __name__ == "__main__":
    unittest.main()
