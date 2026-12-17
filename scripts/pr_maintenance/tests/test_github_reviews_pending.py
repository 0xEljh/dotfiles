import unittest
from urllib.parse import urlsplit

from pr_maintenance.github import GitHub, GitHubError


HEAD = "a" * 40
BOT = {"login": "chatgpt-codex-connector[bot]"}
EYES = {"user": BOT, "content": "eyes", "created_at": "2026-01-01T01:00:00Z"}
LATER = "2026-01-01T02:00:00Z"
REQUEST = {"id": 17, "body": "@Codex review for regressions", "user": {"login": "sam"}}


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.github = GitHub({"github_app_id": 12, "github_installation_id": 34})
        self.github._get = self.respond
        self.data = {
            "/pulls/1": {"head": {"sha": HEAD}, "requested_reviewers": [], "requested_teams": []},
            "/pulls/1/reviews": [],
            f"/commits/{HEAD}/check-runs": {"check_runs": []},
            "/issues/1/reactions": [],
            "/issues/1/comments": [],
        }

    def respond(self, url, params=None):
        path = urlsplit(url).path.removeprefix("/repos/org/project")
        value = self.data[path]
        if isinstance(value, Exception):
            raise value
        return value, {}

    def pending(self):
        return self.github.reviews_pending("org/project", 1, HEAD)

    def test_requests_and_draft_reviews(self):
        for key in ("requested_reviewers", "requested_teams"):
            self.data["/pulls/1"][key] = [{"id": 7}]
            self.assertTrue(self.pending())
            self.data["/pulls/1"][key] = []
        self.data["/pulls/1/reviews"] = [{"state": "PENDING"}]
        self.assertTrue(self.pending())

    def test_only_active_review_checks_block(self):
        runs = self.data[f"/commits/{HEAD}/check-runs"]["check_runs"]
        runs.extend([{"name": "preview", "status": "queued"}, {"name": "Code Review", "status": "completed"}])
        self.assertFalse(self.pending())
        runs.append({"name": "CodeRabbit", "status": "in_progress"})
        self.assertTrue(self.pending())

    def test_pr_eyes_need_a_later_codex_completion(self):
        self.data["/issues/1/reactions"] = [EYES | {"user": {"login": "codex-fan"}}]
        self.assertFalse(self.pending())
        self.data["/issues/1/reactions"].append(EYES)
        self.assertTrue(self.pending())
        self.data["/pulls/1/reviews"] = [{"user": BOT, "state": "COMMENTED", "submitted_at": LATER}]
        self.assertFalse(self.pending())
        self.data["/issues/1/reactions"] = [EYES | {"created_at": "2026-01-02T01:00:00Z"}]
        self.assertTrue(self.pending())

    def test_comment_eyes_scope_and_completion(self):
        self.data["/issues/1/comments"] = [REQUEST | {"body": "@codex fix tests"}]
        self.assertFalse(self.pending())
        self.data["/issues/1/comments"].append(REQUEST)
        self.data["/issues/comments/17/reactions"] = [EYES]
        self.assertTrue(self.pending())
        self.data["/issues/comments/17/reactions"].append(EYES | {"content": "+1", "created_at": LATER})
        self.assertFalse(self.pending())

    def test_codex_no_findings_response_ends_eyes(self):
        self.data["/issues/1/reactions"] = [EYES]
        self.data["/issues/1/comments"] = [
            {"user": BOT, "body": "Codex Review: Didn't find any major issues.", "created_at": LATER},
        ]
        self.assertFalse(self.pending())

    def test_unknown_evidence_does_not_clear_gate(self):
        for path, value in [
            ("/issues/1/reactions", GitHubError("denied")),
            ("/issues/1/reactions", [EYES | {"created_at": None}]),
            ("/pulls/1/reviews", [{}]),
            ("/pulls/1", self.data["/pulls/1"] | {"head": {"sha": "b" * 40}}),
        ]:
            previous = self.data[path]
            with self.subTest(path=path), self.assertRaises(GitHubError):
                self.data[path] = value
                self.pending()
            self.data[path] = previous
