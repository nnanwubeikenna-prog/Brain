import os

import httpx
from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class NangoSessionRequest(BaseModel):
    user_id: str
    integration_id: str


@router.post("/nango/session")
async def create_nango_session(request: NangoSessionRequest):
    try:
        nango_key = os.environ.get("NANGO_SECRET_KEY", "")
        if not nango_key:
            return {"error": "NANGO_SECRET_KEY not configured", "token": ""}

        payload: dict = {"end_user": {"id": request.user_id}}
        if request.integration_id:
            payload["allowed_integrations"] = [request.integration_id]

        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                "https://api.nango.dev/connect/sessions",
                headers={
                    "Authorization": f"Bearer {nango_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

        token = data.get("data", {}).get("token") or data.get("token", "")
        return {"token": token}
    except Exception as e:
        return {"error": str(e), "token": ""}
