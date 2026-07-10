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

            # Extract rich_text from any block type that has it
            rich = block_data.get("rich_text", [])
            chunk = " ".join(r.get("plain_text", "") for r in rich).strip()
            if chunk:
                text_parts.append(chunk)

            # Recurse into child blocks (one level)
            if block.get("has_children") and depth < 1:
                child_text = await _fetch_notion_blocks(
                    client, block["id"], connection_id, depth + 1
                )
                if child_text:
                    text_parts.append(child_text)

    except Exception as e:
        logger.warning(f"[nango] _fetch_notion_blocks error for {page_id}: {e}")

    return "\n".join(text_parts)


async def fetch_notion_pages(user_id: str, connection_id: str) -> List[Dict[str, Any]]:
    logger.info(f"[nango] fetch_notion_pages start | connection_id={connection_id!r}")

    if not connection_id:
        logger.error("[nango] fetch_notion_pages called with empty connection_id")
        raise RuntimeError("connection_id is empty — Nango connection was not established")

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            # ── 1. Search for all pages ────────────────────────────────────────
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

            data = search_resp.json()
            results = data.get("results", [])
            logger.info(f"[nango] Notion search returned {len(results)} pages")

            # ── 2. For each page: extract title + fetch block content ──────────
            pages: List[Dict[str, Any]] = []
            for page in results:
                page_id = page.get("id", "")
                title = _extract_notion_title(page) or "Untitled"

                # Fetch actual body text from blocks
                body_text = ""
                if page_id:
                    body_text = await _fetch_notion_blocks(client, page_id, connection_id)

                url = page.get("url", "")
                content = "\n".join(filter(None, [f"URL: {url}" if url else "", body_text]))
                if not content:
                    content = title

                pages.append({"title": title, "content": content})
                logger.info(
                    f"[nango] page '{title}' | {len(body_text)} chars of block text"
                )

        logger.info(f"[nango] fetch_notion_pages complete | {len(pages)} pages")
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


async def fetch_notion_databases(access_token: str) -> list:
    """Fetch all database entries from Notion directly using access token."""
    results = []
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                'https://api.notion.com/v1/search',
                headers={
                    'Authorization': f'Bearer {access_token}',
                    'Notion-Version': '2022-06-28',
                    'Content-Type': 'application/json'
                },
                json={'filter': {'value': 'database', 'property': 'object'}, 'page_size': 10}
            )
            databases = resp.json().get('results', [])
            for db in databases:
                db_id = db.get('id', '')
                if not db_id:
                    continue
                resp2 = await client.post(
                    f'https://api.notion.com/v1/databases/{db_id}/query',
                    headers={
                        'Authorization': f'Bearer {access_token}',
                        'Notion-Version': '2022-06-28',
                        'Content-Type': 'application/json'
                    },
                    json={'page_size': 20}
                )
                rows = resp2.json().get('results', [])
                for row in rows:
                    props = row.get('properties', {})
                    content_parts = []
                    for k, v in props.items():
                        vtype = v.get('type', '')
                        if vtype == 'title':
                            text = ''.join(x.get('plain_text', '') for x in v.get('title', []))
                            if text:
                                content_parts.append(f'{k}: {text}')
                        elif vtype == 'rich_text':
                            text = ''.join(x.get('plain_text', '') for x in v.get('rich_text', []))
                            if text:
                                content_parts.append(f'{k}: {text}')
                        elif vtype == 'select':
                            sel = v.get('select') or {}
                            if sel:
                                content_parts.append(f'{k}: {sel.get("name", "")}')
                        elif vtype == 'date':
                            date = v.get('date') or {}
                            if date:
                                content_parts.append(f'{k}: {date.get("start", "")}')
                    if content_parts:
                        results.append({'title': 'Database Entry', 'content': '\n'.join(content_parts)})
    except Exception as e:
        logger.error(f'[nango] fetch_notion_databases error: {e}')
    return results
