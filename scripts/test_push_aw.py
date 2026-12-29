from __future__ import annotations

import sys
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parent))

import push_aw


class _Response:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status = status

    def raise_for_status(self):
        if self.status >= 400:
            raise push_aw.requests.HTTPError("private response details")

    def json(self):
        return self._payload


class PushAwCommandTests(unittest.TestCase):
    today = date(2026, 1, 1)
    yesterday = date(2025, 12, 31)

    def run_push(self, *args, missing_afk=False, first_response=None, sync_ok=True):
        def fake_get(url, params=None, timeout=None):
            nonlocal first_response
            if first_response is not None:
                response, first_response = first_response, None
                return response
            if url.endswith("/buckets"):
                return _Response({"aw-watcher-window_pc": {}, "aw-watcher-afk_pc": {}})
            if missing_afk and "afk_pc" in url and params["start"].startswith("2025-12-31"):
                return _Response([])
            return _Response([{"duration": 60}])

        with (
            patch.object(push_aw, "datetime", wraps=datetime) as clock,
            patch.object(push_aw.socket, "gethostname", return_value="pc"),
            patch.object(push_aw.requests, "get", side_effect=fake_get),
            patch.object(push_aw, "sync_to_sleeper_service", return_value=sync_ok) as upload,
        ):
            clock.now.return_value = datetime(2026, 1, 1, 0, 5, tzinfo=push_aw.TARGET_TZ)
            status = push_aw.main(list(args))
        return status, [call.args[1] for call in upload.call_args_list]

    def test_default_retries_yesterday_but_explicit_dates_are_single(self):
        self.assertEqual(self.run_push(), (0, [self.today, self.yesterday]))
        self.assertEqual(self.run_push("-y"), (0, [self.yesterday]))
        self.assertEqual(self.run_push("2025-12-25"), (0, [date(2025, 12, 25)]))

    def test_incomplete_retry_does_not_overwrite_yesterday(self):
        self.assertEqual(self.run_push(missing_afk=True), (1, [self.today]))

    def test_bad_bucket_response_still_allows_yesterday(self):
        for response in (_Response({}, 503), _Response([])):
            with self.subTest(status=response.status):
                self.assertEqual(self.run_push(first_response=response), (1, [self.yesterday]))

    def test_failed_transfer_returns_failure(self):
        self.assertEqual(self.run_push("-y", sync_ok=False), (1, [self.yesterday]))


class PushAwBucketSelectionTests(unittest.TestCase):
    def test_hostname_match_does_not_treat_mac_as_macbook(self) -> None:
        self.assertFalse(
            push_aw.hostname_matches_current_machine(
                "Elijahs-MacBook-Air.local",
                "Mac",
            )
        )

    def test_selects_device_buckets_when_current_hostname_has_tailscale_suffix(
        self,
    ) -> None:
        buckets = {
            "aw-watcher-window_Elijahs-MacBook-Air.local": {
                "hostname": "Elijahs-MacBook-Air.local"
            },
            "aw-watcher-afk_Elijahs-MacBook-Air.local": {
                "hostname": "Elijahs-MacBook-Air.local"
            },
            "aw-watcher-window_Other-Mac.local": {"hostname": "Other-Mac.local"},
        }
        events_by_bucket = {
            "aw-watcher-window_Elijahs-MacBook-Air.local": [
                {
                    "timestamp": "2026-07-02T00:00:00+08:00",
                    "duration": 60,
                    "data": {"app": "Zen"},
                }
            ],
            "aw-watcher-afk_Elijahs-MacBook-Air.local": [
                {
                    "timestamp": "2026-07-02T00:00:00+08:00",
                    "duration": 60,
                    "data": {"status": "not-afk"},
                }
            ],
            "aw-watcher-window_Other-Mac.local": [
                {
                    "timestamp": "2026-07-02T00:00:00+08:00",
                    "duration": 60,
                    "data": {"app": "Safari"},
                }
            ],
        }

        def fake_get(url, params=None, timeout=None):
            if url.endswith("/buckets"):
                return _Response(buckets)
            bucket_id = url.rsplit("/", 2)[-2]
            return _Response(events_by_bucket[bucket_id])

        with (
            patch.object(
                push_aw.socket,
                "gethostname",
                return_value="elijahs-macbook-air-2.tail82ff8b.ts.net",
            ),
            patch.object(push_aw.requests, "get", side_effect=fake_get),
        ):
            data = push_aw.get_aw_data(date(2026, 7, 2))

        self.assertEqual(
            {
                "aw-watcher-window_Elijahs-MacBook-Air.local": events_by_bucket[
                    "aw-watcher-window_Elijahs-MacBook-Air.local"
                ],
                "aw-watcher-afk_Elijahs-MacBook-Air.local": events_by_bucket[
                    "aw-watcher-afk_Elijahs-MacBook-Air.local"
                ],
            },
            data,
        )

    def test_falls_back_to_non_empty_watcher_buckets_when_hostname_match_is_empty(
        self,
    ) -> None:
        buckets = {
            "aw-watcher-window_Mac": {"hostname": "Mac"},
            "aw-watcher-afk_Mac": {"hostname": "Mac"},
            "aw-watcher-window_Elijahs-MacBook-Air.local": {
                "hostname": "Elijahs-MacBook-Air.local"
            },
            "aw-watcher-afk_Elijahs-MacBook-Air.local": {
                "hostname": "Elijahs-MacBook-Air.local"
            },
        }
        events_by_bucket = {
            "aw-watcher-window_Mac": [],
            "aw-watcher-afk_Mac": [],
            "aw-watcher-window_Elijahs-MacBook-Air.local": [
                {
                    "timestamp": "2026-07-02T00:00:00+08:00",
                    "duration": 60,
                    "data": {"app": "Zen"},
                }
            ],
            "aw-watcher-afk_Elijahs-MacBook-Air.local": [
                {
                    "timestamp": "2026-07-02T00:00:00+08:00",
                    "duration": 60,
                    "data": {"status": "not-afk"},
                }
            ],
        }

        def fake_get(url, params=None, timeout=None):
            if url.endswith("/buckets"):
                return _Response(buckets)
            bucket_id = url.rsplit("/", 2)[-2]
            return _Response(events_by_bucket[bucket_id])

        with (
            patch.object(push_aw.socket, "gethostname", return_value="Mac"),
            patch.object(push_aw.requests, "get", side_effect=fake_get),
        ):
            data = push_aw.get_aw_data(date(2026, 7, 2))

        self.assertEqual(
            {
                "aw-watcher-window_Elijahs-MacBook-Air.local": events_by_bucket[
                    "aw-watcher-window_Elijahs-MacBook-Air.local"
                ],
                "aw-watcher-afk_Elijahs-MacBook-Air.local": events_by_bucket[
                    "aw-watcher-afk_Elijahs-MacBook-Air.local"
                ],
            },
            data,
        )


if __name__ == "__main__":
    unittest.main()
