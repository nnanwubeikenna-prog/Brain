import logging
import os
from typing import Any, Dict, List

import httpx

logger = logging.getLogger(__name__)

NANGO_BASE_URL = "https://api.nango.dev"


def _nango_headers(provider_config_key: str, connection_id: str) -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {os.environ.get('NANGO_SECRET_KEY', '')}",
        "Provider-Config-Key": provider_config_key,
        "Connection-Id": connection_id,
        "Content-Type": "application/json",
    }


def _extract_notion_title(page: dict) -> str:
    """Pull the plain-text title out of any Notion page object."""
    props = page.get("properties", {})
    for key in ("title", "Name", "Title"):
        field = props.get(key, {})
        parts = field.get("title", [])
        if parts:
            return "".join(p.get("plain_text", "") for p in parts)
    return ""


def _extract_notion_properties(page: dict) -> str:
    """
    Extract all property values from a Notion database row into a readable string.
    Covers: title, rich_text, select, multi_select, date, number, checkbox, url, email, people.
    """
    props = page.get("properties", {})
    parts: List[str] = []

    for key, val in props.items():
        vtype = val.get("type", "")

        if vtype == "title":
            text = "".join(x.get("plain_text", "") for x in val.get("title", []))
            if text:
                parts.append(f"{key}: {text}")

        elif vtype == "rich_text":
            text = "".join(x.get("plain_text", "") for x in val.get("rich_text", []))
            if text:
                parts.append(f"{key}: {text}")

        elif vtype == "select":
            sel = val.get("select") or {}
            name = sel.get("name", "")
            if name:
                parts.append(f"{key}: {name}")

        elif vtype == "multi_select":
            items = val.get("multi_select") or []
            names = [x.get("name", "") for x in items if x.get("name")]
            if names:
                parts.append(f"{key}: {', '.join(names)}")

        elif vtype == "date":
            date = val.get("date") or {}
            start = date.get("start", "")
            if start:
                parts.append(f"{key}: {start}")

        elif vtype == "number":
            num = val.get("number")
            if num is not None:
                parts.append(f"{key}: {num}")

        elif vtype == "checkbox":
            cb = val.get("checkbox")
            if cb is not None:
                parts.append(f"{key}: {'Yes' if cb else 'No'}")

        elif vtype == "url":
            url = val.get("url") or ""
            if url:
                parts.append(f"{key}: {url}")

        elif vtype == "email":
            email = val.get("email") or ""
            if email:
                parts.append(f"{key}: {email}")

        elif vtype == "people":
            people = val.get("people") or []
            names = [p.get("name", "") for p in people if p.get("name")]
            if names:
                parts.append(f"{key}: {', '.join(names)}")

    return "\n".join(parts)


async def _fetch_notion_blocks(
    client: httpx.AsyncClient,
    page_id: str,
    connection_id: str,
    depth: int = 0,
) -> str:
    """
    Recursively fetch block children for a Notion page and return plain text.
    Capped at depth=1 (one level of nesting) to avoid runaway requests.
    """
    if depth > 1:
        return ""

    text_parts: List[str] = []
    try:
        resp = await client.get(
            f"{NANGO_BASE_URL}/proxy/v1/blocks/{page_id}/children",
            headers=_nango_headers("notion", connection_id),
            params={"page_size": 100},
        )
        if resp.status_code != 200:
            logger.warning(
                f"[nango] blocks fetch returned {resp.status_code} for page {page_id}: {resp.text[:200]}"
            )
            return ""

        data = resp.json()
        for block in data.get("results", []):
            block_type = block.get("type", "")
            block_data = block.get(block_type, {})

            rich = block_data.get("rich_text", [])
            chunk = " ".join(r.get("plain_text", "") for r in rich).strip()
            if chunk:
                text_parts.append(chunk)

            if block.get("has_children") and depth < 1:
                child_text = await _fetch_notion_blocks(
                    client, block["id"], connection_id, depth + 1
                )
                if child_text:
                    text_parts.append(child_text)

    except Exception as e:
        logger.warning(f"[nango] _fetch_notion_blocks error for {page_id}: {e}")

    return "\n".join(text_parts)


async def _fetch_notion_database_rows(
    client: httpx.AsyncClient,
    db_id: str,
    connection_id: str,
) -> List[dict]:
    """Query a Notion database via the Nango proxy and return all row objects."""
    try:
        resp = await client.post(
            f"{NANGO_BASE_URL}/proxy/v1/databases/{db_id}/query",
            headers=_nango_headers("notion", connection_id),
            json={"page_size": 50},
        )
        if resp.status_code != 200:
            logger.warning(
                f"[nango] database query returned {resp.status_code} for db {db_id}: {resp.text[:200]}"
            )
            return []
        return resp.json().get("results", [])
    except Exception as e:
        logger.warning(f"[nango] _fetch_notion_database_rows error for db {db_id}: {e}")
        return []


async def fetch_notion_pages(user_id: str, connection_id: str) -> List[Dict[str, Any]]:
    logger.info(f"[nango] fetch_notion_pages start | connection_id={connection_id!r}")

    if not connection_id:
        logger.error("[nango] fetch_notion_pages called with empty connection_id")
        raise RuntimeError("connection_id is empty — Nango connection was not established")

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            pages: List[Dict[str, Any]] = []

            # ── Search 1: pages ────────────────────────────────────────────────
            search_resp = await client.post(
                f"{NANGO_BASE_URL}/proxy/v1/search",
                headers=_nango_headers("notion", connection_id),
                json={
                    "filter": {"value": "page", "property": "object"},
                    "page_size": 20,
                },
            )

            if search_resp.status_code != 200:
                body = search_resp.text[:400]
                logger.error(
                    f"[nango] Notion search failed status={search_resp.status_code} body={body}"
                )
                raise RuntimeError(
                    f"Notion search returned HTTP {search_resp.status_code}: {body}"
                )

            page_results = search_resp.json().get("results", [])
            logger.info(f"[nango] Notion page search returned {len(page_results)} items")

            for page in page_results:
                page_id = page.get("id", "")
                title = _extract_notion_title(page) or "Untitled"
                parent_type = page.get("parent", {}).get("type", "")

                if parent_type == "database_id":
                    # Database row — extract structured properties instead of blocks
                    prop_text = _extract_notion_properties(page)
                    content = prop_text if prop_text else title
                    logger.info(
                        f"[nango] db-row '{title}' | {len(prop_text)} chars of properties"
                    )
                else:
                    # Regular page — fetch block content
                    body_text = ""
                    if page_id:
                        body_text = await _fetch_notion_blocks(client, page_id, connection_id)
                    url = page.get("url", "")
                    content = "\n".join(filter(None, [f"URL: {url}" if url else "", body_text]))
                    if not content:
                        content = title
                    logger.info(
                        f"[nango] page '{title}' | {len(body_text)} chars of block text"
                    )

                pages.append({"title": title, "content": content})

            # ── Search 2: databases — fetch each database's rows ────────────────
            db_resp = await client.post(
                f"{NANGO_BASE_URL}/proxy/v1/search",
                headers=_nango_headers("notion", connection_id),
                json={
                    "filter": {"value": "database", "property": "object"},
                    "page_size": 10,
                },
            )

            if db_resp.status_code == 200:
                db_results = db_resp.json().get("results", [])
                logger.info(f"[nango] Notion database search returned {len(db_results)} databases")

                for db in db_results:
                    db_id = db.get("id", "")
                    if not db_id:
                        continue
                    db_title = _extract_notion_title(db) or "Untitled Database"
                    rows = await _fetch_notion_database_rows(client, db_id, connection_id)
                    logger.info(f"[nango] database '{db_title}' | {len(rows)} rows")

                    for row in rows:
                        row_title = _extract_notion_title(row) or "Untitled Row"
                        prop_text = _extract_notion_properties(row)
                        if prop_text:
                            content = f"[{db_title}] {prop_text}"
                            pages.append({"title": row_title, "content": content})
            else:
                logger.warning(
                    f"[nango] Notion database search returned {db_resp.status_code}: {db_resp.text[:200]}"
                )

        logger.info(f"[nango] fetch_notion_pages complete | {len(pages)} total items")
        return pages

    except RuntimeError:
        raise
    except Exception as e:
        logger.error(f"[nango] fetch_notion_pages unexpected error: {e}")
        raise RuntimeError(f"Failed to fetch Notion pages: {str(e)}") from e


async def fetch_trello_cards(user_id: str, connection_id: str) -> List[Dict[str, Any]]:
    logger.info(f"[nango] fetch_trello_cards start | connection_id={connection_id!r}")

    if not connection_id:
        raise RuntimeError("connection_id is empty")

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                f"{NANGO_BASE_URL}/proxy/1/members/me/cards",
                headers=_nango_headers("trello", connection_id),
                params={"fields": "name,desc,url,labels,due,idList"},
            )

            if resp.status_code != 200:
                body = resp.text[:400]
                logger.error(
                    f"[nango] Trello cards failed status={resp.status_code} body={body}"
                )
                raise RuntimeError(f"Trello returned HTTP {resp.status_code}: {body}")

            cards = resp.json()

        result = [
            {
                "name": card.get("name", "Untitled"),
                "description": card.get("desc", ""),
            }
            for card in (cards if isinstance(cards, list) else [])
        ]
        logger.info(f"[nango] fetch_trello_cards complete | {len(result)} cards")
        return result

    except RuntimeError:
        raise
    except Exception as e:
        logger.error(f"[nango] fetch_trello_cards unexpected error: {e}")
        raise RuntimeError(f"Failed to fetch Trello cards: {str(e)}") from e
