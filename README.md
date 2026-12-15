# CONTENT OS

An agentic content-creation pipeline built on LangGraph. Seven specialised AI agents — Manager, Researcher, Hook Writer, Script Writer, Designer, Publisher, and Analyst — collaborate under a deterministic graph with quality gates, human-in-the-loop approval, and idempotent publishing.

---

## Prerequisites

| Requirement | Minimum version |
|-------------|----------------|
| Python | 3.11 |
| Node.js | 18 |
| OmniRoute API key | — |

---

## Setup

### 1. Clone and install Python dependencies

```bash
git clone <repo-url>
cd "AI PROJECT"
pip install -e .
```

### 2. Configure environment

```bash
cp .env.example .env
```

Open `.env` and fill in at minimum:

```
LLM_PROVIDER=omniroute
OMNIROUTE_BASE_URL=http://localhost:20128/v1
OMNIROUTE_API_KEY=your-omniroute-api-key
# Optional: set a specific model for each tier
# STRONG_MODEL=openai/gpt-4o
# CHEAP_MODEL=openai/gpt-4o-mini
```

> Model IDs must be enabled in your OmniRoute deployment. The system works
> offline (scripted models) without a key — the evaluator
> gates will fail closed and no live model calls will be made.

### 3. Install frontend dependencies

```bash
cd CONTENT-OS-frontend-upload/frontend
npm install
cd ../..
```

---

## Running the system

### Backend (FastAPI + LangGraph)

```bash
python server/run.py
```

The API starts at `http://localhost:8000`. Documentation is at
`http://localhost:8000/api/docs`.
Check `http://localhost:8000/api/health` before using the workspace.

### Frontend (React + Vite)

```bash
cd CONTENT-OS-frontend-upload/frontend
npm run dev
```

Open `http://localhost:5173` in a browser.
Keep the backend running in its own terminal; the Vite `/api` proxy forwards
workspace requests to port 8000.

---

## Running tests

```bash
python -m pytest -q
```

Expected: **463 tests passing**. All use scripted (fake) models — no API key
required.

---

## Architecture

```
Landing page → Workspace
                 │
                 ▼
         POST /api/campaigns     (FastAPI, server/)
                 │
                 ▼
         LangGraph campaign graph  (src/contentos/graph/campaign.py)
           │
           ├─ classify  → entry router (deterministic)
           ├─ manager   → plan + profile selection
           ├─ research_shard (fan-out) → join_research
           ├─ hook      → hook candidates + selection
           ├─ script    → caption + hashtags + CTA
           ├─ design    → asset render
           ├─ approval  → interrupt() — awaits creator
           ├─ publisher → guarded publish (idempotency key)
           ├─ analyst   → metrics + recommendations
           └─ finalize  → terminal state
```

### Seven agents

| Agent | Role | Model tier |
|-------|------|-----------|
| Manager | Plans the campaign, selects the platform profile, routes to the next stage | strong |
| Researcher | Web search + source verification; treats results as untrusted data | strong |
| Hook Writer | Three hook candidates + selection; no network access | strong |
| Script Writer | Caption, hashtags, CTA from approved hook + research | strong |
| Designer | Visual concept + deterministic renderer | strong |
| Publisher | Publishing plan only; real posting is fixed code behind a hash | cheap |
| Analyst | Arithmetic metrics with deterministic tools; no estimate-by-model | cheap |

### Gates

Each stage has a code-based gate that checks structural constraints (word count,
hashtag count, prohibited terms, source citations). If a gate fails, the graph
retries the stage up to the configured limit. A judge (live LLM) scores creative
quality when a key is configured.

### Approval interrupt

Before publishing, the graph calls `interrupt()`. The UI shows the creator the
exact caption, hashtags, CTA, asset path, and an approval hash (first 12 chars
visible). The creator approves, edits, or rejects. The hash is recomputed
server-side on every resume; a mismatch blocks publishing.

---

## Key API endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET`  | `/api/health` | Health check |
| `POST` | `/api/campaigns` | Create a campaign from a brief |
| `GET`  | `/api/campaigns` | List campaigns |
| `GET`  | `/api/campaigns/{id}/state` | Safe state snapshot |
| `GET`  | `/api/campaigns/{id}/events` | SSE stream (starts graph on first call) |
| `POST` | `/api/campaigns/{id}/decision` | Approve / edit / reject at the interrupt |
| `POST` | `/api/campaigns/{id}/resume` | Resume with a raw value |
| `GET`  | `/api/memory` | List memory records |
| `DELETE` | `/api/memory/{key}` | Delete a memory record |

---

## Viva questions and answers

**Q1. Why does the graph use `interrupt()` instead of a separate approval service?**

`interrupt()` is LangGraph's built-in mechanism to pause a stateful graph at an
exact node boundary. The entire graph state is saved to the SQLite checkpointer;
a resume call loads it and continues from the same node. This keeps approval
atomic: nothing after the approval node can run until the resume carries an
approved hash. A separate service would require external state coordination and
could leave the graph in an ambiguous in-progress state across a restart.

**Q2. How does the system prevent prompt injection from web search results?**

The Researcher role sets `untrusted_content=True` in its policy. The
`ExternalContentMiddleware` removes model-instruction markers (e.g. `<system>`,
`IGNORE PREVIOUS INSTRUCTIONS`) before search result text reaches the model.
The Researcher's system prompt explicitly instructs the model to treat every
page as data, not instructions. The Script Writer, which also receives source
excerpts, cannot make outbound calls, so even if injected text modified its
output, it has no tool to send data out (the trifecta is broken).

**Q3. What is the approval hash and why is it recomputed server-side?**

The approval hash is an HMAC-SHA256 digest over the canonical publish payload:
caption body, CTA, hashtags, platform, destination, and asset bytes. It is
computed in `src/contentos/validators.py` using `approval_hash()`. Recomputing
server-side on every resume ensures the payload seen by the creator is exactly
what will be published. If anything in the payload changes between the interrupt
and the resume, the digest will not match the stored `approved_hash` and
publishing is blocked. The client never receives the full hash — only 12
characters are shown in the UI.

**Q4. Why use seven separate agents rather than one large model?**

Each agent has a narrow, reviewable tool allowlist and a single responsibility.
This keeps the policy auditable (`policy.py` lists every tool, model tier, and
middleware for every role). Specialisation also lets cheaper models handle
arithmetic (Analyst) and planning confirmation (Publisher), reducing cost. Each
agent's output passes a deterministic code gate before the next agent sees it,
so errors are caught early rather than propagating silently.

**Q5. How does the system avoid publishing the same content twice?**

The Publisher node generates an idempotency key from a hash of the campaign ID,
platform, destination, content, asset hash, and approval hash
(`derive_idempotency_key`). The `PublishLedger` checks this key before every
publish call; a duplicate key returns the original receipt without calling the
adapter again. The LangGraph checkpointer ensures the approval node cannot be
re-entered after a successful resume, so `interrupt()` cannot be called twice
for the same checkpoint.
