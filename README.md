# Company Brain 🧠

Company Brain is an open-source, model-agnostic memory OS that sits as a proxy between users and any LLM (Claude, Gemini, GPT, Llama). It extracts knowledge from siloed enterprise tools to build a persistent, temporal-aware knowledge graph, ensuring you never lose context when switching models.

---

## 🚀 Key Features

*   **Model-Agnostic Persistence:** Breaks model lock-in by storing memory outside the LLM layer.
*   **Temporal GraphRAG:** Utilizes time-aware edges—old facts are marked inactive rather than deleted, preserving institutional history.
*   **Multi-Agent Pipeline:** Built with dedicated agents for Ingestion, Proxy Context Injection, and Skill Extraction.
*   **Tool Aggregation:** Seamlessly syncs data across 800+ connectors (Notion, Slack, Trello, Google Drive).
*   **MCP Server Integration:** Exposes memory and extracted executable skills as tools directly to Model Context Protocol clients (e.g., Claude Code).

---

## 🛠️ Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Backend & Orchestration** | FastAPI, LangGraph |
| **Memory Graph Engine** | Graphiti, Neo4j AuraDB |
| **Unified LLM Routing** | LiteLLM (Claude, Gemini, GPT, Llama) |
| **Integrations & Storage** | Nango (OAuth), Supabase (Metadata) |
| **Output Adapter** | Model Context Protocol (MCP) Server |
| **Frontend UI** | React, TanStack Router (Built in Lovable) |

---

## 📐 Architecture & Key Decisions

1. **Temporal Memory (Graphiti + Neo4j):** Chosen to track fact lifespans natively without building a custom versioning schema from scratch.
2. **Unified Proxy (LiteLLM):** Standardizes multiple API payloads into a single configuration point.
3. **Managed Auth (Nango):** Abstracts complex OAuth Token refresh plumbing across multiple corporate data silos.
4. **State Management (LangGraph):** Manages cyclical multi-agent workflows and long-term state routing over basic function chaining.

---

## 🛑 Current Limitations & Roadmap

*   **OAuth Popup Handling:** Chrome's async policy currently blocks the frontend connect button popup. *Workaround: Manual Nango URL redirect.*
*   **Granular Permissions:** Ingestion is dependent on explicit user page-selection within Notion's OAuth flow.
*   **Session Isolation:** Unified memory pool per user. *Planned V2: Session ID scoping for multi-project isolation.*
*   **Ingestion Schedule:** Ingestion currently triggers manually on tool connection. *Planned V2: Asynchronous background polling via APScheduler every 6 hours.*

---

## 📝 License

Open Source. Targetted for AI-native startups, indie developers, and enterprises looking for decentralized agentic workflows.

