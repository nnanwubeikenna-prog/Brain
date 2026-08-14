# Company Brain

**A model-agnostic memory OS that sits between you and every AI you use.**

## What it does

Company Brain is an autonomous organizational intelligence layer. It connects to your company tools — Notion, Trello, Slack, Google Drive — reads everything, extracts knowledge, and builds a living temporal knowledge graph. Every conversation you have with any AI model passes through Company Brain first. The model receives your full organizational context automatically, without you repeating yourself.

Switch from Claude to Gemini to GPT tomorrow. Your memory travels with you. It never lived inside the model.

## The problem it solves

Every LLM is amnesiac by design. You switch models and lose everything. Your company knowledge lives scattered across Notion, Slack, and email — no AI knows about all of it simultaneously. When experienced employees leave, their institutional knowledge disappears with them.

Company Brain fixes all three problems at once.

## How it works

Your tools (Notion, Trello, Slack)
↓ ingested automatically via Nango OAuth
↓
Temporal Knowledge Graph (Graphiti + Neo4j)
Facts timestamped. Old facts never deleted.
Only marked inactive when something changes.
Relationships extracted between entities.
↓
Proxy Layer
Every message to Claude, Gemini, or GPT passes through here first.
Relevant facts injected automatically.
Response captured. New facts stored.
↓
Any LLM you use today or tomorrow
Already knows your full context. Always.

## Key features

* **Model-Agnostic Persistence:** Works with Claude, Gemini, GPT, Groq, Llama, and any future model via LiteLLM unified routing.
* **Temporal Knowledge Graph:** Facts know when they became true and when they stopped being true. Nothing deleted. Full history preserved.
* **Autonomous Ingestion & Sync:** Webhook-driven real-time sync across 800+ integrations via Nango (Notion, Slack, Trello, Google Drive).
* **Multi-Agent Pipeline:** Built with LangGraph dedicated agents for ingestion, proxy context injection, and skill extraction.
* **MCP Server Integration:** Claude users connect directly via Model Context Protocol. Full organizational memory available in every conversation.
* **User-Isolated Memory:** Each user or company has completely isolated memory. No data mixing between accounts.
* **Built for Scale:** Async architecture, Neo4j connection pooling, per-user locks, and background processing handle 300+ concurrent users.

## Tech stack

| Layer | Technology |
|---|---|
| **Backend & Orchestration** | FastAPI, LangGraph |
| **Memory Graph Engine** | Graphiti, Neo4j AuraDB |
| **Unified LLM Routing** | LiteLLM (Claude, Gemini, GPT, Llama) |
| **Integrations & Storage** | Nango (OAuth), Supabase (Metadata) |
| **Output Adapter** | Model Context Protocol (MCP) Server |
| **Frontend UI** | React, TanStack Router (Built in Lovable) |

## Architecture & Key Decisions

1. **Temporal Memory (Graphiti + Neo4j):** Chosen to track fact lifespans natively without building a custom versioning schema from scratch.
2. **Unified Proxy (LiteLLM):** Standardizes multiple API payloads into a single configuration point.
3. **Managed Auth (Nango):** Abstracts complex OAuth token refresh plumbing across multiple corporate data silos.
4. **State Management (LangGraph):** Manages cyclical multi-agent workflows and long-term state routing over basic function chaining.

## Quick start

git clone https://github.com/nnanwubeikenna-prog/geist-portal
cd geist-portal
pip install -r requirements.txt

Add your environment variables:

NEO4J_URI=your_neo4j_uri
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=your_password
NANGO_SECRET_KEY=your_nango_key
GEMINI_API_KEY=your_gemini_key
SUPABASE_URL=your_supabase_url
SUPABASE_KEY=your_supabase_key

Start the server:

uvicorn api.main:app --host 0.0.0.0 --port 8000

## Connect to Claude via MCP

Add Company Brain to your Claude settings:

{
  "mcpServers": {
    "company-brain": {
      "url": "your_deployed_url/mcp"
    }
  }
}

## API endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | /api/health | System health check |
| POST | /api/connect | Connect a tool and trigger ingestion |
| POST | /api/chat | Send message through proxy layer |
| GET | /api/memory | Fetch relevant memories |
| GET | /api/memory/all | Fetch all stored facts |
| GET | /api/skills | Get extracted skills |
| POST | /api/skills/generate | Generate skills from memory |

---

## 🗺️ Roadmap & Vision

**Current: Enterprise Context Infrastructure**
Company Brain serves as a universal organizational memory layer — ingesting company data, mapping relationships, and injecting context into any AI model automatically.

**Next: Brand Intelligence Architecture**
The same temporal knowledge graph engine is being extended to power brand intelligence for enterprises. Instead of storing only text facts — the system will model visual brand elements, creative decisions, campaign performance, and audience relationships as connected graph nodes.

This means:
* **Structured Brand Memory:** Brand voice, visual identity, and tone captured as structured memory.
* **Contextual Campaign Tracking:** Campaign decisions tracked with full context — what worked, what failed, and why.
* **Performance-Linked Assets:** Creative assets connected to performance data and audience response.
* **Pre-Generation Graph Querying:** New content generated with full brand consistency by querying the graph before creation.
* **Resilient Knowledge:** Brand knowledge that survives employee turnover and model switching.

**The core insight:** The same architecture that gives enterprises persistent organizational memory can give marketing teams persistent brand memory. One engine. Two verticals.

**Target use cases:**
* Enterprise marketing teams maintaining brand consistency across AI-generated content.
* Agencies managing multiple brand identities simultaneously.
* Startups building brand knowledge from day one before institutional memory is lost.

---

Built by Ikenna Nnanwube.
