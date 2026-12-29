# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "notion-client",
#     "python-dotenv",
# ]
# ///

import os
import sys
import json
import argparse
import fcntl
from datetime import UTC, datetime, timedelta, time, date
from collections import Counter, defaultdict
from pathlib import Path
from notion_client import Client
from dotenv import load_dotenv

from notion_day import Contribution, PRIORITY_BIO, PRIORITY_WORK, write_day_page

current_dir = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(current_dir, ".env"))

# Import shared module AFTER load_dotenv so TARGET_TZ/AW_DATA_DIR see env values.
from aw_common import AW_DATA_DIR, TARGET_TZ, botctl_summary  # noqa: E402
from aw_foreground import compute_hourly_stats, load_phone_intervals  # noqa: E402

NOTION_API_KEY = os.getenv("NOTION_TIME_ACCOUNTANT_SECRET")
NOTION_DATASOURCE_ID = os.getenv("NOTION_TIME_ACCOUNTING_DATASOURCE_ID")

FREEZE_HOURS = int(os.getenv("FREEZE_HOURS", "2"))

SLEEP_HOURS_PROPERTY = "Sleep Hours"  # number property — add it to the database once
BIO_HOUR_VALUE = "bio"  # hourly select option for sleep (Notion auto-creates it)

OLD_HEADINGS = ["Hour", "Active", "Dev Tools", "Planning", "Top Apps", "Top Sites"]
HEADINGS = ["Hour", "Active", "Dev", "Design", "Other active", "Top Apps", "Top Sites"]

# Thresholds in seconds.
DEEP_WORK_DEV_TOOLS_THRESHOLD = 30 * 60
DEEP_WORK_ACTIVE_TIME_THRESHOLD = 50 * 60
SHALLOW_WORK_PLANNING_THRESHOLD = 30 * 60


def load_aw_data_for_journal_day(journal_date: date) -> dict:
    midnight = datetime.combine(journal_date, time.min, TARGET_TZ)
    begin = midnight.astimezone(UTC)
    stop = min((midnight + timedelta(days=1)).astimezone(UTC), datetime.now(UTC))
    events = defaultdict(list)
    # Hosts can use another file date. Keep the part of a session on this day,
    # including sessions that started before midnight.
    for offset in (-2, -1, 0, 1):
        file_date = journal_date + timedelta(days=offset)
        for path in Path(AW_DATA_DIR).glob(f"aw_*_{file_date}.json"):
            for bucket, rows in json.loads(path.read_text()).items():
                for row in rows:
                    if not row.get("timestamp") or not row.get("duration"):
                        continue
                    start = datetime.fromisoformat(row["timestamp"]).astimezone(UTC)
                    end = min(stop, start + timedelta(seconds=row["duration"]))
                    start = max(begin, start)
                    if start < end:
                        events[bucket].append(
                            {
                                "timestamp": start.isoformat(),
                                "duration": (end - start).total_seconds(),
                                "data": row.get("data") or {},
                            }
                        )
    return dict(events)


def format_duration(seconds: float) -> str:
    if seconds <= 0:
        return "-"
    minutes = round(seconds / 60)
    if minutes == 0:
        return "<1m"
    elif minutes < 60:
        return f"{minutes}m"
    else:
        hours = minutes // 60
        mins = minutes % 60
        return f"{hours}h {mins}m" if mins else f"{hours}h"


def determine_hourly_select_value(hour_stats: dict) -> str | None:
    active_time = hour_stats.get("active_time", 0)

    if active_time < DEEP_WORK_ACTIVE_TIME_THRESHOLD:
        return None

    dev_tools_time = hour_stats.get("coding_tools_total", 0)
    planning_time = hour_stats.get("planning_total", 0)

    if dev_tools_time >= DEEP_WORK_DEV_TOOLS_THRESHOLD:
        return "Deep Work"

    if planning_time >= SHALLOW_WORK_PLANNING_THRESHOLD:
        return "Shallow Work"

    return None


def format_hour_label(hour: int) -> str:
    start = datetime(2000, 1, 1, hour)
    end = start + timedelta(hours=1)
    return (
        f"{start.strftime('%I%p').lstrip('0').lower()}-{end.strftime('%I%p').lstrip('0').lower()}"
    )


def make_cell(text: str) -> list:
    return [{"type": "text", "text": {"content": text}}]


def make_table_row(cells: list) -> dict:
    return {
        "object": "block",
        "type": "table_row",
        "table_row": {"cells": [make_cell(c) for c in cells]},
    }


def rounded_minutes(seconds, total):
    """Allocate the displayed total so independent rounding cannot create a 61st minute."""
    minutes = [int(value // 60) for value in seconds]
    order = sorted(range(len(seconds)), key=lambda i: seconds[i] % 60, reverse=True)
    for i in order[: total - sum(minutes)]:
        minutes[i] += 1
    return minutes


def format_tools(tools, minutes):
    if not minutes:
        return "<1m" if tools else "-"
    names, seconds = zip(*tools.most_common())
    parts = [
        f"{name}: {count}m"
        for name, count in zip(names, rounded_minutes(seconds, minutes))
        if count
    ]
    return f"[{minutes}m] " + ", ".join(parts[:3])


def activity_row(label, stats):
    active = stats["active_time"]
    dev, design = stats["coding_tools"], stats["planning_tools"]
    other = round(active - dev.total() - design.total(), 6)
    dev_m, design_m, other_m = rounded_minutes(
        [dev.total(), design.total(), max(0, other)], round(active / 60)
    )

    def top(counter):
        if not counter:
            return "-"
        names, seconds = zip(*counter.most_common(3))
        total = round(min(active, round(sum(seconds), 6)) / 60)
        minutes = rounded_minutes(seconds, total)
        return ", ".join(
            f"{name} ({format_duration(count * 60) if count else '<1m'})"
            for name, count in zip(names, minutes)
        )

    return make_table_row(
        [
            label,
            format_duration(active),
            format_tools(dev, dev_m),
            format_tools(design, design_m),
            format_duration(other_m * 60) if other_m else "<1m" if other > 0 else "-",
            top(stats["apps"]),
            top(stats["sites"]),
        ]
    )


def build_notion_blocks(hourly_stats: dict) -> list:
    rows = [make_table_row(HEADINGS)]
    totals = {field: Counter() for field in ("coding_tools", "planning_tools", "apps", "sites")}
    sources = set()
    for hour, stats in sorted(hourly_stats.items()):
        rows.append(activity_row(format_hour_label(hour), stats))
        sources.update(stats["sources"])
        for field, counts in totals.items():
            counts.update(stats[field])
    totals["active_time"] = sum(stats["active_time"] for stats in hourly_stats.values())
    rows.append(activity_row("TOTAL" if len(sources) == 2 else "TOTAL (partial)", totals))
    return [
        {
            "object": "block",
            "type": "table",
            "table": {
                "table_width": len(HEADINGS),
                "has_column_header": True,
                "has_row_header": False,
                "children": rows,
            },
        }
    ]


def find_or_create_time_accounting_page(notion: Client, date_str: str) -> str:
    pages = notion.data_sources.query(
        data_source_id=NOTION_DATASOURCE_ID,
        filter={"property": "Date", "date": {"equals": date_str}},
    ).get("results")

    if pages:
        page_id = pages[0]["id"]
        print(f"Found page: {page_id}")
        return page_id

    created_page = notion.pages.create(
        parent={"data_source_id": NOTION_DATASOURCE_ID},
        properties={
            # Key by the stable property ID "title" so renames of the title
            # column in Notion (currently named "") cannot break creation.
            "title": {"title": [{"text": {"content": date_str}}]},
            "Date": {"date": {"start": date_str}},
        },
    )
    page_id = created_page["id"]
    print(f"Created Time Accounting page for {date_str}: {page_id}")
    return page_id


def fetch_sleep_summary(date_str: str) -> dict | None:
    return botctl_summary("sleep-summary", date_str)


def build_activity_contribution(date_str: str) -> Contribution:
    journal_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    aw_data = load_aw_data_for_journal_day(journal_date)
    phone = load_phone_intervals(journal_date)
    hourly_stats = compute_hourly_stats(aw_data, phone)
    if not hourly_stats:
        print("No hourly stats computed")
        return Contribution()

    print(f"Computed stats for {len(hourly_stats)} hours: {sorted(hourly_stats.keys())}")
    hour_tags: dict[int, tuple[str, int]] = {}
    for hour, stats in hourly_stats.items():
        value = determine_hourly_select_value(stats)
        if value:
            hour_tags[hour] = (value, PRIORITY_WORK)
    return Contribution(hour_tags=hour_tags, blocks=build_notion_blocks(hourly_stats))


def build_sleep_contribution(date_str: str) -> Contribution:
    summary = fetch_sleep_summary(date_str)
    if not summary:
        return Contribution()
    hour_tags = {hour: (BIO_HOUR_VALUE, PRIORITY_BIO) for hour in summary.get("sleeping_hours", [])}
    number_props: dict[str, float] = {}
    sleep_record = summary.get("sleep")
    if sleep_record and sleep_record.get("duration_hours") is not None:
        number_props[SLEEP_HOURS_PROPERTY] = sleep_record["duration_hours"]
    return Contribution(hour_tags=hour_tags, number_props=number_props)


def _replace_aw_blocks(notion: Client, page_id: str, blocks: list) -> None:
    # Other journal tables can start with "Hour". Match the entire header and
    # keep the prior report intact until Notion has accepted the new one.
    prior = []
    children = notion.blocks.children.list(block_id=page_id)
    while True:
        for block in children["results"]:
            if block["type"] != "table":
                continue
            rows = notion.blocks.children.list(block_id=block["id"])["results"]
            if not rows:
                continue
            header = [
                "".join(part.get("text", {}).get("content", "") for part in cell)
                for cell in rows[0]["table_row"]["cells"]
            ]
            if header in (OLD_HEADINGS, HEADINGS):
                prior.append(block["id"])
        if not children.get("has_more"):
            break
        children = notion.blocks.children.list(
            block_id=page_id, start_cursor=children["next_cursor"]
        )
    notion.blocks.children.append(block_id=page_id, children=blocks)
    for block_id in prior:
        notion.blocks.delete(block_id=block_id)


def sync_date(journal_date: date, notion: Client) -> bool:
    date_str = journal_date.strftime("%Y-%m-%d")
    print(f"\n{'=' * 50}")
    print(f"Syncing day page for: {date_str} (tz: {TARGET_TZ})")

    try:
        # Serialize the timer and manual runs on the journal host, including page creation.
        state = Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state")
        state.mkdir(parents=True, exist_ok=True)
        with (state / "aw-notion-sync.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            write_day_page(
                notion,
                date_str,
                [build_activity_contribution, build_sleep_contribution],
                ensure_page=find_or_create_time_accounting_page,
                replace_blocks=_replace_aw_blocks,
            )
    except Exception as e:
        print(f"Notion Error: {e}")
        import traceback

        traceback.print_exc()
        return False

    print(f"Success: synced day page for {date_str}")
    return True


def determine_dates_to_sync(args) -> list[date]:
    now = datetime.now(TARGET_TZ)
    today = now.date()
    yesterday = today - timedelta(days=1)

    if args.date:
        try:
            target = datetime.strptime(args.date, "%Y-%m-%d").date()
            print(f"Manual backfill requested for: {target}")
            return [target]
        except ValueError:
            print(f"Error: Invalid date format '{args.date}'. Use YYYY-MM-DD.")
            sys.exit(1)

    if args.yesterday:
        print("Yesterday-only mode requested")
        return [yesterday]

    dates = [today]

    if now.hour < FREEZE_HOURS:
        print(f"Within freeze window ({now.hour}h < {FREEZE_HOURS}h), including yesterday")
        dates.append(yesterday)
    else:
        print(f"Past freeze window ({now.hour}h >= {FREEZE_HOURS}h), today only")

    return dates


def main():
    parser = argparse.ArgumentParser(
        description="Sync ActivityWatch data to Notion",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  uv run aw_notion_sync.py              # Sync today (+ yesterday if <2am)
  uv run aw_notion_sync.py --yesterday  # Sync yesterday only
  uv run aw_notion_sync.py --date 2025-12-04  # Backfill specific date
        """,
    )
    parser.add_argument(
        "--yesterday",
        "-y",
        action="store_true",
        help="Sync yesterday only (ignores freeze rule)",
    )
    parser.add_argument(
        "--date",
        "-d",
        type=str,
        metavar="YYYY-MM-DD",
        help="Sync a specific date (manual backfill)",
    )
    args = parser.parse_args()

    print("ActivityWatch -> Notion Sync")
    print(f"Journal timezone: {TARGET_TZ}")
    print(f"Current time: {datetime.now(TARGET_TZ).strftime('%Y-%m-%d %H:%M:%S %Z')}")

    dates_to_sync = determine_dates_to_sync(args)

    notion = Client(auth=NOTION_API_KEY)

    results = []
    for journal_date in dates_to_sync:
        success = sync_date(journal_date, notion)
        results.append((journal_date, success))

    print(f"\n{'=' * 50}")
    print("Sync complete:")
    for d, success in results:
        status = "✓" if success else "✗"
        print(f"  {status} {d}")
    if not all(success for _, success in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
