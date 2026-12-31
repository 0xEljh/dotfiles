from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("agent-sync-alert.py")


class ClaudeReviewAlertTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.log = self.root / "opencode.log"
        self.state = self.root / "state"
        self.sender = self.root / "sender"
        self.sender.write_text(
            '#!/bin/sh\n[ ! -e "$0.offline" ] || exit 1\n'
            'cat >> "$0.inbox"\nprintf \'\\n\' >> "$0.inbox"\n'
            'printf \'{"message_id":42}\\n\'\n'
        )
        self.sender.chmod(0o700)
        self.offline = Path(str(self.sender) + ".offline")
        self.inbox = Path(str(self.sender) + ".inbox")

    def append(self, cause, *, minutes_ago=0, role="server"):
        time = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
        with self.log.open("a") as stream:
            stream.write(
                f'timestamp={time.isoformat(timespec="milliseconds")} level=ERROR '
                f'run=12345678 message="Failed to drain Session" '
                f'cause="{cause}\\n    at /private/workspace" role={role} sessionID=ses_PRIVATE\n'
            )

    def run_alert(self, status=0):
        result = subprocess.run(
            [sys.executable, SCRIPT, "--runtime", self.log, self.sender, self.state, "test-host"],
            env={**os.environ, "TELEGRAM_BOT_TOKEN": "fixture-token"},
            text=True,
            capture_output=True,
            timeout=5,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertNotIn("fixture-token", result.stderr)

    def test_only_recent_reviewer_failures_and_no_private_log_fields(self):
        self.append("Error: Agent build is not allowed to use Claude Agent", minutes_ago=180)
        self.append("Error: Agent build is not allowed to use Claude Agent", role="cli")
        self.append("Error: unrelated, quoting Agent build is not allowed to use Claude Agent")
        self.run_alert()
        self.assertFalse(self.inbox.exists())

        self.append("Error: Agent build is not allowed to use Claude Agent")
        self.append("Error: The Nix-provided Claude executable did not report a login status")
        self.run_alert()
        message = self.inbox.read_text()
        self.assertIn("test-host", message)
        self.assertIn("named reviewer", message)
        self.assertIn("login status", message)
        for private in ("/private/workspace", "ses_PRIVATE", "fixture-token"):
            self.assertNotIn(private, message)
        self.run_alert()
        self.assertEqual(self.inbox.read_text(), message)

    def test_unsupported_model_alert_omits_requested_id(self):
        self.append("Error: Model policy violation: unsupported claude-agent model private-id")
        self.run_alert()
        message = self.inbox.read_text()
        self.assertIn("unsupported model", message)
        self.assertNotIn("private-id", message)

    def test_failed_send_leaves_alert_eligible(self):
        self.append("Session.StepFailedError: Claude Agent does not accept OpenCode tool declarations")
        self.offline.touch()
        self.run_alert(status=1)
        self.assertFalse(self.state.exists())
        self.offline.unlink()
        self.run_alert()
        self.run_alert()
        self.assertEqual(self.inbox.read_text().count("tool declarations"), 1)

    def test_complete_line_at_tail_boundary_is_included(self):
        self.append("Error: Agent build is not allowed to use Claude Agent")
        failure = self.log.read_bytes()
        padding = b"x" * (4 * 1024 * 1024 - len(failure))
        self.log.write_bytes(b"\n" + failure + padding)
        self.run_alert()
        self.assertIn("named reviewer", self.inbox.read_text())

    def test_cooldown_is_recorded_after_acknowledgement(self):
        ack_time = self.root / "ack-time"
        self.sender.write_text(
            f'#!{sys.executable}\n'
            'import sys, time\n'
            'sys.stdin.read()\n'
            'time.sleep(1.1)\n'
            f'open({str(ack_time)!r}, "w").write(str(time.time()))\n'
            'print(\'{"message_id":42}\')\n'
        )
        self.append("Error: Agent build is not allowed to use Claude Agent")
        self.run_alert()
        self.assertGreaterEqual(
            json.loads(self.state.read_text())["routing"], float(ack_time.read_text())
        )


if __name__ == "__main__":
    unittest.main()
