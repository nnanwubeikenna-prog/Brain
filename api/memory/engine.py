import asyncio
import logging
import os
import re
import uuid
import math
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

import httpx
from neo4j import AsyncGraphDatabase

logger = logging.getLogger(__name__)

_driver = None

# Sized for 300+ concurrent users: connection pool limit is configurable via
# environment so production can tune it without a code change.
MAX_CONNECTION_POOL_SIZE = int(os.environ.get("MAX_CONNECTION_POOL_SIZE", "100"))

# The Graphiti microservice (separate process — avoids event-loop conflicts).
GRAPHITI_SERVICE_URL = os.environ.get("GRAPHITI_SERVICE_URL", "http://127.0.0.1:8008")


def get_neo4j_driver():
    global _driver
    if _driver is None:
        uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
        user = os.environ.get("NEO4J_USERNAME", "neo4j")
        password = os.environ.get("NEO4J_PASSWORD", "password")
        _driver = AsyncGraphDatabase.driver(
            uri,
            auth=(user, password),
            max_connection_pool_size=MAX_CONNECTION_POOL_SIZE,
        )
    return _driver


async def ensure_constraints():
    try:
        driver = get_neo4j_driver()
        async with driver.session() as session:
            await session.run(
                "CREATE CONSTRAINT memory_id IF NOT EXISTS FOR (m:Memory) REQUIRE m.id IS UNIQUE"
            )
            await session.run(
                "CREATE INDEX entity_lookup IF NOT EXISTS FOR (e:Entity) ON (e.name_norm, e.user_id)"
            )
    except Exception as e:
        pass


# ── Entity / relationship extraction ──────────────────────────────────────────
# Every stored fact is linked to the named entities it mentions via
# (Memory)-[:MENTIONS]->(Entity). Facts about the same entity (e.g. two facts
# about "Zenith Tech") are therefore connected through the shared Entity node,
# turning isolated facts into a real knowledge graph.

_ENTITY_STOPWORDS = {
    "the", "this", "that", "these", "those", "a", "an", "it", "its",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december",
    "today", "tomorrow", "yesterday", "status", "owner", "title", "url",
    "date", "priority", "name", "notes", "none", "yes", "no", "new", "done",
    "in progress", "to do", "high", "medium", "low", "user", "team", "company",
}


def _heuristic_entities(text: str) -> List[str]:
    """Fallback extraction: capitalized word sequences, minus obvious noise."""
    candidates = re.findall(r"\b[A-Z][A-Za-z0-9&'.-]*(?:\s+[A-Z][A-Za-z0-9&'.-]*)*", text)
    seen = set()
    entities: List[str] = []
    for cand in candidates:
        cand = cand.strip(" .,:;'-")
        if len(cand) < 3 or len(cand) > 60:
            continue
        norm = cand.lower()
        if norm in _ENTITY_STOPWORDS or norm in seen:
            continue
        seen.add(norm)
        entities.append(cand)
        if len(entities) >= 8:
            break
    return entities


async def _extract_entities(content: str) -> List[str]:
    """Extract named entities from a fact. Gemini primary (short timeout),
    heuristic fallback. Never raises."""
    gemini_key = os.environ.get("GEMINI_API_KEY", "")
    if gemini_key and len(content) > 20:
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
            from langchain_core.messages import HumanMessage

            gemini = ChatGoogleGenerativeAI(
                model="gemini-2.0-flash",
                google_api_key=gemini_key,
            )
            prompt = (
                "Extract the named entities (companies, people, products, projects, "
                "teams) mentioned in this text. Return ONLY a comma-separated list "
                "of entity names, or exactly NONE if there are none.\n\n"
                f"Text: {content[:1500]}"
            )
            response = await asyncio.wait_for(
                gemini.ainvoke([HumanMessage(content=prompt)]),
                timeout=6.0,
            )
            text = (response.content or "").strip()
            if text and not text.upper().startswith("NONE"):
                names = [n.strip(" .\n\t-*\"'") for n in text.split(",")]
                names = [n for n in names if 2 < len(n) <= 80][:10]
                if names:
                    return names
        except Exception as e:
            logger.warning(
                f"[entities] Gemini extraction failed ({type(e).__name__}) — using heuristic"
            )
    return _heuristic_entities(content)


async def link_entities(memory_id: str, user_id: str, content: str, timestamp: str) -> int:
    """Extract entities from a fact and connect the Memory node to shared
    Entity nodes. Best-effort: failures are logged, never raised, and never
    block fact storage."""
    try:
        entities = await _extract_entities(content)
        if not entities:
            return 0

        payload = [{"name": e, "norm": e.lower()} for e in entities]
        driver = get_neo4j_driver()
        async with driver.session() as session:
            await session.run(
                """
                MATCH (m:Memory {id: $memory_id})
                UNWIND $entities AS ent
                MERGE (e:Entity {name_norm: ent.norm, user_id: $user_id})
                ON CREATE SET e.name = ent.name, e.first_seen = $timestamp
                SET e.last_seen = $timestamp
                MERGE (m)-[:MENTIONS]->(e)
                """,
                memory_id=memory_id,
                entities=payload,
                user_id=user_id,
                timestamp=timestamp,
            )
        return len(entities)
    except Exception as e:
        logger.warning(f"[entities] linking failed for memory {memory_id}: {e}")
        return 0


async def native_store_memory(
    content: str,
    source: str,
    user_id: str,
    is_skill: bool = False,
) -> Dict[str, Any]:
    try:
        driver = get_neo4j_driver()
        timestamp = datetime.now(timezone.utc).isoformat()
        new_id = str(uuid.uuid4())
        snippet = content[:80].lower()

        async with driver.session() as session:
            # Single atomic statement: optionally retire the old matching memory,
            # then unconditionally create the new one — eliminates the race window
            # that existed between the old two-query check-then-create pattern.
            await session.run(
                """
                OPTIONAL MATCH (old:Memory)
                WHERE old.user_id = $user_id
                  AND old.is_current = true
                  AND old.source = $source
                  AND (
                      toLower(old.content) CONTAINS $snippet
                      OR $snippet CONTAINS toLower(substring(old.content, 0, 80))
                  )
                WITH old LIMIT 1
                FOREACH (o IN CASE WHEN old IS NOT NULL THEN [old] ELSE [] END |
                  SET o.is_current = false
                )
                CREATE (m:Memory {
                    id: $id,
                    content: $content,
                    source: $source,
                    user_id: $user_id,
                    timestamp: $timestamp,
                    is_current: true,
                    is_skill: $is_skill
                })
                """,
                user_id=user_id,
                source=source,
                snippet=snippet,
                id=new_id,
                content=content,
                timestamp=timestamp,
                is_skill=is_skill,
            )

        # Relationship extraction: connect this fact to the entities it
        # mentions so related facts share Entity nodes in the graph.
        entities_linked = await link_entities(new_id, user_id, content, timestamp)

        return {
            "id": new_id,
            "content": content,
            "source": source,
            "stored": True,
            "entities_linked": entities_linked,
        }
    except Exception as e:
        raise RuntimeError(f"Failed to store memory: {str(e)}") from e


async def native_fetch_memory(query: str, user_id: str, limit: int = 5) -> List[str]:
    try:
        driver = get_neo4j_driver()
        words = [w.lower() for w in query.split() if len(w) > 3]

        async with driver.session() as session:
            if words:
                result = await session.run(
                    """
                    MATCH (m:Memory)
                    WHERE m.user_id = $user_id AND m.is_current = true
                    WITH m,
                         reduce(score = 0, word IN $words |
                             score + CASE WHEN toLower(m.content) CONTAINS word THEN 1 ELSE 0 END
                         ) AS relevance
                    WHERE relevance > 0
                    RETURN m.content AS content, relevance
                    ORDER BY relevance DESC, m.timestamp DESC
                    LIMIT $limit
                    """,
                    user_id=user_id,
                    words=words,
                    limit=limit,
                )
                records = await result.data()
            else:
                records = []

            if not records:
                result = await session.run(
                    """
                    MATCH (m:Memory)
                    WHERE m.user_id = $user_id AND m.is_current = true
                    RETURN m.content AS content
                    ORDER BY m.timestamp DESC
                    LIMIT $limit
                    """,
                    user_id=user_id,
                    limit=limit,
                )
                records = await result.data()

            contents = [r["content"] for r in records]

            # Graph expansion: pull in facts connected to the matched facts
            # through shared Entity nodes (e.g. other facts about the same
            # company/person), so related knowledge travels together.
            if contents and words:
                try:
                    rel_result = await session.run(
                        """
                        MATCH (m:Memory)-[:MENTIONS]->(e:Entity)<-[:MENTIONS]-(rel:Memory)
                        WHERE m.user_id = $user_id
                          AND rel.user_id = $user_id
                          AND rel.is_current = true
                          AND m.content IN $matched
                          AND NOT rel.content IN $matched
                        RETURN DISTINCT rel.content AS content
                        ORDER BY content
                        LIMIT 3
                        """,
                        user_id=user_id,
                        matched=contents,
                    )
                    rel_records = await rel_result.data()
                    contents.extend(r["content"] for r in rel_records)
                except Exception as rel_err:
                    logger.warning(f"[fetch_memory] related expansion failed: {rel_err}")

        return contents
    except Exception as e:
        raise RuntimeError(f"Failed to fetch memory: {str(e)}") from e


async def native_fetch_all_memory(user_id: str) -> Dict[str, List[Dict]]:
    try:
        driver = get_neo4j_driver()
        async with driver.session() as session:
            result = await session.run(
                """
                MATCH (m:Memory)
                WHERE m.user_id = $user_id
                RETURN m.content AS content,
                       m.source AS source,
                       m.timestamp AS timestamp,
                       m.is_current AS is_current,
                       m.is_skill AS is_skill
                ORDER BY m.source, m.timestamp DESC
                """,
                user_id=user_id,
            )
            records = await result.data()

        grouped: Dict[str, List[Dict]] = {}
        for r in records:
            src = r.get("source") or "unknown"
            if src not in grouped:
                grouped[src] = []
            grouped[src].append(
                {
                    "content": r["content"],
                    "timestamp": r["timestamp"],
                    "is_current": r["is_current"],
                    "is_skill": r["is_skill"],
                }
            )

        return grouped
    except Exception as e:
        raise RuntimeError(f"Failed to fetch all memory: {str(e)}") from e


async def native_fetch_entity_graph(user_id: str, limit: int = 50) -> Dict[str, Any]:
    """Return the entity-relationship view of the graph: each entity with the
    current facts that mention it. Used to verify relationship extraction."""
    try:
        driver = get_neo4j_driver()
        async with driver.session() as session:
            result = await session.run(
                """
                MATCH (e:Entity {user_id: $user_id})<-[:MENTIONS]-(m:Memory)
                WHERE m.is_current = true
                WITH e, count(m) AS fact_count, collect(m.content)[..5] AS sample_facts
                ORDER BY fact_count DESC
                LIMIT $limit
                RETURN e.name AS entity, fact_count, sample_facts
                """,
                user_id=user_id,
                limit=limit,
            )
            records = await result.data()

        return {
            "entities": [
                {
                    "entity": r["entity"],
                    "fact_count": r["fact_count"],
                    "sample_facts": r["sample_facts"],
                }
                for r in records
            ],
            "total_entities": len(records),
        }
    except Exception as e:
        raise RuntimeError(f"Failed to fetch entity graph: {str(e)}") from e


async def native_fetch_skills(user_id: str) -> List[str]:
    try:
        driver = get_neo4j_driver()
        async with driver.session() as session:
            result = await session.run(
                """
                MATCH (m:Memory)
                WHERE m.user_id = $user_id
                  AND m.is_skill = true
                  AND m.is_current = true
                RETURN m.content AS content
                ORDER BY m.timestamp DESC
                """,
                user_id=user_id,
            )
            records = await result.data()

        return [r["content"] for r in records]
    except Exception as e:
        raise RuntimeError(f"Failed to fetch skills: {str(e)}") from e


async def native_semantic_search(query: str, user_id: str, limit: int = 5) -> List[str]:
    try:
        gemini_key = os.environ.get("GEMINI_API_KEY")

        if gemini_key:
            try:
                from langchain_google_genai import GoogleGenerativeAIEmbeddings

                embedder = GoogleGenerativeAIEmbeddings(
                    model="models/embedding-001",
                    google_api_key=gemini_key,
                )

                driver = get_neo4j_driver()
                async with driver.session() as session:
                    result = await session.run(
                        """
                        MATCH (m:Memory)
                        WHERE m.user_id = $user_id AND m.is_current = true
                        RETURN m.content AS content
                        ORDER BY m.timestamp DESC
                        LIMIT 100
                        """,
                        user_id=user_id,
                    )
                    records = await result.data()

                if not records:
                    return []

                contents = [r["content"] for r in records]
                query_embedding = await embedder.aembed_query(query)
                doc_embeddings = await embedder.aembed_documents(contents)

                def cosine_similarity(a: List[float], b: List[float]) -> float:
                    dot = sum(x * y for x, y in zip(a, b))
                    mag_a = math.sqrt(sum(x**2 for x in a))
                    mag_b = math.sqrt(sum(x**2 for x in b))
                    if mag_a == 0 or mag_b == 0:
                        return 0.0
                    return dot / (mag_a * mag_b)

                scored = [
                    (cosine_similarity(query_embedding, emb), content)
                    for emb, content in zip(doc_embeddings, contents)
                ]
                scored.sort(key=lambda x: x[0], reverse=True)
                return [content for _, content in scored[:limit]]
            except Exception:
                pass

        return await native_fetch_memory(query, user_id, limit)
    except Exception as e:
        raise RuntimeError(f"Failed to perform semantic search: {str(e)}") from e


# ── Graphiti service client ───────────────────────────────────────────────────
# The public API (same signatures as before) now routes through the Graphiti
# microservice, which layers Graphiti episode ingestion + hybrid retrieval on
# top of the temporal Memory store. If the service is unreachable the engine
# falls back to the direct Neo4j path — loudly logged, and surfaced in
# /api/health — so a service outage degrades retrieval quality instead of
# taking the whole product down.

_service_client: Optional[httpx.AsyncClient] = None


class GraphitiServiceError(RuntimeError):
    pass


def _get_service_client() -> httpx.AsyncClient:
    global _service_client
    if _service_client is None:
        _service_client = httpx.AsyncClient(
            base_url=GRAPHITI_SERVICE_URL,
            timeout=httpx.Timeout(30.0, connect=2.0),
            limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
        )
    return _service_client


async def _service_request(method: str, path: str, **kwargs) -> Dict[str, Any]:
    try:
        client = _get_service_client()
        resp = await client.request(method, path, **kwargs)
        if resp.status_code >= 400:
            raise GraphitiServiceError(
                f"{method} {path} -> {resp.status_code}: {resp.text[:200]}"
            )
        return resp.json()
    except GraphitiServiceError:
        raise
    except Exception as e:
        raise GraphitiServiceError(f"{method} {path} unreachable: {e}") from e


async def graphiti_service_health() -> Dict[str, Any]:
    """Used by /api/health. Raises GraphitiServiceError when the service is down."""
    return await _service_request("GET", "/health")


async def store_memory(
    content: str,
    source: str,
    user_id: str,
    is_skill: bool = False,
) -> Dict[str, Any]:
    try:
        return await _service_request(
            "POST",
            "/store_memory",
            json={
                "content": content,
                "source": source,
                "user_id": user_id,
                "is_skill": is_skill,
            },
        )
    except GraphitiServiceError as e:
        logger.error(f"[engine] Graphiti service store failed ({e}) — direct Neo4j fallback")
        return await native_store_memory(content, source, user_id, is_skill)


async def fetch_memory(query: str, user_id: str, limit: int = 5) -> List[str]:
    try:
        data = await _service_request(
            "GET",
            "/fetch_memory",
            params={"query": query, "user_id": user_id, "limit": limit},
        )
        return data.get("results", [])
    except GraphitiServiceError as e:
        logger.error(f"[engine] Graphiti service fetch failed ({e}) — direct Neo4j fallback")
        return await native_fetch_memory(query, user_id, limit)


async def fetch_all_memory(user_id: str) -> Dict[str, List[Dict]]:
    try:
        data = await _service_request(
            "GET", "/fetch_all_memory", params={"user_id": user_id}
        )
        return data.get("memories", {})
    except GraphitiServiceError as e:
        logger.error(f"[engine] Graphiti service fetch_all failed ({e}) — direct Neo4j fallback")
        return await native_fetch_all_memory(user_id)


async def fetch_skills(user_id: str) -> List[str]:
    try:
        data = await _service_request(
            "GET", "/fetch_skills", params={"user_id": user_id}
        )
        return data.get("skills", [])
    except GraphitiServiceError as e:
        logger.error(f"[engine] Graphiti service fetch_skills failed ({e}) — direct Neo4j fallback")
        return await native_fetch_skills(user_id)


async def semantic_search(query: str, user_id: str, limit: int = 5) -> List[str]:
    try:
        data = await _service_request(
            "GET",
            "/semantic_search",
            params={"query": query, "user_id": user_id, "limit": limit},
        )
        return data.get("results", [])
    except GraphitiServiceError as e:
        logger.error(f"[engine] Graphiti service semantic failed ({e}) — direct Neo4j fallback")
        return await native_semantic_search(query, user_id, limit)


async def fetch_entity_graph(user_id: str, limit: int = 50) -> Dict[str, Any]:
    try:
        return await _service_request(
            "GET", "/graph", params={"user_id": user_id, "limit": limit}
        )
    except GraphitiServiceError as e:
        logger.error(f"[engine] Graphiti service graph failed ({e}) — direct Neo4j fallback")
        return await native_fetch_entity_graph(user_id, limit)
