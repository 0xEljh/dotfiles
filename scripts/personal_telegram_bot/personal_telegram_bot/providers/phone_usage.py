from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from ..life_events import LifeEvent, LifeEventsDB

# After a long gap, idle time is likelier than continuous single-app use.
MAX_FOREGROUND_MINUTES = 60.0

EXCLUDED_PHONE_PACKAGES = {"com.android.systemui"}
EXCLUDED_PHONE_APP_NAMES = {"System UI", "Android System"}


def _is_excluded(event: LifeEvent) -> bool:
    package = (event.payload.get("package") or "").lower()
    if package in EXCLUDED_PHONE_PACKAGES or "launcher" in package:
        return True
    app = event.payload.get("app") or ""
    return app in EXCLUDED_PHONE_APP_NAMES or "launcher" in app.lower()


def phone_hours_for_date(
    db: LifeEventsDB, wake_date: date, tz: ZoneInfo
) -> dict[int, dict[str, float]]:
    """Return seconds of app use by local hour and app name."""
    day_start = datetime.combine(wake_date, time.min, tzinfo=tz)
    day_end = day_start + timedelta(days=1)
    # Margin (>= the session cap) so the app active at 00:00 and the event that
    # closes the day's final in-day session are both in the query window.
    margin = timedelta(minutes=MAX_FOREGROUND_MINUTES + 1)
    # Screen-off and launcher events end the previous app's session even though
    # they earn no usage time themselves.
    events = db.events_between(
        day_start - margin,
        day_end + margin,
        source="phone",
    )
    events = sorted(events, key=lambda e: e.observed_at)

    result: dict[int, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    cap = timedelta(minutes=MAX_FOREGROUND_MINUTES)
    for i, event in enumerate(events):
        app = event.payload.get("app")
        if not app or _is_excluded(event):
            continue
        start = event.observed_at.astimezone(tz)
        if i + 1 < len(events):
            end = min(events[i + 1].observed_at.astimezone(tz), start + cap)
        else:
            end = start.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)

        seg_start = max(start, day_start)
        seg_end = min(end, day_end)
        cursor = seg_start
        while cursor < seg_end:
            next_hour = cursor.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
            chunk_end = min(seg_end, next_hour)
            result[cursor.hour][app] += (chunk_end - cursor).total_seconds()
            cursor = chunk_end

    return {hour: dict(apps) for hour, apps in result.items()}
