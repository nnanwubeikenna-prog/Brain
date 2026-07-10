from fastapi import APIRouter, BackgroundTasks
from pydantic import BaseModel

from api.agents.ingestion_agent import run_ingestion

router = APIRouter()


class ConnectRequest(BaseModel):
    user_id: str
    tool: str
    connection_id: str


@router.post("/connect")
async def connect(request: ConnectRequest, background_tasks: BackgroundTasks):
    background_tasks.add_task(
        run_ingestion,
        user_id=request.user_id,
        tool=request.tool,
        connection_id=request.connection_id,
    )
    return {
        "status": "ingestion_queued",
        "message": f"Ingestion started in background for {request.tool}",
        "tool": request.tool,
    }
