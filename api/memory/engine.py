import asyncio
import logging
import os
import re
import uuid
import math
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

from neo4j import AsyncGraphDatabase

logger = logging.getLogger(__name__)

_driver = None


def get_neo4j_driver():
    global _driver
    if _driver is None:
        uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
        user = os.environ.get("NEO4J_USERNAME", "neo4j")
        password = os.environ.get("NEO4J_PASSWORD", "password")
        _driver = AsyncGraphDatabase.driver(uri, auth=(user, password))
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


async def store_memory(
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


async def fetch_memory(query: str, user_id: str, limit: int = 5) -> List[str]:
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


async def fetch_all_memory(user_id: str) -> Dict[str, List[Dict]]:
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


async def fetch_entity_graph(user_id: str, limit: int = 50) -> Dict[str, Any]:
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


async def fetch_skills(user_id: str) -> List[str]:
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


async def semantic_search(query: str, user_id: str, limit: int = 5) -> List[str]:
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

        return await fetch_memory(query, user_id, limit)
    except Exception as e:
        raise RuntimeError(f"Failed to perform semantic search: {str(e)}") from e
