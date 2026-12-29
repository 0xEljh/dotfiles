from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

# Observed work takes precedence over inferred sleep.
PRIORITY_WORK = 20
PRIORITY_BIO = 10


@dataclass
class Contribution:
    # hour (0-23) -> (select value, priority)
    hour_tags: dict[int, tuple[str, int]] = field(default_factory=dict)
    number_props: dict[str, float] = field(default_factory=dict)
    blocks: list = field(default_factory=list)


def _hour_prop(hour: int) -> str:
    return f"{hour:02d}:00"


def merge_hour_tags(
    select_updates: dict,
    chosen: dict,
    hour_tags: dict,
    existing_props: dict,
) -> None:
    for hour, (value, priority) in hour_tags.items():
        prop_name = _hour_prop(hour)
        current = (existing_props.get(prop_name) or {}).get("select")
        if current and current.get("name"):
            continue  # respect a value already on the page (manual or prior run)
        prev = chosen.get(hour)
        if prev is not None and priority <= prev[1]:
            continue
        chosen[hour] = (value, priority)
        select_updates[prop_name] = {"select": {"name": value}}


def write_day_page(
    notion,
    date_str: str,
    contributors: list[Callable[[str], Contribution]],
    *,
    ensure_page: Callable[[object, str], str],
    replace_blocks: Callable[[object, str, list], None],
) -> str:
    page_id = ensure_page(notion, date_str)

    failures = []
    contributions = []
    for contribute in contributors:
        name = getattr(contribute, "__name__", repr(contribute))
        try:
            contributions.append(contribute(date_str))
        except Exception as exc:
            failures.append(exc)
            print(
                f"[day-page] contributor {name} failed for {date_str}: "
                f"{type(exc).__name__}: {exc}"
            )

    # Include manual edits made while collecting activity and sleep. A failed
    # read must abort before any property updates or table replacement.
    existing_props = notion.pages.retrieve(page_id=page_id)["properties"]
    select_updates: dict = {}
    chosen: dict = {}
    number_props: dict = {}
    blocks: list = []
    for contribution in contributions:
        merge_hour_tags(select_updates, chosen, contribution.hour_tags, existing_props)
        number_props.update(contribution.number_props)
        blocks.extend(contribution.blocks)

    if select_updates:
        notion.pages.update(page_id=page_id, properties=select_updates)
        print(f"[day-page] set {len(select_updates)} hourly tags: {sorted(select_updates)}")

    # Notion rejects the entire update if one property is missing from the database.
    for prop_name, value in number_props.items():
        # A recorded duration (including zero) may be a manual correction.
        if (existing_props.get(prop_name) or {}).get("number") is not None:
            continue
        try:
            notion.pages.update(page_id=page_id, properties={prop_name: {"number": value}})
            print(f"[day-page] set {prop_name} = {value}")
        except Exception as exc:
            print(
                f"[day-page] skipped {prop_name!r} (add a number property by that "
                f"name to the database): {str(exc)[:120]}"
            )

    # A day with no new activity must not erase the previous report.
    if blocks:
        replace_blocks(notion, page_id, blocks)

    if failures:
        raise ExceptionGroup(f"Day page contributor failures for {date_str}", failures)
    return page_id
