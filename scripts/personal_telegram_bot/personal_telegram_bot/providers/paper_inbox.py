from __future__ import annotations

LANDED_STATUS = "landed"

# Notion's select does_not_equal also includes new rows without a status.
PENDING_FILTER = {"property": "Status", "select": {"does_not_equal": LANDED_STATUS}}


def parse_title(page: dict) -> str:
    title_parts = page.get("properties", {}).get("Title", {}).get("title", [])
    return title_parts[0]["plain_text"] if title_parts else "Untitled"


def fetch_pending(notion_token: str, datasource_id: str) -> list[str]:
    from notion_client import Client

    notion = Client(auth=notion_token)
    results: list[dict] = []
    cursor = None
    while True:
        kwargs = {"data_source_id": datasource_id, "filter": PENDING_FILTER}
        if cursor:
            kwargs["start_cursor"] = cursor
        response = notion.data_sources.query(**kwargs)
        results.extend(response.get("results", []))
        if not response.get("has_more"):
            break
        cursor = response.get("next_cursor")

    return [parse_title(page) for page in results]
