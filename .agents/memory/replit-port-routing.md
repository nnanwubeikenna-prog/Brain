---
name: Replit port routing pitfalls
description: How browser-facing backend URLs must map to .replit external ports; root cause of the long "Nango connect button does nothing" bug.
---

**Rule:** A bare Replit dev domain (`https://<id>.spock.replit.dev`) routes ONLY to the local port mapped to external port 80 (here: frontend 5000). Any other service (FastAPI on 8000) is reachable from the browser only at `https://<domain>:<externalPort>` per the `[[ports]]` mappings in `.replit`. Derive backend URLs at runtime from `window.location.hostname` + port instead of hardcoding domains.

**Why:** A hardcoded portless BACKEND_URL sent every browser API call to the Vite server (404 + HTML), silently killing the Nango OAuth flow before any SDK code ran. Days were lost fixing SDK invocation code that was never reached, because backend verification was only ever done via `http://localhost:8000` from inside the container — never via the URL the browser actually uses. The container cannot reach the public dev domain, which hid the mismatch.

**How to apply:**
- When a frontend-to-backend call "does nothing," first replay the exact browser request against the port the public URL actually routes to (check `.replit`), before touching downstream code.
- Instrument click handlers with an entry-point log BEFORE the first `await`; otherwise "no console output" cannot distinguish "handler never fired" from "fetch hung/failed."
- Surface fetch errors in the UI, never only in a silent catch.
- Known follow-up: production (Autoscale) exposes a single external port, so `:8000` URLs break when deployed; backend must be served same-origin (proxy) in production, and the deploy run command must actually start the backend.
