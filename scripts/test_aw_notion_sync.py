from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parent))

import aw_notion_sync
import notion_day


class _FakeDataSources:
    def __init__(self) -> None:
        self.queries = []

    def query(self, **kwargs):
        self.queries.append(kwargs)
        return {"results": []}


class _FakePages:
    def __init__(self) -> None:
        self.created = []

    def create(self, **kwargs):
        self.created.append(kwargs)
        return {"id": "created-page-id"}

    def retrieve(self, page_id):
        return {"properties": {}}


class _FakeNotion:
    def __init__(self) -> None:
        self.data_sources = _FakeDataSources()
        self.pages = _FakePages()


class SyncDateTests(unittest.TestCase):
    def test_failed_property_lookup_cannot_write_over_a_manual_tag(self):
        notion = _RecordingNotion()
        with (
            patch.object(notion.pages, "retrieve", side_effect=TimeoutError),
            patch.object(aw_notion_sync, "load_aw_data_for_journal_day", return_value={}),
            patch.object(aw_notion_sync, "load_phone_intervals", return_value=[phone("GitHub")]),
            patch.object(aw_notion_sync, "fetch_sleep_summary", return_value=None),
        ):
            result = aw_notion_sync.sync_date(date(2026, 7, 1), notion)
        self.assertEqual([], notion.updates)
        self.assertFalse(result)

    def test_cli_reports_failed_days_to_the_sync_runner(self):
        with (
            patch.object(sys, "argv", ["aw_notion_sync.py", "--date", "2026-07-01"]),
            patch.object(aw_notion_sync, "Client"),
            patch.object(aw_notion_sync, "sync_date", return_value=False),
            self.assertRaises(SystemExit) as raised,
        ):
            aw_notion_sync.main()
        self.assertEqual(1, raised.exception.code)

    def test_creates_page_even_when_hourly_stats_are_empty(self) -> None:
        notion = _FakeNotion()

        with (
            patch.object(
                aw_notion_sync,
                "load_aw_data_for_journal_day",
                return_value={"aw-watcher-window_host": [{"id": 1}]},
            ),
            patch.object(aw_notion_sync, "compute_hourly_stats", return_value={}),
            patch.object(aw_notion_sync, "fetch_sleep_summary", return_value=None),
            patch.object(aw_notion_sync, "load_phone_intervals", return_value=[]),
        ):
            result = aw_notion_sync.sync_date(date(2026, 6, 4), notion)

        self.assertTrue(result)
        self.assertEqual(1, len(notion.pages.created))
        self.assertEqual(
            {
                "title": {"title": [{"text": {"content": "2026-06-04"}}]},
                "Date": {"date": {"start": "2026-06-04"}},
            },
            notion.pages.created[0]["properties"],
        )


class _RecordingPages:
    def __init__(self, updates):
        self._updates = updates

    def retrieve(self, page_id):
        return {"properties": {}}

    def update(self, page_id, properties):
        self._updates.append(properties)
        return {}


class _RecordingChildren:
    def __init__(self, appended):
        self._appended = appended

    def list(self, block_id):
        return {"results": []}

    def append(self, block_id, children):
        self._appended.append(children)
        return {}


class _RecordingBlocks:
    def __init__(self, appended):
        self.children = _RecordingChildren(appended)

    def delete(self, block_id):
        return {}


class _RecordingNotion:
    def __init__(self):
        self.updates = []
        self.appended = []
        self.data_sources = _FakeDataSources()
        self.data_sources.query = lambda **kw: {"results": [{"id": "page-1"}]}
        self.pages = _RecordingPages(self.updates)
        self.blocks = _RecordingBlocks(self.appended)


class ContributorSeamTests(unittest.TestCase):
    def test_sleep_logs_on_no_aw_day(self) -> None:
        notion = _RecordingNotion()
        fake_sleep = {
            "date": "2026-06-14",
            "sleep": {"duration_hours": 7.55, "duration_text": "7h33m"},
            "sleeping_hours": [0, 1, 2, 3, 4, 5, 6],
        }

        with (
            patch.object(
                aw_notion_sync, "load_aw_data_for_journal_day", return_value={}
            ),
            patch.object(aw_notion_sync, "fetch_sleep_summary", return_value=fake_sleep),
            patch.object(aw_notion_sync, "load_phone_intervals", return_value=[]),
        ):
            result = aw_notion_sync.sync_date(date(2026, 6, 14), notion)

        self.assertTrue(result)
        hourly_update = next(u for u in notion.updates if "00:00" in u)
        self.assertEqual({"select": {"name": "Bio"}}, hourly_update["00:00"])
        self.assertEqual({"select": {"name": "Bio"}}, hourly_update["06:00"])
        self.assertNotIn("07:00", hourly_update)
        prop_update = next(u for u in notion.updates if "Sleep Hours" in u)
        self.assertEqual({"number": 7.55}, prop_update["Sleep Hours"])


def phone(app, hour=10, minutes=60):
    start = datetime(2026, 7, 1, hour, tzinfo=aw_notion_sync.TARGET_TZ)
    return (start, start + timedelta(minutes=minutes), app)


def event(stamp, seconds, **data):
    return {"timestamp": stamp, "duration": seconds, "data": data}


class JournalTests(unittest.TestCase):
    def test_singapore_day_writes_work_and_sleep_without_replacing_manual_values(self):
        notion = _RecordingNotion()
        existing = {
            "13:00": {"select": {"name": "Life Ops"}},
            "Sleep Hours": {"number": 0},
        }
        desktop = {
            "aw-watcher-afk_mac": [event("2026-07-01T00:00:00Z", 6 * 3600, status="not-afk")],
            "aw-watcher-window_mac": [
                event("2026-07-01T00:00:00Z", 7200, app="Zen"),
                event("2026-07-01T04:00:00Z", 3600, app="wezterm-gui.exe", title="OpenCode"),
                event("2026-07-01T05:00:00Z", 3600, app="Notion.exe"),
            ],
            "aw-watcher-web-firefox_mac": [
                event("2026-07-01T00:00:00Z", 3600, url="https://app.notion.com/workspace"),
                event("2026-07-01T01:00:00Z", 3600, url="https://t3.chat/"),
            ],
        }
        mobile = [phone("T3 Code"), phone("Telegram", 11), phone("Notion", 12)]
        sleep = {"sleeping_hours": [7, 10], "sleep": {"duration_hours": 7.5}}
        with (
            patch.object(notion.pages, "retrieve", return_value={"properties": existing}),
            patch.object(aw_notion_sync, "load_aw_data_for_journal_day", return_value=desktop),
            patch.object(aw_notion_sync, "load_phone_intervals", return_value=mobile),
            patch.object(aw_notion_sync, "fetch_sleep_summary", return_value=sleep),
        ):
            self.assertTrue(aw_notion_sync.sync_date(date(2026, 7, 1), notion))
        self.assertEqual([{
            "07:00": {"select": {"name": "Bio"}},
            "08:00": {"select": {"name": "Shallow Work"}},
            "09:00": {"select": {"name": "Shallow Work"}},
            "10:00": {"select": {"name": "Deep Work"}},
        }], notion.updates)
        rows = notion.appended[0][0]["table"]["children"]
        cells = [[c[0]["text"]["content"] for c in r["table_row"]["cells"]] for r in rows]
        self.assertEqual(["1h", "-", "[60m] Notion: 60m", "-"], cells[1][1:5])
        self.assertEqual(["1h", "-", "-", "1h"], cells[4][1:5])
        self.assertEqual(["1h", "-", "-", "1h"], cells[5][1:5])
        self.assertEqual(
            ["TOTAL", "6h", "[60m] T3 Code: 60m", "[180m] Notion: 120m, T3: 60m", "2h"],
            cells[-1][:5],
        )

    def test_conflicting_tabs_do_not_earn_dev_time(self):
        stamp = "2026-07-01T10:00:00+08:00"
        data = {
            "aw-watcher-window_mac": [event(stamp, 3600, app="Firefox")],
            "aw-watcher-afk_mac": [event(stamp, 3600, status="not-afk")],
            "aw-watcher-web-firefox_mac": [
                event(stamp, 1860, url="https://bbc.com"),
                event("2026-07-01T10:29:00+08:00", 1860, url="https://github.com"),
            ],
        }
        for url in ("https://bbc.com", "https://[incomplete"):
            with self.subTest(url=url):
                data["aw-watcher-web-firefox_mac"][0]["data"]["url"] = url
                hour = aw_notion_sync.compute_hourly_stats(data)[10]
                self.assertEqual({"GitHub": 1740}, hour["coding_tools"])
                self.assertIsNone(aw_notion_sync.determine_hourly_select_value(hour))

    def test_missing_phone_store_keeps_desktop_with_partial_coverage(self):
        stamp = "2026-07-01T10:00:00+08:00"
        data = {
            "aw-watcher-window_mac": [event(stamp, 3600, app="Code")],
            "aw-watcher-afk_mac": [event(stamp, 3600, status="not-afk")],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "absent.sqlite")
            intervals = aw_notion_sync.load_phone_intervals(date(2026, 7, 1), path)
            self.assertFalse(path.exists())
        stats = aw_notion_sync.compute_hourly_stats(data, intervals)
        total = aw_notion_sync.build_notion_blocks(stats)[0]["table"]["children"][-1]
        cells = [cell[0]["text"]["content"] for cell in total["table_row"]["cells"]]
        self.assertEqual(["TOTAL (partial)", "1h", "[60m] VS Code: 60m"], cells[:3])

    def test_app_and_site_rounding_cannot_show_61_minutes(self):
        data = {
            "aw-watcher-window_mac": [],
            "aw-watcher-web-firefox_mac": [],
            "aw-watcher-afk_mac": [event("2026-07-01T10:00:00+08:00", 3600, status="not-afk")],
        }
        start = phone("")[0]
        for app, duration in [("Zen", 1180), ("Firefox", 1180), ("LibreWolf", 1240)]:
            data["aw-watcher-window_mac"].append(event(start.isoformat(), duration, app=app))
            data["aw-watcher-web-firefox_mac"].append(
                event(start.isoformat(), duration, url=f"https://{app}.example")
            )
            start += timedelta(seconds=duration)
        stats = aw_notion_sync.compute_hourly_stats(data)
        rows = aw_notion_sync.build_notion_blocks(stats)[0]["table"]["children"]
        for row in rows[1:]:
            for cell in row["table_row"]["cells"][-2:]:
                parts = cell[0]["text"]["content"].split(", ")
                self.assertEqual(60, sum(int(part.split("(")[1][:-2]) for part in parts))

    def test_replaces_only_the_activity_table_after_successful_append(self):
        notion = _RecordingNotion()
        deleted = []
        notion.blocks.delete = lambda block_id: deleted.append(block_id)
        old = ["Hour", "Active", "Dev Tools", "Planning", "Top Apps", "Top Sites"]
        tables = {
            "notes": ["Hour", "Agenda"],
            "old": old,
            "report": ["Hour", "Active", "Dev", "Design", "Other active", "Top Apps", "Top Sites"],
        }
        def children(block_id):
            if block_id == "page-1":
                return {"results": [{"id": name, "type": "table"} for name in tables]}
            return {"results": [aw_notion_sync.make_table_row(tables[block_id])]}

        notion.blocks.children.list = children
        stats = aw_notion_sync.compute_hourly_stats({}, [phone("GitHub")])
        blocks = aw_notion_sync.build_notion_blocks(stats)
        with patch.object(notion.blocks.children, "append", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                aw_notion_sync._replace_aw_blocks(notion, "page-1", blocks)
        self.assertEqual([], deleted)
        aw_notion_sync._replace_aw_blocks(notion, "page-1", blocks)
        self.assertEqual(["old", "report"], deleted)
        self.assertEqual([blocks], notion.appended)

    def test_conflicting_overlap_cannot_inflate_work_or_earn_a_tag(self):
        stamp = "2026-07-01T10:00:00+08:00"
        desktop = {
            "aw-watcher-window_mac": [event(stamp, 2400, app="wezterm-gui.exe", title="OpenCode")],
            "aw-watcher-afk_mac": [event(stamp, 3600, status="not-afk")],
        }
        start, end, app = phone("ChatGPT")
        stats = aw_notion_sync.compute_hourly_stats(
            desktop, [(start + timedelta(minutes=20), end, app)]
        )
        self.assertEqual(3600, stats[10]["active_time"])
        self.assertEqual({"OpenCode": 1200}, stats[10]["coding_tools"])
        self.assertEqual({"ChatGPT": 1200}, stats[10]["planning_tools"])
        self.assertIsNone(aw_notion_sync.determine_hourly_select_value(stats[10]))
        table = aw_notion_sync.build_notion_blocks(stats)[0]["table"]
        header, row, total = [
            [cell[0]["text"]["content"] for cell in block["table_row"]["cells"]]
            for block in table["children"]
        ]
        self.assertEqual(["Active", "Dev", "Design", "Other active"], header[1:5])
        self.assertEqual(["1h", "[20m] OpenCode: 20m", "[20m] ChatGPT: 20m", "20m"], row[1:5])
        self.assertEqual("TOTAL", total[0])
        self.assertEqual(row[1:], total[1:])

    def test_same_category_and_duplicate_windows_count_once(self):
        stamp = "2026-07-01T10:00:00+08:00"
        window = event(stamp, 3600, app="WezTerm", title="Claude Code")
        desktop = {
            "aw-watcher-window_mac": [window, window],
            "aw-watcher-afk_mac": [event(stamp, 3600, status="not-afk")],
            "aw-watcher-web-firefox_mac": [event(stamp, 3600, url="https://chatgpt.com")],
        }
        hour = aw_notion_sync.compute_hourly_stats(desktop, [phone("GitHub", minutes=10)])[10]
        self.assertEqual({"Multiple tools": 600, "Claude Code": 3000}, hour["coding_tools"])
        self.assertEqual([], hour["top_sites"])
        self.assertEqual(3600, hour["active_time"])
        self.assertEqual("Deep Work", aw_notion_sync.determine_hourly_select_value(hour))

    def test_only_matching_browser_on_active_host_counts(self):
        stamp = "2026-07-01T10:00:00+08:00"
        desktop = {
            "aw-watcher-window_mac": [event(stamp, 3600, app="Zen")],
            "aw-watcher-afk_mac": [event(stamp, 2400, status="not-afk")],
            "aw-watcher-web-firefox_mac": [event(stamp, 1200, url="https://chatgpt.com")],
            "aw-watcher-web-chrome_mac": [event(stamp, 3600, url="https://github.com")],
            "aw-watcher-web-firefox_pc": [event(stamp, 3600, url="https://github.com")],
        }
        hour = aw_notion_sync.compute_hourly_stats(desktop)[10]
        self.assertEqual(2400, hour["active_time"])
        self.assertEqual({"ChatGPT": 1200}, hour["ai_chat_time"])
        self.assertEqual(1200, hour["planning_total"])
        self.assertEqual({}, hour["coding_tools"])
        self.assertEqual([("chatgpt.com", 1200)], hour["top_sites"])

    def test_journal_clips_both_midnights_and_splits_the_hour(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(aw_notion_sync, "AW_DATA_DIR", tmp):
            for day, duration in [("2026-06-30", 4200), ("2026-07-01", 900)]:
                stamp = f"{day}T15:55:00Z"
                Path(tmp, f"aw_mac_{day}.json").write_text(json.dumps({
                    "aw-watcher-window_mac": [event(stamp, duration, app="Code")],
                    "aw-watcher-afk_mac": [event(stamp, duration, status="not-afk")],
                }))
            data = aw_notion_sync.load_aw_data_for_journal_day(date(2026, 7, 1))
            stats = aw_notion_sync.compute_hourly_stats(data)
            self.assertEqual({0: 3600, 1: 300, 23: 300}, {h: s["active_time"] for h, s in stats.items()})

    def test_phone_boundaries_offsets_and_system_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "events.sqlite")
            db = sqlite3.connect(path)
            db.execute("CREATE TABLE life_events(source, observed_at, event_type, payload_json)")
            for stamp, app in [
                ("2026-06-30T15:57:00Z", "Claude"),
                ("2026-07-01T00:04:00+08:00", "System UI"),
                ("2026-06-30T16:05:00Z", "Telegram"),
                ("2026-07-01T00:10:00+08:00", None),
                ("2026-07-01T01:30:00+08:00", "GitHub"),
                ("2026-07-01T04:00:00+08:00", "Launcher"),
                ("2026-07-01T23:58:00+08:00", "Notion"),
            ]:
                db.execute("INSERT INTO life_events VALUES ('phone',?,?,?)",
                           (stamp, "app_foreground" if app else "screen_off", json.dumps({"app": app})))
            db.commit()
            db.close()
            intervals = aw_notion_sync.load_phone_intervals(date(2026, 7, 1), path)
            stats = aw_notion_sync.compute_hourly_stats({}, intervals)
            self.assertEqual({0: 540, 1: 1800, 2: 1800, 23: 120}, {h: s["active_time"] for h, s in stats.items()})
            self.assertEqual({"Claude": 240}, stats[0]["planning_tools"])
            total = aw_notion_sync.build_notion_blocks(stats)[0]["table"]["children"][-1]
            self.assertIn("partial", total["table_row"]["cells"][0][0]["text"]["content"].lower())

    def test_last_phone_signal_uses_utc_query_window_before_local_bucketing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "events.sqlite")
            db = sqlite3.connect(path)
            db.execute("CREATE TABLE life_events(source, observed_at, event_type, payload_json)")
            db.execute("""INSERT INTO life_events VALUES
                       ('phone','2026-06-30T18:42:53Z','app_foreground','{"app":"Telegram"}'),
                       ('phone','2026-07-01T02:00:00Z','screen_off','{}')""")
            db.commit()
            db.close()
            intervals = aw_notion_sync.load_phone_intervals(date(2026, 7, 1), path)
            stats = aw_notion_sync.compute_hourly_stats({}, intervals)
            self.assertEqual({2: 1027}, {h: s["active_time"] for h, s in stats.items()})


class PhoneMergeTests(unittest.TestCase):
    def test_phone_only_hour_is_active(self) -> None:
        stats = aw_notion_sync.compute_hourly_stats(
            {}, [phone("YouTube", hour=21, minutes=30)]
        )

        self.assertIn(21, stats)
        self.assertGreaterEqual(stats[21]["active_time"], 1800)
        labels = [app for app, _ in stats[21]["top_apps"]]
        self.assertTrue(any("YouTube" in label for label in labels))


class DesktopFilteringWarningTests(unittest.TestCase):
    def test_drops_uncovered_host_when_another_host_has_afk_coverage(self) -> None:
        all_data = {
            "aw-watcher-window_Central-Node": [
                {
                    "timestamp": "2026-07-01T10:00:00+08:00",
                    "duration": 3600,
                    "data": {"app": "Zen", "title": "Claude"},
                }
            ],
            "aw-watcher-web-firefox_Central-Node": [
                {
                    "timestamp": "2026-07-01T10:00:00+08:00",
                    "duration": 3600,
                    "data": {"url": "https://claude.ai/login", "title": "Claude"},
                }
            ],
            "aw-watcher-window_mac": [
                {
                    "timestamp": "2026-07-01T10:00:00+08:00",
                    "duration": 600,
                    "data": {"app": "kitty", "title": "opencode"},
                }
            ],
            "aw-watcher-afk_mac": [
                {
                    "timestamp": "2026-07-01T10:00:00+08:00",
                    "duration": 600,
                    "data": {"status": "not-afk"},
                }
            ],
        }

        stats = aw_notion_sync.compute_hourly_stats(all_data)[10]

        self.assertEqual(600, stats["active_time"])
        self.assertEqual({"OpenCode": 600.0}, stats["coding_tools"])
        self.assertEqual({}, stats["ai_chat_time"])

    def test_drops_desktop_activity_when_all_afk_coverage_is_missing(self) -> None:
        all_data = {
            "aw-watcher-web-firefox_Central-Node": [
                {
                    "timestamp": "2026-07-01T10:00:00+08:00",
                    "duration": 3600,
                    "data": {"url": "https://claude.ai/login", "title": "Claude"},
                }
            ]
        }

        with patch("builtins.print"):
            stats = aw_notion_sync.compute_hourly_stats(all_data)

        self.assertEqual({}, stats)

    def test_warns_when_afk_filter_removes_all_desktop_activity(self) -> None:
        all_data = {
            "aw-watcher-window_host": [
                {
                    "timestamp": "2026-07-01T00:00:00+08:00",
                    "duration": 3600,
                    "data": {"app": "Zen", "title": "Release notes"},
                }
            ],
            "aw-watcher-afk_host": [
                {
                    "timestamp": "2026-07-01T00:00:00+08:00",
                    "duration": 3600,
                    "data": {"status": "afk"},
                }
            ],
        }

        with patch("builtins.print") as print_mock:
            stats = aw_notion_sync.compute_hourly_stats(
                all_data, [phone("YouTube", minutes=30)]
            )

        self.assertIn(10, stats)
        printed = "\n".join(str(call.args[0]) for call in print_mock.call_args_list)
        self.assertIn("desktop ActivityWatch events", printed)
        self.assertIn("AFK", printed)


class PhoneClassificationTests(unittest.TestCase):
    def _classify(self, app):
        stats = aw_notion_sync.compute_hourly_stats({}, [phone(app)])
        return aw_notion_sync.determine_hourly_select_value(stats[10])

    def test_phone_coding_app_is_deep_work(self):
        self.assertEqual("Deep Work", self._classify("Termux"))
        for app in ("T3 Code", "T3 Code (Alpha)"):
            stats = aw_notion_sync.compute_hourly_stats({}, [phone(app)])
            self.assertEqual({"T3 Code": 3600}, stats[10]["coding_tools"])

    def test_phone_ai_app_is_shallow_work(self):
        self.assertEqual("Shallow Work", self._classify("Claude"))
        self.assertEqual("Shallow Work", self._classify("T3 Chat"))
        self.assertEqual("Shallow Work", self._classify("t3.chat"))
        stats = aw_notion_sync.compute_hourly_stats({}, [phone("com.openai.chatgpt")])
        self.assertEqual({"ChatGPT": 3600}, stats[10]["planning_tools"])

    def test_phone_planning_app_is_shallow_work(self):
        self.assertEqual("Shallow Work", self._classify("Notion"))

    def test_phone_comms_app_is_not_work(self):
        self.assertIsNone(self._classify("WhatsApp"))
        self.assertIsNone(self._classify("Telegram"))


class WebsiteClassificationTests(unittest.TestCase):
    def _classify(self, url: str, title: str = "") -> tuple[str | None, dict]:
        stats = aw_notion_sync.compute_hourly_stats(
            {
                "aw-watcher-window_host": [event("2026-07-02T10:00:00+08:00", 3600, app="Firefox")],
                "aw-watcher-web-firefox_host": [
                    {
                        "timestamp": "2026-07-02T10:00:00+08:00",
                        "duration": 3600.0,
                        "data": {"url": url, "title": title},
                    }
                ],
                "aw-watcher-afk_host": [
                    {
                        "timestamp": "2026-07-02T10:00:00+08:00",
                        "duration": 3600.0,
                        "data": {"status": "not-afk"},
                    }
                ],
            }
        )[10]
        return aw_notion_sync.determine_hourly_select_value(stats), stats

    def test_github_web_activity_is_deep_work(self) -> None:
        classification, stats = self._classify(
            "https://github.com/org/repo/pull/1", "Pull request"
        )

        self.assertEqual("Deep Work", classification)
        self.assertEqual(3600.0, stats["coding_tools"]["GitHub"])
        self.assertNotIn("GitHub", stats["planning_tools"])

    def test_notion_web_activity_is_shallow_work(self) -> None:
        for host in ("www.notion.so", "notion.com", "app.notion.com", "www.notion.com"):
            with self.subTest(host=host):
                classification, stats = self._classify(f"https://{host}/workspace/page")
                self.assertEqual("Shallow Work", classification)
                self.assertEqual({"Notion": 3600}, stats["planning_tools"])
                self.assertEqual({}, stats["ai_chat_time"])

    def test_invalid_or_unrelated_tabs_do_not_earn_work(self):
        for url in (
            "https://app.notion.com.example.org/",
            "https://notnotion.com/",
            "https://app.notion.com:bad/",
            "https://t3.chat:99999/",
            "https://bad host.notion.com/",
            "https://bad host.t3.chat/",
            "https://web.telegram.org/",
            42,
        ):
            with self.subTest(url=url):
                classification, stats = self._classify(url, "Notion")
                self.assertIsNone(classification)
                self.assertEqual(3600, stats["active_time"])
                self.assertEqual(0, stats["planning_total"])

    def test_non_text_title_does_not_discard_known_foreground_activity(self):
        classification, stats = self._classify("https://app.notion.com/", title=42)
        self.assertEqual("Shallow Work", classification)
        self.assertEqual({"Notion": 3600}, stats["planning_tools"])

    def test_recent_observed_patterns_drive_hourly_classification(self) -> None:
        development = {
            "https://docs.z.ai/scenario-example/develop-tools/opencode": "Z.ai Docs",
            "https://wandb.ai/workspace/experiment/runs/run-id": "Weights & Biases",
        }
        planning = {
            "https://z.ai/manage-apikey/apikey-list": "Z.ai API Platform",
            "https://z.ai/subscribe": "Z.ai API Platform",
            "https://arxiv.org/abs/2607.12345": "arXiv",
            "https://artificialanalysis.ai/models/model-name": "AI Model Research",
            "https://teams.microsoft.com/light-meetings/launch": "Microsoft Teams",
            "https://app.macroscope.com/overview": "Macroscope Planning",
            "https://0xeljh.com/": "Expedition Log",
            "https://ma.to/": "Event Planning",
            "https://thinkingmachines.ai/": "Technical Reading",
        }

        for url, label in development.items():
            with self.subTest(url=url):
                classification, stats = self._classify(url)
                self.assertEqual("Deep Work", classification)
                self.assertEqual(3600.0, stats["coding_tools"][label])
                self.assertNotIn(label, stats["planning_tools"])

        for url, label in planning.items():
            with self.subTest(url=url):
                classification, stats = self._classify(url)
                self.assertEqual("Shallow Work", classification)
                self.assertEqual(3600.0, stats["planning_tools"][label])

    def test_path_specific_rules_do_not_classify_ambiguous_homepages(self) -> None:
        for url in ("https://www.goodfire.ai/", "https://x.com/home"):
            with self.subTest(url=url):
                classification, stats = self._classify(url)
                self.assertIsNone(classification)
                self.assertEqual({}, stats["coding_tools"])
                self.assertEqual({}, stats["planning_tools"])


class _DictNotion:
    def __init__(self, existing=None):
        self.updates = []
        outer = self

        class _Pages:
            def retrieve(self, page_id):
                return {"properties": dict(existing or {})}

            def update(self, page_id, properties):
                outer.updates.append(properties)
                return {}

        self.pages = _Pages()


def _ensure(notion, date_str):
    return "page-id"


def _noop_blocks(notion, page_id, blocks):
    return None


class WriteDayPageTests(unittest.TestCase):
    def _contrib(self, **kw):
        def c(date_str):
            return notion_day.Contribution(**kw)

        return c

    def test_higher_priority_hour_tag_wins_regardless_of_order(self):
        notion = _DictNotion()
        bio = self._contrib(hour_tags={2: ("bio", notion_day.PRIORITY_BIO)})
        work = self._contrib(hour_tags={2: ("Deep Work", notion_day.PRIORITY_WORK)})

        notion_day.write_day_page(
            notion, "2026-06-14", [bio, work],
            ensure_page=_ensure, replace_blocks=_noop_blocks,
        )

        select = next(u for u in notion.updates if "02:00" in u)
        self.assertEqual({"select": {"name": "Deep Work"}}, select["02:00"])

    def test_existing_page_value_is_never_overwritten(self):
        notion = _DictNotion(existing={"02:00": {"select": {"name": "Meeting"}}})
        work = self._contrib(hour_tags={2: ("Deep Work", notion_day.PRIORITY_WORK)})

        notion_day.write_day_page(
            notion, "2026-06-14", [work],
            ensure_page=_ensure, replace_blocks=_noop_blocks,
        )

        self.assertEqual([], [u for u in notion.updates if "02:00" in u])

    def test_manual_edits_during_collection_survive_the_sync(self):
        page = {}
        notion = _DictNotion(existing=page)

        def collect(date_str):
            page["02:00"] = {"select": {"name": "Life Ops"}}
            page["Sleep Hours"] = {"number": 0}
            return notion_day.Contribution(
                hour_tags={2: ("Bio", notion_day.PRIORITY_BIO)},
                number_props={"Sleep Hours": 7.5},
            )

        notion_day.write_day_page(
            notion, "2026-06-14", [collect], ensure_page=_ensure, replace_blocks=_noop_blocks
        )
        self.assertEqual([], notion.updates)

    def test_failing_contributor_does_not_block_others(self):
        notion = _DictNotion()

        def boom(date_str):
            raise RuntimeError("kaboom")

        good = self._contrib(hour_tags={5: ("bio", notion_day.PRIORITY_BIO)})

        with self.assertRaisesRegex(ExceptionGroup, "contributor"):
            notion_day.write_day_page(
                notion, "2026-06-14", [boom, good],
                ensure_page=_ensure, replace_blocks=_noop_blocks,
            )

        select = next(u for u in notion.updates if "05:00" in u)
        self.assertEqual({"select": {"name": "bio"}}, select["05:00"])

    def test_missing_number_prop_does_not_sink_hour_tags(self):
        notion = _DictNotion()

        def flaky(page_id, properties):
            if "Sleep Hours" in properties:
                raise RuntimeError("Sleep Hours is not a property")
            notion.updates.append(properties)
            return {}

        notion.pages.update = flaky
        sleep = self._contrib(
            hour_tags={0: ("bio", notion_day.PRIORITY_BIO)},
            number_props={"Sleep Hours": 7.5},
        )

        notion_day.write_day_page(
            notion, "2026-06-14", [sleep],
            ensure_page=_ensure, replace_blocks=_noop_blocks,
        )

        self.assertTrue(any("00:00" in u for u in notion.updates))


if __name__ == "__main__":
    unittest.main()
