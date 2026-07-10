import asyncio
import logging
import os
from typing import TypedDict, List

from langgraph.graph import StateGraph, END
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage

from api.tools.nango import fetch_notion_pages, fetch_trello_cards, fetch_notion_databases
from api.memory.engine import store_memory

logger = logging.getLogger(__name__)


class IngestionState(TypedDict):
    user_id: str
    connection_id: str
    tool: str
    raw_data: List[dict]
    extracted_facts: List[str]
    facts_stored: int
    status: str


# ── Node 1: Fetch raw data from the integration ───────────────────────────────

async def fetch_data_node(state: IngestionState) -> dict:
    tool = state["tool"]
    user_id = state["user_id"]
    connection_id = state["connection_id"]

    logger.info(f"[ingestion] fetch_data_node | tool={tool} user={user_id} conn={connection_id!r}")

    if not connection_id:
        logger.error("[ingestion] connection_id is empty — cannot fetch data")
        return {"raw_data": [], "status": "error: empty connection_id"}

    try:
        if tool == "notion":
            raw_data = await fetch_notion_pages(user_id, connection_id)
        elif tool == "trello":
            raw_data = await fetch_trello_cards(user_id, connection_id)
        else:
            # For unsupported tools, produce one synthetic record so we at
            # least store a "connected" memory fact. skip_llm=True means
            # extract_facts_node will store the content directly without Gemini.
            logger.info(f"[ingestion] no fetcher for tool={tool!r}, using synthetic record")
            raw_data = [
                {
                    "title": f"{tool.capitalize()} connected",
                    "content": (
                        f"The team has connected {tool.capitalize()} to Company Brain. "
                        f"Data from {tool.capitalize()} is now available for future ingestion."
                    ),
                    "skip_llm": True,
                }
            ]

        logger.info(f"[ingestion] fetch_data_node complete | {len(raw_data)} items")
        return {"raw_data": raw_data, "status": "fetched"}

    except Exception as e:
        logger.error(f"[ingestion] fetch_data_node error: {e}")
        return {"raw_data": [], "status": f"fetch_error: {str(e)}"}


# ── Node 2: Extract facts from raw data using Gemini ─────────────────────────

async def extract_facts_node(state: IngestionState) -> dict:
    raw_data = state["raw_data"]
    tool = state["tool"]

    logger.info(f"[ingestion] extract_facts_node | {len(raw_data)} items to process")

    extracted_facts: List[str] = []
    gemini_key = os.environ.get("GEMINI_API_KEY", "")

    if not raw_data:
        logger.warning("[ingestion] extract_facts_node: raw_data is empty, nothing to extract")
        return {"extracted_facts": [], "status": "extracted_empty"}

    # ── Path A: No Gemini key — store content directly ────────────────────────
    if not gemini_key:
        logger.warning("[ingestion] GEMINI_API_KEY not set — using direct content storage")
        for item in raw_data:
            title = item.get("title") or item.get("name") or ""
            content = item.get("content") or item.get("description") or ""
            if title:
                fact = f"{title}: {content[:200]}" if content and content != title else title
                extracted_facts.append(fact)
        return {"extracted_facts": extracted_facts, "status": "extracted_without_llm"}

    # ── Path B: Use Gemini to extract structured facts ────────────────────────
    gemini = ChatGoogleGenerativeAI(
        model="gemini-2.0-flash",
        google_api_key=gemini_key,
    )

    for item in raw_data:
        title = item.get("title") or item.get("name") or ""
        body = item.get("content") or item.get("description") or ""
        full_text = f"Title: {title}\n{body}".strip()

        if not full_text or full_text == "Title:":
            continue

        # Records marked skip_llm (e.g. synthetic "tool connected" entries) are
        # stored directly — no Gemini call needed since content is already clean.
        if item.get("skip_llm"):
            if body:
                extracted_facts.append(body)
            elif title:
                extracted_facts.append(title)
            logger.debug(f"[ingestion] skip_llm item stored directly: {title!r}")
            continue

        prompt = (
            "Extract all important facts, decisions, and knowledge from this content. "
            "Each fact must be a single clear statement about the company, its people, "
            "products, processes, decisions, or plans. "
            "Return as a numbered list. If there is nothing useful, return exactly 'NONE'.\n\n"
            f"Source: {tool}\n"
            f"Content:\n{full_text[:4000]}"
        )

        try:
            # Hard 8-second timeout so a Gemini rate-limit retry never stalls
            # the whole ingestion pipeline — the title-fallback kicks in instead.
            response = await asyncio.wait_for(
                gemini.ainvoke([HumanMessage(content=prompt)]),
                timeout=8.0,
            )
            text = response.content.strip()

            if "NONE" in text.upper():
                logger.debug(f"[ingestion] Gemini returned NONE for item: {title!r}")
                continue

            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                if line[0].isdigit() or line.startswith(("-", "*")):
                    fact = line.lstrip("0123456789.-*) ").strip()
                    if fact and len(fact) > 10:
                        extracted_facts.append(fact)

            logger.debug(f"[ingestion] extracted {len(extracted_facts)} facts so far from '{title}'")

        except (asyncio.TimeoutError, Exception) as e:
            logger.warning(f"[ingestion] Gemini failed for item '{title}': {type(e).__name__} — using fallback")
            # Gemini rate-limited / timed out: store title + body snippet directly
            if body and body != title:
                snippet = body[:300].strip()
                extracted_facts.append(f"{title}: {snippet}" if title else snippet)
            elif title:
                extracted_facts.append(title)

    logger.info(f"[ingestion] extract_facts_node complete | {len(extracted_facts)} facts extracted")
    return {"extracted_facts": extracted_facts, "status": "extracted"}


# ── Node 3: Store facts in Neo4j ──────────────────────────────────────────────

async def store_facts_node(state: IngestionState) -> dict:
    facts = state["extracted_facts"]
    tool = state["tool"]
    user_id = state["user_id"]

    logger.info(f"[ingestion] store_facts_node | {len(facts)} facts to store")

    stored_count = 0
    for fact in facts:
        try:
            await store_memory(
                content=fact,
                source=tool,
                user_id=user_id,
                is_skill=False,
            )
            stored_count += 1
        except Exception as e:
            logger.error(f"[ingestion] store_memory failed for fact: {fact[:60]!r} — {e}")

    logger.info(f"[ingestion] store_facts_node complete | {stored_count}/{len(facts)} facts stored")

    # Return facts_stored as a proper int field so run_ingestion can read it
    return {
        "facts_stored": stored_count,
        "status": f"stored_{stored_count}_of_{len(facts)}_facts",
    }


# ── Graph wiring ──────────────────────────────────────────────────────────────

_ingestion_graph = None


def get_ingestion_graph():
    global _ingestion_graph
    if _ingestion_graph is None:
        graph = StateGraph(IngestionState)
        graph.add_node("fetch_data", fetch_data_node)
        graph.add_node("extract_facts", extract_facts_node)
        graph.add_node("store_facts", store_facts_node)
        graph.set_entry_point("fetch_data")
        graph.add_edge("fetch_data", "extract_facts")
        graph.add_edge("extract_facts", "store_facts")
        graph.add_edge("store_facts", END)
        _ingestion_graph = graph.compile()
    return _ingestion_graph


async def run_ingestion(user_id: str, tool: str, connection_id: str) -> dict:
    logger.info(f"[ingestion] run_ingestion START | tool={tool} user={user_id}")
    try:
        graph = get_ingestion_graph()
        initial_state: IngestionState = {
            "user_id": user_id,
            "connection_id": connection_id,
            "tool": tool,
            "raw_data": [],
            "extracted_facts": [],
            "facts_stored": 0,
            "status": "starting",
        }
        result = await graph.ainvoke(initial_state)

        # Bug fix: read the actual stored count from store_facts_node's dedicated
        # field, not from len(extracted_facts) which ignores storage failures.
        facts_stored = result.get("facts_stored", 0)
        status = result.get("status", "complete")

        logger.info(f"[ingestion] run_ingestion DONE | facts_stored={facts_stored} status={status}")
        return {
            "status": status,
            "facts_stored": facts_stored,
            "tool": tool,
        }
    except Exception as e:
        logger.error(f"[ingestion] run_ingestion FAILED: {e}")
        raise RuntimeError(f"Ingestion agent failed: {str(e)}") from e
