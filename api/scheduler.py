import asyncio
import logging
import os
from typing import Any, Dict, List

import httpx

from api.agents.ingestion_agent import run_ingestion

logger = logging.getLogger(__name__)

NANGO_BASE_URL = "https://api.nango.dev"

# Tools that have real fetchers in the ingestion agent. Other providers are
# skipped during scheduled runs to avoid re-storing synthetic placeholder
# records every 30 minutes.
INGESTIBLE_TOOLS = {"notion", "trello"}


async def fetch_active_connections() -> List[Dict[str, Any]]:
    """Fetch all active Nango connections. Returns [] on any failure."""
    nango_secret = os.environ.get("NANGO_SECRET_KEY", "")
    if not nango_secret:
        logger.warning("[scheduler] NANGO_SECRET_KEY not set — skipping scheduled ingestion")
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


async def _ingest_one(user_id: str, tool: str, connection_id: str) -> bool:
    try:
        result = await run_ingestion(
            user_id=user_id,
            tool=tool,
            connection_id=connection_id,
        )
        logger.info(
            f"[scheduler] ingested tool={tool} user={user_id} "
            f"facts_stored={result.get('facts_stored', 0)} status={result.get('status')}"
        )
        return True
    except Exception as e:
        logger.error(f"[scheduler] ingestion failed for tool={tool} user={user_id}: {e}")
        return False


async def scheduled_ingestion() -> Dict[str, Any]:
    """Runs every 30 minutes: fetch all active Nango connections and trigger
    ingestion for each one. All failures are contained — the scheduler job
    itself never raises."""
    try:
        connections = await fetch_active_connections()
        logger.info(f"[scheduler] scheduled_ingestion tick | {len(connections)} connections found")

        jobs = []
        skipped = 0
        for conn in connections:
            provider = (conn.get("provider_config_key") or "").lower()
            connection_id = conn.get("connection_id") or conn.get("id") or ""
            end_user = conn.get("end_user") or {}
            user_id = end_user.get("id") or conn.get("end_user_id") or ""

            if not connection_id or not user_id:
                skipped += 1
                continue
            if provider not in INGESTIBLE_TOOLS:
                skipped += 1
                continue

            jobs.append(_ingest_one(user_id=user_id, tool=provider, connection_id=connection_id))

        if not jobs:
            logger.info(f"[scheduler] nothing to ingest (skipped={skipped})")
            return {"ingested": 0, "failed": 0, "skipped": skipped}

        results = await asyncio.gather(*jobs, return_exceptions=True)
        succeeded = sum(1 for r in results if r is True)
        failed = len(results) - succeeded

        logger.info(
            f"[scheduler] scheduled_ingestion done | ok={succeeded} failed={failed} skipped={skipped}"
        )
        return {"ingested": succeeded, "failed": failed, "skipped": skipped}
    except Exception as e:
        logger.error(f"[scheduler] scheduled_ingestion crashed: {e}")
        return {"ingested": 0, "failed": 0, "skipped": 0, "error": str(e)}
