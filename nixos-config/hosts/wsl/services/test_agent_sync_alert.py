import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


PIN = ["reviewer", "claude-agent/fable#medium", "model_unavailable"]
CATALOG_OUTAGE = ["catalog", "-", "catalog_unavailable"]


class AgentSyncAlertTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.event, self.inbox, self.state, self.ack = (
            self.root / name for name in ("event", "inbox", "state", "ack")
        )
        self.validator = self.root / "validator"
        self.validator.write_text(
            f"#!/bin/sh\n[ -z \"$TELEGRAM_BOT_TOKEN\" ] || exit 2\ncat '{self.event}'\n"
            f"[ \"$(cat '{self.event}')\" = '[]' ]\n"
        )
        self.validator.chmod(0o700)
        self.sender = self.root / "sender"
        self.sender.write_text(
            f"#!/bin/sh\n[ ! -e '{self.root / 'offline'}' ] || exit 1\n"
            f"cat >> '{self.inbox}'\nprintf '\\n' >> '{self.inbox}'\ncat '{self.ack}'\n"
        )
        self.sender.chmod(0o700)
        self.ack.write_text('{"message_id": 123}')

    def notify(self, issues, status=0):
        self.event.write_text(json.dumps(issues) + "\n")
        result = subprocess.run(
            [
                sys.executable,
                Path(__file__).with_name("agent-sync-alert.py"),
                self.validator,
                self.sender,
                self.state,
                "test-host",
            ],
            capture_output=True,
            text=True,
            env={**os.environ, "TELEGRAM_BOT_TOKEN": "fixture-only"},
        )
        self.assertEqual(result.returncode, status, result.stderr)

    def test_retries_and_sends_each_unresolved_issue_once(self):
        effort = ["reviewer", "claude-agent/fable#medium", "variant_unavailable"]
        (self.root / "offline").touch()
        self.notify([PIN], status=1)
        self.assertFalse(self.inbox.exists())
        (self.root / "offline").unlink()
        self.notify([PIN])
        previous = self.state.read_bytes()
        self.notify(None, status=1)
        self.assertEqual(self.state.read_bytes(), previous)
        self.notify([PIN])
        self.notify([PIN, effort])
        self.notify([effort])
        self.notify([PIN, effort])
        text = self.inbox.read_text()
        self.assertEqual(text.count("model unavailable"), 2)
        self.assertEqual(text.count("effort unavailable"), 1)
        self.assertIn("test-host", text)
        self.assertIn("claude-agent/fable#medium", text)

    def test_catalog_outage_does_not_reset_pin_alert_history(self):
        self.notify([PIN])
        offline = self.root / "offline"
        offline.touch()
        self.notify([CATALOG_OUTAGE], status=1)
        offline.unlink()
        self.notify([PIN])
        self.notify([CATALOG_OUTAGE])
        self.notify([CATALOG_OUTAGE])
        self.notify([PIN])
        self.assertEqual(self.inbox.read_text().count("model unavailable"), 1)
        self.assertEqual(self.inbox.read_text().count("could not read"), 1)

        self.notify([])
        self.notify([PIN])
        self.assertEqual(self.inbox.read_text().count("model unavailable"), 2)

    def test_ambiguous_acknowledgements_leave_issue_eligible_for_retry(self):
        for bad_ack in (
            '{"message_id":0,"message_id":41}',
            '{"error":"delivery_failed","message_id":41}',
        ):
            with self.subTest(bad_ack=bad_ack):
                self.ack.write_text(bad_ack)
                self.notify([PIN], status=1)
                self.assertFalse(self.state.exists())

        self.ack.write_text('{"message_id":41}')
        self.notify([PIN])
        self.notify([PIN])
        self.assertEqual(self.inbox.read_text().count("model unavailable"), 3)


if __name__ == "__main__":
    unittest.main()
