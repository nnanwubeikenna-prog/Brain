# Company Brain — Master Engineering Skill

## Project Overview

**Company Brain** is a model-agnostic organizational memory OS. It sits between users and any LLM, builds a temporal knowledge graph from connected tools, and injects relevant company context into every conversation. Facts are never deleted — only marked inactive (`is_current = false`).

---

## Tech Stack

| Layer | Technology | Port |
|---|---|---|
| Backend API | FastAPI + Uvicorn | 8000 |
| Agent orchestration | LangGraph (async graphs) | — |
| LLM routing | LiteLLM (`acompletion`) | — |
| LLM default | Gemini 2.0 Flash via `langchain_google_genai` | — |
| Knowledge graph | Neo4j AuraDB (async driver) | cloud |
| OAuth integrations | Nango proxy | cloud |
| Frontend | TanStack Start + React 19 + Vite | 5000 |
| MCP server | FastMCP (`/mcp` mount) | 8000 |
| File store | Supabase (configured, not yet wired to routes) | cloud |

---

## Critical Rules — Never Violate

1. **Never use `load_dotenv` or `python-dotenv`.** All env vars via `os.environ.get("KEY", "")` only.
2. **Never delete Neo4j facts.** Mark old ones inactive: `SET m.is_current = false`. New record always gets `is_current = true`.
3. **All backend functions must be `async def` with `try/except`.** No sync blocking calls in route handlers or agent nodes.
4. **Backend: port 8000. Frontend: port 5000.** Do not change.
5. **Only `src/routes/index.tsx` may be touched for frontend changes.** No other `src/` files unless explicitly instructed.
6. **Port 8000 gets stuck.** Before restarting the backend workflow, run `fuser -k 8000/tcp` first.

---

## File Map

```
api/
  main.py                  FastAPI app, CORS, router registration, /api/health, MCP mount
  agents/
    proxy_agent.py         LangGraph: enrich_message → route_to_llm → update_memory
    ingestion_agent.py     LangGraph: fetch_data → extract_facts → store_facts
    skill_agent.py         LangGraph: scan_memory → extract_skills → store_skills
  memory/
    engine.py              Neo4j driver singleton, store_memory, fetch_memory, semantic_search
  routes/
    chat.py                POST /api/chat  → run_proxy()
    connect.py             POST /api/connect → run_ingestion()
    memory.py              GET /api/memory, /api/memory/all, /api/memory/search
    nango_session.py       POST /api/nango/session → Nango connect/sessions
    skills.py              GET /api/skills, POST /api/skills/generate
  tools/
    nango.py               fetch_notion_pages(), fetch_trello_cards(), fetch_notion_databases()
  mcp/
    server.py              MCP tools: get_memory, get_skills, store_knowledge, ingest_tool

src/
  routes/index.tsx         ONLY frontend file to edit. Full UI: canvas, chat, apps, memory.
```

---

## Backend Start Command

```bash
python3 -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload
```

---

## Working Test Values

```
user_id:        test_company
connection_id:  daf12e8c-02f7-464c-b9b8-f9d03a5408ae   (Notion)
BACKEND_URL:    https://b00dee1a-faf6-4ce1-acba-96e99e4523cb-00-2lowjfdxf78br.spock.replit.dev
```

---

## API Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/chat` | LLM chat with memory context injection |
| POST | `/api/connect` | Trigger ingestion for a connected tool |
| POST | `/api/nango/session` | Get Nango connect session token |
| GET | `/api/memory` | Keyword search over memories |
| GET | `/api/memory/all` | All memories grouped by source |
| GET | `/api/memory/search` | Semantic (embedding) search |
| GET | `/api/skills` | List generated skills |
| POST | `/api/skills/generate` | Generate skills from memory |
| GET | `/api/health` | Service status check |
| — | `/mcp` | MCP server (streamable HTTP) |

---

## Agent Pipelines

### Proxy Agent (`proxy_agent.py`)
```
enrich_message_node   fetch_memory() + fetch_skills() → build enriched prompt
       ↓
route_to_llm_node     litellm.acompletion() — model-agnostic, truly async
       ↓
update_memory_node    1. Always stores raw user message (no LLM dep)
                      2. If Gemini available: extract facts from LLM response
```

### Ingestion Agent (`ingestion_agent.py`)
```
fetch_data_node        notion → fetch_notion_pages()
                       trello → fetch_trello_cards()
                       other  → synthetic "connected" record (skip_llm=True)
       ↓
extract_facts_node     Gemini extraction with 8s asyncio.wait_for timeout
                       Fallback: store title+body[:300] directly
       ↓
store_facts_node       store_memory() for each fact, returns real stored count
```

### Skill Agent (`skill_agent.py`)
```
scan_memory_node       fetch_all_memory() → Gemini groups facts into 3-7 topics
       ↓
extract_skills_node    Gemini writes executable skill instructions per topic
       ↓
store_skills_node      store_memory(is_skill=True) + write markdown to api/skills/
```

---

## Neo4j Memory Schema

```cypher
(m:Memory {
  id:         UUID string (unique constraint)
  content:    fact text
  source:     "notion" | "trello" | "conversation" | "skill_agent" | tool name
  user_id:    organization identifier
  timestamp:  ISO 8601 UTC
  is_current: boolean  ← NEVER set to true on old nodes; create new node instead
  is_skill:   boolean
})
```

**Deduplication logic:** Before storing, check if a fact with the same first 80 chars exists for this user+source. If yes, mark the old one `is_current = false`, then create the new one.

---

## Nango Integration

- **Proxy pattern:** All Notion/Trello API calls go through `https://api.nango.dev/proxy/...` with headers `Provider-Config-Key` + `Connection-Id` + `Authorization: Bearer NANGO_SECRET_KEY`. Nango injects the user's OAuth token transparently.
- **Session token flow:** `POST /api/nango/session` calls `https://api.nango.dev/connect/sessions` → returns `data.token` → frontend uses `window.location.href = 'https://connect.nango.dev/?session_token=' + token` to open OAuth.
- **Current frontend flow:** `connectApp()` in `AppGrid` fetches token → navigates current tab to Nango URL. After OAuth, user must return to the app manually. No callback/webhook yet.

---

## LiteLLM Model Routing

Configured in `proxy_agent.py → route_to_llm_node`:

```python
"gemini/*"    → GEMINI_API_KEY env var
"claude/*"    → user-supplied key or ANTHROPIC_API_KEY
"gpt-*"       → user-supplied key or OPENAI_API_KEY
default       → GEMINI_API_KEY
```

Uses `litellm.acompletion()` — fully async, does not block other requests. **LiteLLM is only used in proxy_agent.** Ingestion and skill agents call `ChatGoogleGenerativeAI` directly (bypassing LiteLLM).

---

## Concurrency Audit — Production Readiness for 100+ Users

### ✅ What is safe now
- All FastAPI routes are `async def` — Uvicorn handles concurrent requests via asyncio event loop.
- Neo4j `AsyncGraphDatabase.driver` is a singleton with internal connection pooling. Sessions (`async with driver.session()`) are properly scoped and returned to pool.
- `litellm.acompletion()` is truly non-blocking — one slow LLM call does NOT block other users.
- LangGraph compiled graphs (`_proxy_graph`, `_ingestion_graph`, `_skill_graph`) are stateless singletons — safe for concurrent use since state is passed per `ainvoke()` call.
- Gemini calls in ingestion have `asyncio.wait_for(timeout=8)` — a slow call won't stall the pipeline indefinitely.

### ❌ What will break under concurrency

**Issue 1 — Race condition in `store_memory` (engine.py:46-69)**
The deduplication check and the new record creation are two separate Cypher queries, not an atomic transaction. If two ingestion jobs run simultaneously for the same user+source, both can pass the "does existing exist?" check before either writes, resulting in duplicate `is_current = true` records.

**Fix:** Wrap both queries in a single transaction or replace with a single `MERGE`-based Cypher:
```cypher
MATCH (old:Memory)
WHERE old.user_id = $user_id AND old.is_current = true AND old.source = $source
  AND (toLower(old.content) CONTAINS $snippet OR $snippet CONTAINS toLower(substring(old.content,0,80)))
SET old.is_current = false
WITH count(old) AS updated
CREATE (m:Memory {id: $id, content: $content, source: $source, user_id: $user_id,
                  timestamp: $timestamp, is_current: true, is_skill: $is_skill})
```
Or use `async with driver.session() as session: async with session.begin_transaction() as tx:` to make both operations atomic.

**Issue 2 — `POST /api/connect` blocks HTTP connection for entire ingestion duration**
`run_ingestion()` is awaited directly in the route handler. A Notion workspace with 20 pages + Gemini extraction can take 30-60 seconds. Under load, all threads are held waiting. Fix: use FastAPI `BackgroundTasks`:
```python
@router.post("/connect")
async def connect(request: ConnectRequest, background_tasks: BackgroundTasks):
    background_tasks.add_task(run_ingestion, request.user_id, request.tool, request.connection_id)
    return {"status": "ingestion_queued", "tool": request.tool}
```

**Issue 3 — Sequential fact extraction and storage**
`extract_facts_node` and `store_facts_node` use `for item in raw_data` sequential loops. For 20 Notion pages with Gemini, this is 20 sequential 8s-timeout calls = up to 160s total. Fix:
```python
tasks = [extract_single_item(item, gemini) for item in raw_data]
results = await asyncio.gather(*tasks, return_exceptions=True)
```

**Issue 4 — `semantic_search` generates embeddings on every call (no cache)**
`aembed_query()` + `aembed_documents()` on up to 100 memories per search query. Under concurrent load this hammers the Gemini embeddings API. Needs result caching (Redis or in-memory LRU with TTL).

**Issue 5 — No per-user or global rate limiting**
No middleware to throttle requests. A single user can trigger unlimited concurrent ingestions or LLM calls.

---

## Notion Ingestion Bug — Root Cause Analysis

### Symptom
Notion ingestion stores content like `URL: https://notion.so/...` or just numeric values (row numbers like `27`, `29`, `30`) instead of real database content.

### Root Cause (3-layer problem)

**Layer 1: `fetch_notion_pages` searches for "page" objects but database rows store data in `properties`, not in blocks**

`fetch_notion_pages` (nango.py:93-100) calls `POST /proxy/v1/search` with:
```json
{"filter": {"value": "page", "property": "object"}, "page_size": 20}
```
This correctly returns both standalone pages AND database rows (database rows are "page" objects in Notion's API). However, for database rows:
- Their real content (Status, Owner, Due Date, etc.) lives in the `properties` field of the page object
- Their block children are typically EMPTY — no paragraph text, no headings
- `_fetch_notion_blocks()` returns `""` for database rows

So for each database row: `body_text = ""`, `content = "URL: https://notion.so/xyz"` — just the URL.

**Layer 2: `_extract_notion_title` only reads the `title`-type property**

For database rows, the title property is often just the row name or an auto-generated ID number (e.g., `"27"`, `"29"`). All other structured properties (Status, Priority, Assignee, etc.) are ignored.

**Layer 3: `fetch_notion_databases` is imported but never called**

`ingestion_agent.py` imports `fetch_notion_databases` but `fetch_data_node` only calls `fetch_notion_pages`. `fetch_notion_databases` is dead code. Additionally it requires a raw `access_token` (not a `connection_id`) which is never retrieved from Nango in the current pipeline.

### The Fix

Modify `fetch_notion_pages` in `nango.py` to detect database rows and extract their properties:

```python
for page in results:
    page_id = page.get("id", "")
    title = _extract_notion_title(page) or "Untitled"
    url = page.get("url", "")
    
    # Detect if this is a database row vs a standalone page
    parent_type = page.get("parent", {}).get("type", "")
    
    if parent_type == "database_id":
        # Database row: content lives in properties, not blocks
        body_text = _extract_notion_properties(page)
    else:
        # Standalone page: content lives in block children
        body_text = await _fetch_notion_blocks(client, page_id, connection_id) if page_id else ""
    
    content = "\n".join(filter(None, [f"URL: {url}" if url else "", body_text])) or title
    pages.append({"title": title, "content": content})
```

Add `_extract_notion_properties` function:
```python
def _extract_notion_properties(page: dict) -> str:
    """Extract all property values from a Notion database row."""
    props = page.get("properties", {})
    parts = []
    for key, val in props.items():
        vtype = val.get("type", "")
        text = ""
        if vtype == "title":
            text = "".join(x.get("plain_text", "") for x in val.get("title", []))
        elif vtype == "rich_text":
            text = "".join(x.get("plain_text", "") for x in val.get("rich_text", []))
        elif vtype == "select":
            sel = val.get("select") or {}
            text = sel.get("name", "")
        elif vtype == "multi_select":
            text = ", ".join(s.get("name", "") for s in val.get("multi_select", []))
        elif vtype == "date":
            date = val.get("date") or {}
            text = date.get("start", "")
        elif vtype == "number":
            num = val.get("number")
            text = str(num) if num is not None else ""
        elif vtype == "checkbox":
            text = "Yes" if val.get("checkbox") else "No"
        elif vtype == "url":
            text = val.get("url") or ""
        elif vtype == "email":
            text = val.get("email") or ""
        elif vtype == "people":
            text = ", ".join(
                p.get("name", "") for p in val.get("people", []) if p.get("name")
            )
        if text:
            parts.append(f"{key}: {text}")
    return "\n".join(parts)
```

Also: also search databases explicitly in addition to pages:
```python
# Search for both pages AND databases in one call
json={"page_size": 20}  # no filter = returns both pages and database rows
```
Or make two search calls (one for pages, one with `filter: {value: "database", property: "object"}` to get database schemas).

---

## Known Issues (Current State)

| Issue | Severity | File | Status |
|---|---|---|---|
| Notion ingestion stores URLs/row numbers not real content | Critical | `api/tools/nango.py` | Bug — needs `_extract_notion_properties` |
| `fetch_notion_databases` imported but never called | High | `api/agents/ingestion_agent.py` | Dead code |
| `store_memory` race condition under concurrent writes | High | `api/memory/engine.py` | No atomic transaction |
| `/api/connect` blocks HTTP for full ingestion duration | High | `api/routes/connect.py` | No background task |
| Canvas chat not wired to backend | High | `src/routes/index.tsx` | Hardcoded mock data |
| Frontend connected state resets on page reload | Medium | `src/routes/index.tsx` | No persistence |
| Frontend `INITIAL_APPS` hardcoded with fake connected state | Medium | `src/routes/index.tsx` | Static data |
| LLM responses not stored in memory (only user messages are) | Medium | `api/agents/proxy_agent.py` | Partial — Gemini extraction sometimes runs |
| No webhook support — pull-only ingestion | Medium | `api/routes/` | No Nango webhook endpoint |
| `semantic_search` no caching — expensive on every call | Medium | `api/memory/engine.py` | No cache |
| Sequential fact processing in ingestion | Low | `api/agents/ingestion_agent.py` | No `asyncio.gather` |
| Ingestion/skill agents use `ChatGoogleGenerativeAI` directly, not LiteLLM | Low | `api/agents/` | Not model-agnostic |
| No `/api/connections/{user_id}` endpoint | Low | missing | Frontend polls but endpoint 404s |

---

## Environment Variables Required

```
NEO4J_URI           bolt+s://... (AuraDB connection string)
NEO4J_USERNAME      neo4j
NEO4J_PASSWORD      ...
NANGO_SECRET_KEY    nango secret key for API + proxy calls
GEMINI_API_KEY      Google Gemini API key
SUPABASE_URL        Supabase project URL (configured, not fully wired)
SUPABASE_KEY        Supabase anon/service key
OPENAI_API_KEY      Optional — for GPT models via LiteLLM
ANTHROPIC_API_KEY   Optional — for Claude models via LiteLLM
```

---

## Frontend Architecture (`src/routes/index.tsx`)

Single-file React app. All UI lives here. Structure:

```
Index()                 Root — manages activeRail state (work/chat/link/drafts/calendar/apps/profile)
  ├── Sidebar           Left icon rail, 7 nav items
  ├── LeftPanel         Context panel (Files/People/Tools tabs in Work; app list in Apps)
  └── MainCanvas        Right area — switches by rail:
        work     →  FileCanvas (0 files, 0 sources counters; no backend wiring yet)
        chat     →  ChatCanvas (messages, input) ← NOT wired to /api/chat
        link     →  LinkCanvas
        apps     →  AppGrid (grid/list toggle, Connect Account buttons)
        drafts   →  DraftsCanvas
        calendar →  CalendarCanvas
        profile  →  ProfileCanvas

AppGrid → connectApp():
  1. fetch BACKEND_URL/api/nango/session
  2. window.location.href = 'https://connect.nango.dev/?session_token=' + token
  (navigates current tab — no callback, no state persistence)

getUserId():
  localStorage "company_brain_user_id" — auto-generated UUID per browser
```

**Hardcoded data to replace:**
- `INITIAL_APPS` — `connected: true` on Notion/Slack is fake
- `Metric` components — show `"0"` counts, not real Neo4j counts
- `ChatCanvas` — local state only, no `fetch("/api/chat")`
- `FileCanvas` — no backend calls

---

## Adding a New Integration (Pattern)

1. Add a fetch function in `api/tools/nango.py`:
   ```python
   async def fetch_github_issues(user_id: str, connection_id: str) -> List[Dict]:
       async with httpx.AsyncClient(timeout=30.0) as client:
           resp = await client.get(
               f"{NANGO_BASE_URL}/proxy/repos/.../issues",
               headers=_nango_headers("github", connection_id),
           )
           ...
   ```

2. Add the `elif tool == "github":` branch in `fetch_data_node` (`ingestion_agent.py`).

3. Add the integration to Nango dashboard so the OAuth flow is available.

4. Add the app to `INITIAL_APPS` in `src/routes/index.tsx` with `connected: false`.

---

## Debugging Checklist

```bash
# Check all services
curl http://localhost:8000/api/health

# Test Nango session token
curl -s -X POST http://localhost:8000/api/nango/session \
  -H "Content-Type: application/json" \
  -d '{"user_id":"test_company","integration_id":"notion"}' | python3 -m json.tool

# Manually trigger Notion ingestion
curl -s -X POST http://localhost:8000/api/connect \
  -H "Content-Type: application/json" \
  -d '{"user_id":"test_company","tool":"notion","connection_id":"daf12e8c-02f7-464c-b9b8-f9d03a5408ae"}' | python3 -m json.tool

# Check what was stored
curl "http://localhost:8000/api/memory/all?user_id=test_company" | python3 -m json.tool

# Kill stuck port 8000
fuser -k 8000/tcp
```
