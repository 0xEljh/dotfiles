from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from ..life_events import LifeEventsDB

# Longer pairs are treated as tracking left running, not sleep.
MAX_PLAUSIBLE_SLEEP_HOURS = 16
# Automatic tracking also picks up naps and false starts.
MIN_PLAUSIBLE_SLEEP_HOURS = 3
SLEEPING_HOUR_MIN_MINUTES = 30.0


@dataclass(frozen=True)
class SleepSummary:
    start: datetime
    end: datetime

    @property
    def duration_seconds(self) -> float:
        return (self.end - self.start).total_seconds()


def duration_hm(seconds: float) -> str:
    hours, minutes = divmod(round(seconds / 60), 60)
    if hours and minutes:
        return f"{hours}h{minutes}m"
    if hours:
        return f"{hours}h"
    return f"{minutes}m"


def _pair_intervals(events) -> list[tuple[datetime, datetime]]:
    intervals: list[tuple[datetime, datetime]] = []
    pending_start: datetime | None = None
    for event in events:
        if event.event_type == "sleep_tracking_started":
            # Tracking can restart mid-sleep without a real awakening.
            if pending_start is None:
                pending_start = event.observed_at
        else:
            if pending_start is not None and event.observed_at > pending_start:
                intervals.append((pending_start, event.observed_at))
            pending_start = None
    return [
        (start, end)
        for start, end in intervals
        if timedelta(hours=MIN_PLAUSIBLE_SLEEP_HOURS)
        <= end - start
        <= timedelta(hours=MAX_PLAUSIBLE_SLEEP_HOURS)
    ]


def _completed_intervals(
    db: LifeEventsDB, start: datetime, end: datetime
) -> list[tuple[datetime, datetime]]:
    events = db.events_between(
        start,
        end,
        source="sleep_as_android",
        event_types=("sleep_tracking_started", "sleep_tracking_stopped"),
    )
    return _pair_intervals(events)


def sleep_for_date(db: LifeEventsDB, wake_date: date, tz: ZoneInfo) -> SleepSummary | None:
    window_start = datetime.combine(wake_date - timedelta(days=1), time.min, tzinfo=tz)
    window_end = datetime.combine(wake_date + timedelta(days=1), time.min, tzinfo=tz)
    candidates = [
        (start, end)
        for start, end in _completed_intervals(db, window_start, window_end)
        if end.astimezone(tz).date() == wake_date
    ]
    if not candidates:
        return None
    start, end = max(candidates, key=lambda interval: interval[1] - interval[0])
    return SleepSummary(start=start.astimezone(tz), end=end.astimezone(tz))


def last_night_sleep(db: LifeEventsDB, now: datetime) -> SleepSummary | None:
    return sleep_for_date(db, now.date(), now.tzinfo)


def sleeping_hours_for_date(
    db: LifeEventsDB, wake_date: date, tz: ZoneInfo
) -> list[int]:
    summary = sleep_for_date(db, wake_date, tz)
    if summary is None:
        return []
    hours = []
    for hour in range(24):
        hour_start = datetime.combine(wake_date, time(hour), tzinfo=tz)
        hour_end = hour_start + timedelta(hours=1)
        overlap = (
            min(summary.end, hour_end) - max(summary.start, hour_start)
        ).total_seconds()
        if overlap >= SLEEPING_HOUR_MIN_MINUTES * 60:
            hours.append(hour)
    return hours


def split_interval_by_day(
    start: datetime, end: datetime, tz: ZoneInfo
) -> list[tuple[date, float]]:
    parts: list[tuple[date, float]] = []
    cursor = start.astimezone(tz)
    end = end.astimezone(tz)
    while cursor < end:
        day = cursor.date()
        next_midnight = datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz)
        segment_end = min(end, next_midnight)
        parts.append((day, (segment_end - cursor).total_seconds()))
        cursor = segment_end
    return parts
