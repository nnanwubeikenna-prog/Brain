"""Nango webhook endpoint — event-driven ingestion.

Nango sends webhooks when a connection is created (auth) and when synced data
changes (sync). Instead of polling Notion/Trello every 30 minutes, this
endpoint triggers ingestion the moment data changes.

Security: every request must carry a valid X-Nango-Signature header —
SHA-256 hash of (nango secret key + raw request body), compared in constant
time. Unsigned or badly-signed requests get 401.

Reliability: ingestion runs detached from the HTTP request with exponential
backoff retries at 0, 2, 10 and 30 minutes (see scheduler.ingest_with_retry).
"""

import asyncio
import hashlib
import hmac
import json
import logging
import os
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from api.scheduler import INGESTIBLE_TOOLS, ingest_with_retry

logger = logging.getLogger(__name__)

router = APIRouter()

# Keep strong references so retry chains (up to ~42 min) are never GC'd.
_ingestion_tasks: set = set()


def _verify_signature(secret: str, raw_body: bytes, signature: str) -> bool:
    """Nango signs webhooks with SHA-256(secret_key + body). Constant-time compare."""
    if not signature:
        return False
    expected = hashlib.sha256(secret.encode() + raw_body).hexdigest()
    return hmac.compare_digest(expected.lower(), signature.strip().lower())


def _launch_ingestion(user_id: str, tool: str, connection_id: str, trigger: str) -> None:
    task = asyncio.create_task(
        ingest_with_retry(
            user_id=user_id, tool=tool, connection_id=connection_id, trigger=trigger
        )
    )
    _ingestion_tasks.add(task)
    task.add_done_callback(_ingestion_tasks.discard)


@router.post("/nango/webhook")
async def nango_webhook(request: Request) -> Dict[str, Any]:
    try:
        secret = os.environ.get("NANGO_SECRET_KEY", "")
        if not secret:
            raise HTTPException(status_code=503, detail="NANGO_SECRET_KEY not configured")

        raw_body = await request.body()
        signature = request.headers.get("X-Nango-Signature", "")
        if not _verify_signature(secret, raw_body, signature):
            logger.warning("[webhook] rejected request with missing/invalid signature")
            raise HTTPException(status_code=401, detail="Invalid webhook signature")

        try:
            payload = json.loads(raw_body)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid JSON body")

        event_type = (payload.get("type") or "").lower()
        provider = (
            payload.get("providerConfigKey") or payload.get("provider_config_key") or ""
        ).lower()
        connection_id = (
            payload.get("connectionId") or payload.get("connection_id") or ""
        )
        end_user = payload.get("endUser") or payload.get("end_user") or {}
        user_id = (
            end_user.get("endUserId")
            or end_user.get("end_user_id")
            or end_user.get("id")
            or payload.get("endUserId")
            or ""
        )

        # Events that mean "data is available / changed":
        #   type=auth, operation=creation, success  → new connection: initial ingest
        #   type=sync, success                      → synced data changed: re-ingest
        operation = (payload.get("operation") or "").lower()
        success = payload.get("success", True)
        should_ingest = success and (
            (event_type == "auth" and operation in ("", "creation", "override"))
            or event_type == "sync"
        )

        if not should_ingest:
            logger.info(f"[webhook] ignored event type={event_type} operation={operation}")
            return {"status": "ignored", "type": event_type, "operation": operation}

        if provider not in INGESTIBLE_TOOLS:
            logger.info(f"[webhook] no ingester for provider={provider!r} — skipped")
            return {"status": "skipped", "reason": f"no ingester for {provider}"}

        if not connection_id or not user_id:
            logger.warning(
                f"[webhook] cannot ingest — connection_id={connection_id!r} "
                f"user_id={user_id!r} (connection has no end user attached)"
            )
            return {"status": "skipped", "reason": "missing connection_id or end user"}

        _launch_ingestion(user_id, provider, connection_id, trigger=f"webhook:{event_type}")
        logger.info(
            f"[webhook] ingestion triggered | provider={provider} user={user_id} "
            f"event={event_type}"
        )
        return {
            "status": "ingestion_triggered",
            "provider": provider,
            "user_id": user_id,
            "type": event_type,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[webhook] handler crashed: {e}")
        raise HTTPException(status_code=500, detail=f"webhook error: {str(e)[:200]}")
