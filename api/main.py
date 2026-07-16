import logging
import os
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes.chat import router as chat_router
from api.routes.connect import router as connect_router
from api.routes.connections import router as connections_router
from api.routes.memory import router as memory_router
from api.routes.nango_session import router as nango_session_router
from api.routes.nango_webhook import router as nango_webhook_router
from api.routes.skills import router as skills_router

logger = logging.getLogger(__name__)

# Build the MCP ASGI sub-app at import time so both the mount and the
# lifespan (which must run its session manager) can reference it.
try:
    from api.mcp.server import mcp, get_mcp_app

    mcp_asgi = get_mcp_app()
except Exception as _mcp_err:
    logger.error(f"[mcp] failed to initialize MCP app: {_mcp_err}")
    mcp = None
    mcp_asgi = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── APScheduler: maintenance jobs only. Ingestion is event-driven via
    # Nango webhooks (/api/nango/webhook) — no more Notion/Trello polling. ────
    scheduler = None
    try:
        from apscheduler.schedulers.asyncio import AsyncIOScheduler
        from apscheduler.triggers.interval import IntervalTrigger

        from api.scheduler import connection_maintenance, graph_maintenance

        scheduler = AsyncIOScheduler()
        scheduler.add_job(
            connection_maintenance,
            IntervalTrigger(hours=1),
            id="connection_maintenance",
            coalesce=True,
            max_instances=1,
            misfire_grace_time=300,
        )
        scheduler.add_job(
            graph_maintenance,
            IntervalTrigger(hours=24),
            id="graph_maintenance",
            coalesce=True,
            max_instances=1,
            misfire_grace_time=3600,
        )
        scheduler.start()
        logger.info(
            "[scheduler] APScheduler started — maintenance only "
            "(connection health hourly, graph cleanup daily); ingestion is webhook-driven"
        )
    except Exception as e:
        logger.error(f"[scheduler] failed to start APScheduler: {e}")

    # ── MCP session manager: required for the streamable HTTP transport ───────
    try:
        if mcp is not None and mcp_asgi is not None:
            async with mcp.session_manager.run():
                logger.info("[mcp] session manager running — MCP available at /mcp")
                yield
        else:
            yield
    finally:
        if scheduler is not None:
            try:
                scheduler.shutdown(wait=False)
                logger.info("[scheduler] APScheduler shut down")
            except Exception as e:
                logger.warning(f"[scheduler] shutdown error: {e}")


app = FastAPI(
    title="Company Brain",
    description="Autonomous organizational memory OS — temporal knowledge graph with LLM proxy and MCP.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat_router, prefix="/api")
app.include_router(connect_router, prefix="/api")
app.include_router(connections_router, prefix="/api")
app.include_router(memory_router, prefix="/api")
app.include_router(nango_session_router, prefix="/api")
app.include_router(nango_webhook_router, prefix="/api")
app.include_router(skills_router, prefix="/api")

if mcp_asgi is not None:
    app.mount("/mcp", mcp_asgi)


@app.get("/api/health")
async def health():
    services: dict = {}

    neo4j_uri = os.environ.get("NEO4J_URI")
    if neo4j_uri:
        try:
            from api.memory.engine import get_neo4j_driver, ensure_constraints

            driver = get_neo4j_driver()
            async with driver.session() as session:
                await session.run("RETURN 1 AS ok")
            await ensure_constraints()
            services["neo4j"] = "connected"
        except Exception as e:
            services["neo4j"] = f"configured_but_unreachable: {str(e)[:80]}"
    else:
        services["neo4j"] = "not_configured"

    services["nango"] = (
        "configured" if os.environ.get("NANGO_SECRET_KEY") else "not_configured"
    )
    services["gemini"] = (
        "configured" if os.environ.get("GEMINI_API_KEY") else "not_configured"
    )

    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_key = os.environ.get("SUPABASE_KEY")
    if supabase_url and supabase_key:
        services["supabase"] = "configured"
    else:
        services["supabase"] = "not_configured"

    services["mcp"] = "mounted" if mcp_asgi is not None else "unavailable"
    services["scheduler"] = "maintenance_jobs"
    services["ingestion"] = "webhook_driven"

    try:
        from api.memory.engine import graphiti_service_health

        gh = await graphiti_service_health()
        services["graphiti_service"] = {
            "status": gh.get("status", "unknown"),
            "graphiti": gh.get("graphiti", "unknown"),
            "neo4j": gh.get("neo4j", "unknown"),
            "episodes": gh.get("episodes", {}),
        }
    except Exception as e:
        services["graphiti_service"] = f"unreachable: {str(e)[:120]}"

    return {"status": "ok", "services": services}


if __name__ == "__main__":
    uvicorn.run(
        "api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
    )
