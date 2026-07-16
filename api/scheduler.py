"""Background jobs.

Ingestion is now event-driven via Nango webhooks (/api/nango/webhook) — the
old 30-minute Notion/Trello polling loop is gone. APScheduler is kept only
for maintenance jobs:

  - connection_maintenance (hourly): lists active Nango connections, which
    keeps OAuth tokens warm (Nango refreshes tokens on access) and logs
    connection health.
  - graph_maintenance (daily): removes orphaned Entity nodes (entities no
    longer mentioned by any Memory). Memory facts are NEVER deleted.

Also provides ingest_with_retry — exponential backoff ingestion used by the
webhook endpoint: attempts at 0 min, 2 min, 10 min, 30 min.
"""

import asyncio
import logging
import os
from typing import Any, Dict, List

import httpx

from api.agents.ingestion_agent import run_ingestion

logger = logging.getLogger(__name__)

NANGO_BASE_URL = "https://api.nango.dev"

# Tools that have real fetchers in the ingestion agent.
INGESTIBLE_TOOLS = {"notion", "trello"}

# Retry schedule (seconds before each attempt): 0 min, 2 min, 10 min, 30 min.
INGEST_RETRY_DELAYS = [0, 120, 600, 1800]


async def fetch_active_connections() -> List[Dict[str, Any]]:
    """Fetch all active Nango connections. Returns [] on any failure."""
    nango_secret = os.environ.get("NANGO_SECRET_KEY", "")
    if not nango_secret:
        logger.warning("[scheduler] NANGO_SECRET_KEY not set — cannot list connections")
        return []

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                f"{NANGO_BASE_URL}/connections",
                headers={"Authorization": f"Bearer {nango_secret}"},
            )
            if resp.status_code != 200:
                logger.warning(
                    f"[scheduler] Nango /connections returned {resp.status_code}: {resp.text[:200]}"
                )
                return []
            return resp.json().get("connections", [])
    except Exception as e:
        logger.error(f"[scheduler] Failed to fetch Nango connections: {e}")
        return []


async def ingest_with_retry(
    user_id: str,
    tool: str,
    connection_id: str,
    trigger: str = "webhook",
) -> Dict[str, Any]:
    """Run ingestion with exponential backoff: attempts at 0, 2, 10, 30 minutes.
    Never raises — the final failure is logged and returned."""
    last_error = ""
    total = len(INGEST_RETRY_DELAYS)
    for attempt, delay in enumerate(INGEST_RETRY_DELAYS, start=1):
        if delay:
            logger.info(
                f"[ingest-retry] waiting {delay}s before attempt {attempt}/{total} "
                f"(tool={tool} user={user_id} trigger={trigger})"
            )
            await asyncio.sleep(delay)
        try:
            result = await run_ingestion(
                user_id=user_id, tool=tool, connection_id=connection_id
            )
            logger.info(
                f"[ingest-retry] attempt {attempt}/{total} SUCCEEDED | tool={tool} "
                f"user={user_id} facts_stored={result.get('facts_stored', 0)}"
            )
            return {"status": "ok", "attempts": attempt, **result}
        except Exception as e:
            last_error = str(e)
            logger.error(
                f"[ingest-retry] attempt {attempt}/{total} FAILED | tool={tool} "
                f"user={user_id}: {last_error[:200]}"
            )

    logger.error(
        f"[ingest-retry] ALL {total} attempts exhausted | tool={tool} user={user_id}"
    )
    return {"status": "failed_after_retries", "attempts": total, "error": last_error}


async def connection_maintenance() -> Dict[str, Any]:
    """Hourly: list Nango connections (keeps token refresh warm) and log health."""
    try:
        connections = await fetch_active_connections()
        by_provider: Dict[str, int] = {}
        missing_user = 0
        for conn in connections:
            provider = (conn.get("provider_config_key") or "unknown").lower()
            by_provider[provider] = by_provider.get(provider, 0) + 1
            end_user = conn.get("end_user") or {}
            if not (end_user.get("id") or conn.get("end_user_id")):
                missing_user += 1
        logger.info(
            f"[maintenance] connections: {len(connections)} total {by_provider} "
            f"({missing_user} without end_user — webhook ingestion will skip these)"
        )
        return {"connections": len(connections), "by_provider": by_provider}
    except Exception as e:
        logger.error(f"[maintenance] connection_maintenance failed: {e}")
        return {"error": str(e)}


async def graph_maintenance() -> Dict[str, Any]:
    """Daily cleanup: delete orphaned Entity nodes (no MENTIONS pointing at
    them). Memory facts are NEVER deleted — temporal history is sacred."""
    try:
        from api.memory.engine import get_neo4j_driver

        driver = get_neo4j_driver()
        async with driver.session() as session:
            result = await session.run(
                """
                MATCH (e:Entity)
                WHERE NOT (e)<-[:MENTIONS]-()
                WITH e LIMIT 1000
                DETACH DELETE e
                RETURN count(*) AS removed
                """
            )
            record = await result.single()
            removed = record["removed"] if record else 0

            stats = await session.run(
                "MATCH (m:Memory) RETURN count(m) AS memories, "
                "sum(CASE WHEN m.is_current THEN 1 ELSE 0 END) AS current"
            )
            srec = await stats.single()

        logger.info(
            f"[maintenance] graph: removed {removed} orphan entities | "
            f"memories={srec['memories'] if srec else '?'} current={srec['current'] if srec else '?'}"
        )
        return {"orphan_entities_removed": removed}
    except Exception as e:
        logger.error(f"[maintenance] graph_maintenance failed: {e}")
        return {"error": str(e)}
