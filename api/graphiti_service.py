"""Standalone Graphiti microservice.

Runs as an isolated FastAPI process (port 8008) so Graphiti's own event-loop
usage can never conflict with the main API's loop. The main app talks to this
service over HTTP via api/memory/engine.py.

Storage model (dual-write):
  1. Legacy temporal Memory node — atomic write, is_current versioning,
     entity MENTIONS links. Facts are NEVER deleted.
  2. Graphiti episode — queued as a background task (LLM entity/edge
     extraction is slow), bounded by a semaphore so bursts from many users
     cannot stampede the LLM API.

Retrieval is hybrid: Graphiti search (semantic similarity + BM25 + graph
traversal, cross-encoder reranked) merged with the native keyword +
entity-expansion path.
"""

import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from api.memory.engine import (
    get_neo4j_driver,
    ensure_constraints,
    native_store_memory,
    native_fetch_memory,
    native_fetch_all_memory,
    native_fetch_skills,
    native_semantic_search,
    native_fetch_entity_graph,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("graphiti_service")

GRAPHITI_LLM_MODEL = os.environ.get("GRAPHITI_LLM_MODEL", "gemini-2.0-flash")
MAX_CONCURRENT_EPISODES = int(os.environ.get("GRAPHITI_MAX_CONCURRENT_EPISODES", "3"))

app = FastAPI(title="Company Brain — Graphiti Service", version="1.0.0")

# ── Graphiti lazy singleton ───────────────────────────────────────────────────

_graphiti = None
_graphiti_error: Optional[str] = None
_graphiti_init_lock: Optional[asyncio.Lock] = None

# Per-user write locks: serialize store_memory per user so concurrent writes
# for the same user can never interleave dedup/versioning.
_user_locks: Dict[str, asyncio.Lock] = {}
_user_locks_guard: Optional[asyncio.Lock] = None

# Background episode bookkeeping
_episode_tasks: set = set()
_episode_stats = {"queued": 0, "completed": 0, "failed": 0}


def _get_init_lock() -> asyncio.Lock:
    global _graphiti_init_lock
    if _graphiti_init_lock is None:
        _graphiti_init_lock = asyncio.Lock()
    return _graphiti_init_lock


async def _get_user_lock(user_id: str) -> asyncio.Lock:
    global _user_locks_guard
    if _user_locks_guard is None:
        _user_locks_guard = asyncio.Lock()
    async with _user_locks_guard:
        lock = _user_locks.get(user_id)
        if lock is None:
            lock = asyncio.Lock()
            _user_locks[user_id] = lock
            # Bounded growth: drop unlocked entries if the map gets large.
            if len(_user_locks) > 2000:
                for uid in [u for u, l in _user_locks.items() if not l.locked()][:1000]:
                    _user_locks.pop(uid, None)
        return lock


async def get_graphiti():
    """Initialize Graphiti once (lazily). Raises on failure; the error is
    cached for /health but re-attempted on next call."""
    global _graphiti, _graphiti_error
    if _graphiti is not None:
        return _graphiti
    async with _get_init_lock():
        if _graphiti is not None:
            return _graphiti
        try:
            from graphiti_core import Graphiti
            from graphiti_core.llm_client.gemini_client import GeminiClient, LLMConfig
            from graphiti_core.embedder.gemini import GeminiEmbedder, GeminiEmbedderConfig
            from graphiti_core.cross_encoder.gemini_reranker_client import (
                GeminiRerankerClient,
            )

            uri = os.environ.get("NEO4J_URI", "")
            user = os.environ.get("NEO4J_USERNAME", "neo4j")
            password = os.environ.get("NEO4J_PASSWORD", "")
            api_key = os.environ.get("GEMINI_API_KEY", "")
            if not uri or not password:
                raise RuntimeError("NEO4J_URI / NEO4J_PASSWORD not configured")
            if not api_key:
                raise RuntimeError("GEMINI_API_KEY not configured — Graphiti needs an LLM")

            graphiti = Graphiti(
                uri,
                user,
                password,
                llm_client=GeminiClient(
                    config=LLMConfig(api_key=api_key, model=GRAPHITI_LLM_MODEL)
                ),
                embedder=GeminiEmbedder(
                    config=GeminiEmbedderConfig(api_key=api_key)
                ),
                cross_encoder=GeminiRerankerClient(
                    config=LLMConfig(api_key=api_key)
                ),
            )
            await graphiti.build_indices_and_constraints()
            await ensure_constraints()
            _graphiti = graphiti
            _graphiti_error = None
            logger.info("[graphiti] initialized — indices and constraints built")
            return graphiti
        except Exception as e:
            _graphiti_error = f"{type(e).__name__}: {str(e)[:300]}"
            logger.error(f"[graphiti] init failed: {_graphiti_error}")
            raise


_episode_semaphore: Optional[asyncio.Semaphore] = None


def _get_episode_semaphore() -> asyncio.Semaphore:
    global _episode_semaphore
    if _episode_semaphore is None:
        _episode_semaphore = asyncio.Semaphore(MAX_CONCURRENT_EPISODES)
    return _episode_semaphore


async def _add_episode_background(content: str, source: str, user_id: str) -> None:
    """Feed a stored fact into Graphiti as an episode (entity + relationship
    extraction, embeddings, temporal edges). Bounded concurrency; failures are
    logged and counted, never raised."""
    try:
        async with _get_episode_semaphore():
            graphiti = await get_graphiti()
            from graphiti_core.nodes import EpisodeType

            await graphiti.add_episode(
                name=f"{source} fact",
                episode_body=content[:4000],
                source_description=f"{source} via Company Brain",
                reference_time=datetime.now(timezone.utc),
                source=EpisodeType.text,
                group_id=user_id,
            )
        _episode_stats["completed"] += 1
    except Exception as e:
        _episode_stats["failed"] += 1
        logger.error(
            f"[graphiti] add_episode failed (user={user_id} source={source}): "
            f"{type(e).__name__}: {str(e)[:200]}"
        )


def _queue_episode(content: str, source: str, user_id: str) -> None:
    task = asyncio.create_task(_add_episode_background(content, source, user_id))
    _episode_tasks.add(task)
    task.add_done_callback(_episode_tasks.discard)
    _episode_stats["queued"] += 1


# ── Request models ────────────────────────────────────────────────────────────


class StoreRequest(BaseModel):
    content: str
    source: str
    user_id: str
    is_skill: bool = False


# ── Endpoints (same function signatures as the engine) ───────────────────────


@app.post("/store_memory")
async def store_memory_endpoint(req: StoreRequest) -> Dict[str, Any]:
    try:
        lock = await _get_user_lock(req.user_id)
        async with lock:
            result = await native_store_memory(
                content=req.content,
                source=req.source,
                user_id=req.user_id,
                is_skill=req.is_skill,
            )
        _queue_episode(req.content, req.source, req.user_id)
        result["graphiti_episode_queued"] = True
        return result
    except Exception as e:
        logger.error(f"[service] store_memory failed: {e}")
        raise HTTPException(status_code=500, detail=f"store_memory failed: {str(e)[:300]}")


@app.get("/fetch_memory")
async def fetch_memory_endpoint(
    query: str = Query(...),
    user_id: str = Query(...),
    limit: int = Query(5, ge=1, le=50),
) -> Dict[str, Any]:
    """Hybrid retrieval: Graphiti (semantic + BM25 + graph traversal, reranked)
    merged with native keyword + entity-expansion results."""
    graphiti_facts = []
    graphiti_used = False
    try:
        graphiti = await get_graphiti()
        edges = await asyncio.wait_for(
            graphiti.search(query, group_ids=[user_id], num_results=limit),
            timeout=20.0,
        )
        graphiti_facts = [e.fact for e in edges if getattr(e, "fact", None)]
        graphiti_used = True
    except Exception as e:
        logger.warning(f"[service] graphiti search unavailable: {type(e).__name__}: {str(e)[:150]}")

    try:
        native_facts = await native_fetch_memory(query, user_id, limit)
    except Exception as e:
        if not graphiti_facts:
            raise HTTPException(status_code=500, detail=f"fetch_memory failed: {str(e)[:300]}")
        native_facts = []

    seen = set()
    merged = []
    for fact in graphiti_facts + native_facts:
        key = fact.strip().lower()
        if key and key not in seen:
            seen.add(key)
            merged.append(fact)
        if len(merged) >= limit * 2:
            break

    return {"results": merged, "graphiti_used": graphiti_used}


@app.get("/fetch_all_memory")
async def fetch_all_memory_endpoint(user_id: str = Query(...)) -> Dict[str, Any]:
    try:
        return {"memories": await native_fetch_all_memory(user_id)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"fetch_all_memory failed: {str(e)[:300]}")


@app.get("/fetch_skills")
async def fetch_skills_endpoint(user_id: str = Query(...)) -> Dict[str, Any]:
    try:
        return {"skills": await native_fetch_skills(user_id)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"fetch_skills failed: {str(e)[:300]}")


@app.get("/semantic_search")
async def semantic_search_endpoint(
    query: str = Query(...),
    user_id: str = Query(...),
    limit: int = Query(5, ge=1, le=50),
) -> Dict[str, Any]:
    """Hybrid semantic search: Graphiti hybrid search merged with the native
    embedding-similarity path."""
    graphiti_facts = []
    graphiti_used = False
    try:
        graphiti = await get_graphiti()
        edges = await asyncio.wait_for(
            graphiti.search(query, group_ids=[user_id], num_results=limit),
            timeout=20.0,
        )
        graphiti_facts = [e.fact for e in edges if getattr(e, "fact", None)]
        graphiti_used = True
    except Exception as e:
        logger.warning(f"[service] graphiti search unavailable: {type(e).__name__}: {str(e)[:150]}")

    try:
        native_facts = await native_semantic_search(query, user_id, limit)
    except Exception as e:
        if not graphiti_facts:
            raise HTTPException(status_code=500, detail=f"semantic_search failed: {str(e)[:300]}")
        native_facts = []

    seen = set()
    merged = []
    for fact in graphiti_facts + native_facts:
        key = fact.strip().lower()
        if key and key not in seen:
            seen.add(key)
            merged.append(fact)
        if len(merged) >= limit * 2:
            break

    return {"results": merged, "graphiti_used": graphiti_used}


@app.get("/graph")
async def graph_endpoint(
    user_id: str = Query(...),
    limit: int = Query(50, ge=1, le=200),
) -> Dict[str, Any]:
    try:
        return await native_fetch_entity_graph(user_id, limit)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"graph failed: {str(e)[:300]}")


@app.get("/health")
async def health_endpoint() -> Dict[str, Any]:
    neo4j_status = "unknown"
    try:
        driver = get_neo4j_driver()
        async with driver.session() as session:
            await session.run("RETURN 1")
        neo4j_status = "connected"
    except Exception as e:
        neo4j_status = f"unreachable: {str(e)[:120]}"

    graphiti_status = "initialized" if _graphiti is not None else "not_initialized"
    if _graphiti is None and _graphiti_error:
        graphiti_status = f"init_error: {_graphiti_error[:150]}"

    return {
        "status": "ok",
        "neo4j": neo4j_status,
        "graphiti": graphiti_status,
        "episodes": dict(_episode_stats),
        "pending_episode_tasks": len(_episode_tasks),
    }
