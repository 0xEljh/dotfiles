from __future__ import annotations

from datetime import date


def day_page_url(
    secret: str | None, datasource_id: str | None, day: date
) -> str | None:
    # The bot's Bread integration cannot see these pages; use the Time-Accountant secret.
    if not secret or not datasource_id:
        return None
    try:
        from notion_client import Client

        notion = Client(auth=secret)
        pages = notion.data_sources.query(
            data_source_id=datasource_id,
            filter={"property": "Date", "date": {"equals": day.isoformat()}},
        ).get("results", [])
    except Exception:
        # Standdown can still send with a static link when Notion is unavailable.
        return None
    if not pages:
        return None
    return pages[0].get("url")
