"""Count disjoint foreground intervals for one local journal day."""

import json
import os
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlparse

import aw_common as aw

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
PHONE_DB = Path(
    os.getenv("LIFE_DB", "~/.local/state/personal-telegram-bot/life_events.sqlite3")
).expanduser()


def load_phone_intervals(day: date, path: Path = PHONE_DB) -> list:
    if not path.exists():
        print("Phone database missing; reporting desktop activity only.")
        return []
    midnight = datetime.combine(day, time.min, aw.TARGET_TZ)
    begin = midnight.astimezone(UTC)
    stop = min((midnight + DAY).astimezone(UTC), datetime.now(UTC))
    # The final-event estimate depends on the query window. Reconstruct the
    # same UTC days as Recap before clipping them to the journal timezone.
    cursor = datetime.combine(begin.date(), time.min, UTC)
    intervals = []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        while cursor < stop:
            for start, end, app in phone_day(db, cursor):
                start, end = max(start, begin), min(end, stop)
                if start < end:
                    intervals.append((start, end, app))
            cursor += DAY
    return intervals


def phone_day(db, begin):
    stop = begin + DAY
    margin = timedelta(minutes=61)
    lower, upper = begin - margin, stop + margin
    events = []
    # Use the index for a coarse range, then order offset-bearing stamps by instant.
    rows = db.execute(
        """SELECT observed_at, event_type, payload_json FROM life_events
           WHERE source = 'phone' AND observed_at >= ? AND observed_at < ?""",
        ((lower - DAY).isoformat(), (upper + DAY).isoformat()),
    )
    for stamp, kind, payload in rows:
        instant = datetime.fromisoformat(stamp).astimezone(UTC)
        if lower <= instant < upper:
            events.append((instant, kind, payload))
    events.sort(key=lambda event: event[0])

    for i, (start, kind, raw) in enumerate(events):
        if kind != "app_foreground":
            continue
        data = json.loads(raw or "{}")
        app = data.get("app") or ""
        name = aw.normalize_app_name(app)
        package = (data.get("package") or "").lower()
        if (
            not name
            or name in {"system ui", "android system"}
            or package == "com.android.systemui"
            or "launcher" in package
            or "launcher" in name
        ):
            continue
        # Screen-off and excluded apps still end the previous session.
        if i + 1 < len(events):
            end = min(events[i + 1][0], start + HOUR)
        else:
            end = start.replace(minute=0, second=0, microsecond=0) + HOUR
        start, end = max(start, begin), min(end, stop)
        if start < end:
            yield start, end, app


class Signal(NamedTuple):
    kind: str
    tool: str = ""
    app: str = ""
    family: str = ""
    site: str = ""


def browser_family(app):
    if app in {"firefox", "firefox developer edition", "zen", "zen browser", "librewolf"}:
        return "firefox"
    if app == "safari":
        return "safari"
    if app in {
        "chrome",
        "google chrome",
        "chromium",
        "brave",
        "brave browser",
        "brave-browser",
        "arc",
        "msedge",
        "microsoft edge",
        "vivaldi",
        "opera",
    }:
        return "chrome"
    return ""


def app_signal(raw, title="", *, phone=False):
    name = aw.normalize_app_name(raw)
    app = raw if phone else name
    if name in aw.AI_CHAT_APPS or (phone and name in aw.PHONE_PLANNING_APPS):
        return Signal("chat", aw.ai_chat_app_display_name(name), app)
    if name in aw.PLANNING_APPS:
        return Signal("plan", name.title(), app)
    if not phone and name in aw.TERMINAL_APPS:
        return Signal("dev", aw.detect_terminal_tool(title) or "Terminal", app)
    if name in aw.CODING_APPS or (phone and name in aw.PHONE_CODING_APPS):
        tool = "GitHub" if name == "github" else aw.coding_app_display_name(name)
        return Signal("dev", tool, app)
    family = "" if phone else browser_family(name)
    return Signal("browser" if family else "other", app=app, family=family)


def desktop_signal(bucket, data):
    if bucket.startswith("aw-watcher-afk_"):
        return Signal("awake") if data.get("status") == "not-afk" else None
    if bucket.startswith("aw-watcher-window_"):
        app = data.get("app") or ""
        if not app or aw.normalize_app_name(app) in aw.EXCLUDED_APPS:
            return None
        return app_signal(app, data.get("title") or "")
    if bucket.startswith("aw-watcher-web-"):
        family = bucket.split("_", 1)[0].removeprefix("aw-watcher-web-")
        url = data.get("url")
        if not isinstance(url, str) or not url.strip():
            return Signal("other", family=family)
        try:
            parsed = urlparse(url)
            _ = parsed.port  # Invalid ports raise only on access.
        except ValueError:
            return Signal("other", family=family)
        site = parsed.hostname or ""
        chat = aw.match_ai_chat_site(site)
        plan = aw.get_planning_site_name(url)
        dev = aw.get_browser_dev_tool_name(url, data.get("title") or "")
        kind = "chat" if chat else "plan" if plan else "dev" if dev else "other"
        return Signal(kind, chat or plan or dev or "", family=family, site=site)
    return None


def desktop_foreground(signals):
    if Signal("awake") not in signals:
        return
    for window in signals:
        if not window.app:
            continue
        if window.kind != "browser":
            yield window
            continue
        tabs = [s for s in signals if not s.app and s.family == window.family]
        # An unrelated tab is conflicting evidence, even if another tab is a known tool.
        for tab in tabs or [Signal("other")]:
            yield tab._replace(app=window.app)


def single(names, mixed):
    return next(iter(names)) if len(names) == 1 else mixed


def attribute(stats, signals, seconds):
    stats["active_time"] += seconds
    apps = {s.app for s in signals}
    sites = {s.site for s in signals if s.site}
    stats["apps"][single(apps, "Multiple apps")] += seconds
    if sites:
        stats["sites"][single(sites, "Multiple sites")] += seconds

    # Chat is a subset of Design. Conflicting categories stay in Other active.
    kinds = {s.kind for s in signals}
    if kinds == {"dev"}:
        name = single({s.tool for s in signals}, "Multiple tools")
        stats["coding_tools"][name] += seconds
    elif kinds <= {"chat", "plan"}:
        chats = {s.tool for s in signals if s.kind == "chat"}
        if chats:
            name = single(chats, "Multiple chats")
            stats["ai_chat_time"][name] += seconds
        else:
            name = single({s.tool for s in signals}, "Multiple tools")
        stats["planning_tools"][name] += seconds


def empty_stats():
    return dict(
        active_time=0,
        apps=Counter(),
        sites=Counter(),
        sources=set(),
        coding_tools=Counter(),
        planning_tools=Counter(),
        ai_chat_time=Counter(),
    )


def compute_hourly_stats(all_data: dict, phone_intervals=()) -> dict:
    """Sweep clipped inputs. Duplicate observations are reference-counted, not added."""
    changes = defaultdict(list)

    def add(start, end, host, signal):
        if not signal or not start or end <= start:
            return
        start = start.astimezone(UTC)
        end = end.astimezone(UTC)
        changes[start].append((host, signal, 1))
        changes[end].append((host, signal, -1))
        local = start.astimezone(aw.TARGET_TZ)
        boundary = local.replace(minute=0, second=0, microsecond=0).astimezone(UTC) + HOUR
        while boundary < end:
            changes[boundary]  # Split active spans even when nothing changes at the hour.
            boundary += HOUR

    for bucket, events in all_data.items():
        host = aw.extract_host_from_bucket(bucket)
        if host:
            for event in events:
                add(*aw.get_event_time_range(event), host, desktop_signal(bucket, event["data"]))
    for start, end, app in phone_intervals:
        add(start, end, None, app_signal(app, phone=True))

    hourly = defaultdict(empty_stats)
    hosts = defaultdict(Counter)
    phones = Counter()
    for start, end in pairwise(sorted(changes)):
        for host, signal, delta in changes[start]:
            state = phones if host is None else hosts[host]
            state[signal] += delta
            if not state[signal]:
                del state[signal]
        desktop = {s for state in hosts.values() for s in desktop_foreground(state)}
        if not desktop and not phones:
            continue
        stats = hourly[start.astimezone(aw.TARGET_TZ).hour]
        if desktop:
            stats["sources"].add("desktop")
        if phones:
            stats["sources"].add("phone")
        attribute(stats, desktop.union(phones), (end - start).total_seconds())

    if all_data and not any("desktop" in s["sources"] for s in hourly.values()):
        print("No desktop ActivityWatch events with matching non-AFK foreground windows.")
    for stats in hourly.values():
        stats["active_time"] = round(stats["active_time"], 6)
        stats["coding_tools_total"] = round(stats["coding_tools"].total(), 6)
        stats["planning_total"] = round(stats["planning_tools"].total(), 6)
        stats["top_apps"] = stats["apps"].most_common(5)
        stats["top_sites"] = stats["sites"].most_common(3)
    return dict(hourly)
