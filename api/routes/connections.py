import logging
import os
from typing import List

import httpx
from fastapi import APIRouter

logger = logging.getLogger(__name__)

router = APIRouter()

NANGO_BASE_URL = "https://api.nango.dev"


@router.get("/connections/{user_id}")
async def get_connections(user_id: str):
    """Return the list of tool names connected for a given user_id."""
    nango_secret = os.environ.get("NANGO_SECRET_KEY", "")
    if not nango_secret:
        logger.warning("[connections] NANGO_SECRET_KEY not set")
        return {"connections": []}

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"{NANGO_BASE_URL}/connections",
                headers={"Authorization": f"Bearer {nango_secret}"},
            )
            if resp.status_code != 200:
                logger.warning(
                    f"[connections] Nango returned {resp.status_code}: {resp.text[:200]}"
                )
                return {"connections": []}

            data = resp.json()
            all_connections = data.get("connections", [])

            matched: List[str] = []
            for conn in all_connections:
                # Nango end-user connections carry end_user.id
                end_user = conn.get("end_user") or {}
                end_user_id = end_user.get("id") or conn.get("end_user_id") or ""
                if end_user_id == user_id:
                    provider = conn.get("provider_config_key", "")
                    if provider:
                        matched.append(provider)

            logger.info(
                f"[connections] user={user_id} found {len(matched)} connections: {matched}"
            )
            return {"connections": matched}

    except Exception as e:
        logger.error(f"[connections] Error fetching connections for {user_id}: {e}")
        return {"connections": []}
