# AETHER — Phase 6 Deployment Readiness Report

**Inspection Date:** 2026-12-27  
**Project Version:** `0.5.0`  
**Status:** Working locally on your MacBook. **Not ready for public deployment yet** until the items in Section 4 are completed.

> No working code was modified or deleted during this inspection, and nothing was deployed.

---

## 1. What Has Already Been Built?

AETHER is organized as a clean two-part app (a **frontend** you see in the browser and a **backend** that talks to the AI and database):

- **Frontend (`apps/web`)** — Built with Next.js 15, React 19, and TypeScript.
  - Adaptive dark/light theme with 7 working screens:
    1. **AI Chat** — General chat, conversation history, delete chat, live model selector.
    2. **Agent Studio** — Launch multi-agent tasks, set max iterations, watch live execution steps, tokens, and final report.
    3. **Research** — Ask research questions, see generated queries, verified claims, source links, and **Project Memory** notes.
    4. **Knowledge Base** — Upload documents (PDF, TXT, Markdown, DOCX, CSV), ask grounded questions with citations, or run hybrid search.
    5. **Knowledge Graph** — Extract entities & relationships from indexed documents and view them as an interactive SVG diagram.
    6. **Analytics** — Live counts from your database (no fake numbers).
    7. **Settings** — Read-only view of server settings (never shows API keys).
- **Backend (`apps/api`)** — Built with Python 3.12, FastAPI, Pydantic, SQLAlchemy (async), and LangGraph.
  - **Model Gateway** (`app/services/model_gateway.py`): Supports local **Ollama** and an optional **OpenAI-compatible** hosted provider, with retries, timeouts, fallback model, and token counting.
  - **Multi-Agent Engine** (`app/agents/`): 6-agent LangGraph workflow (Planner → Supervisor → Executor → Analyzer → Critic → Writer) with iteration/time budgets and database checkpoints.
  - **Hybrid RAG Engine** (`app/services/rag/`): Document validation, extraction (with PDF page numbers), chunking, Ollama embeddings, FAISS vector search, BM25 keyword search, RRF fusion, and citations.
  - **Research Engine** (`app/services/research/`): Query planning, permitted web search (optional Tavily key or DuckDuckGo HTML fallback), Knowledge Base fallback, claim verification, and honest `no_sources` reporting.
  - **Database** (`app/database.py`): 11 relational tables (conversations, messages, agent tasks/events, documents/chunks, research runs/sources/claims, memory notes, knowledge entities/relations). Uses SQLite locally and is structured to work with PostgreSQL later.

---

## 2. What Is Working? (Actually Tested)

Every check below was run live during this inspection:

| Check | Result | Details |
|---|---|---|
| Backend Automated Tests | **PASSED** | `pytest -v` → **17 passed, 0 failed** (`0.41s`) covering health, chat, model gateway, LangGraph agents, RAG, research, memory, graph, analytics, and system info. |
| Frontend Production Build | **PASSED** | `npm run build` → succeeded in `488ms` with zero TypeScript or lint errors. |
| Live Backend API | **RUNNING** | `GET http://127.0.0.1:8000/health` → `200 OK` (`version: "0.5.0"`). |
| Live Frontend UI | **RUNNING** | `GET http://localhost:3000` → `HTTP 200`. |
| Local AI Model Connection | **CONNECTED** | `GET /api/v1/models` returned real Ollama models: `qwen3.5:4b` (`3.7 GB`) and `nomic-embed-text:latest` (`0.26 GB`). |
| Database (Local SQLite) | **WORKING** | `apps/api/aether.db` stores real conversations, agent runs, documents, research runs, and graph data. |
| Secret Safety Check | **PASSED** | `GET /api/v1/system/info` hides all API keys; no keys exist in frontend files (`apps/web`). |

### API Endpoints Verified
- `GET /health`
- `GET /api/v1/models`
- `GET/POST /api/v1/conversations`, `GET /api/v1/conversations/{id}/messages`, `DELETE /api/v1/conversations/{id}`, `POST /api/v1/chat`
- `GET/POST /api/v1/agents/tasks`, `GET /api/v1/agents/tasks/{id}`, `GET /api/v1/agents/tasks/{id}/events`
- `GET/POST /api/v1/documents`, `DELETE /api/v1/documents/{id}`, `POST /api/v1/knowledge/search`, `POST /api/v1/knowledge/ask`
- `GET/POST /api/v1/research/runs`, `GET /api/v1/research/runs/{id}`
- `GET/POST /api/v1/memory`, `DELETE /api/v1/memory/{id}`
- `GET /api/v1/graph`, `POST /api/v1/graph/extract`
- `GET /api/v1/analytics`
- `GET /api/v1/system/info`

---

## 3. What Is Incomplete?

1. **No user login / authentication** — There is currently no user sign-up, login, or per-user data isolation. Anyone with a public URL would see the same workspace.
2. **No rate limiting** — Public visitors could spam expensive AI requests.
3. **No Git repository yet** — `git status` shows the folder is not initialized with Git (`not a git repository`).
4. **No cloud deployment files** — There is no `render.yaml` / Render start command config or production environment checklist yet.
5. **No hosted AI provider configured yet** — `openai_configured: false` (currently using local Ollama on your MacBook).
6. **Embeddings are local-only** — `apps/api/app/services/rag/embeddings.py` only connects to local Ollama (`/api/embed`), not a hosted embedding API.
7. **Live web search key not set** — `tavily_configured: false` (falls back to DuckDuckGo HTML, which returned `unavailable` during testing).
8. **Outdated README** — `README.md` still describes `0.1` instead of `0.5`.

---

## 4. What Needs to Be Fixed Before Public Deployment?

These are the exact steps to make AETHER safe and working on the internet:

1. **Protect uploaded files in `.gitignore` (Quick fix)**
   - Right now, `.gitignore` ignores `.env` and `*.db`, but does **not** ignore `apps/api/data/`. We should add `apps/api/data/` so uploaded documents never get pushed to GitHub.
2. **Add PostgreSQL driver to `apps/api/requirements.txt` (Quick fix)**
   - To connect to Supabase PostgreSQL in production, we need `asyncpg` in `requirements.txt`.
3. **Connect a hosted AI model provider (Important)**
   - **Why:** A server on Render cannot reach Ollama running on your MacBook.
   - **How:** Set `AETHER_OPENAI_BASE_URL`, `AETHER_OPENAI_API_KEY`, and `AETHER_OPENAI_MODEL` in Render's environment settings (never in GitHub or the frontend) using a free-tier OpenAI-compatible provider (subject to its rate limits and quotas).
4. **Decide how to handle Knowledge Base embeddings in production**
   - On Render, local Ollama won't be running, so Knowledge Base upload/search will return `503` until we add a hosted embedding option to `embeddings.py` (or keep RAG for local MacBook use initially).
5. **Add basic security before sharing publicly (Important)**
   - Add authentication (or a server-side access gate for a private demo) and basic rate limiting.
   - Set `AETHER_CORS_ORIGINS` on Render to your exact Vercel URL (not `*`).
6. **Handle Render's temporary disk**
   - Render's free tier deletes uploaded files on restart. Document metadata and chunks stay safe in Supabase PostgreSQL, while raw uploaded files need cloud storage (like Supabase Storage) later if you want downloads to persist.
7. **Initialize Git and make your first commit**
   - So GitHub, Vercel, and Render can pull your code automatically.

---

## 5. Your Free-Tier Services (All Accounts Ready!)

You already have accounts on all 5 required services (note: free tiers have usage limits, sleep timers, and quotas — no purchase required):

| Service | Role in Simple Terms | Status |
|---|---|---|
| **GitHub** | Stores your code safely online and connects it to Vercel & Render. | Account ready (Git not initialized locally yet) |
| **Supabase** | Hosted PostgreSQL database (replaces local `aether.db` so data persists online). | Account ready (`asyncpg` driver still needed) |
| **Render** | Hosts the Python FastAPI backend (`apps/api`). Note: free web services sleep after inactivity. | Account ready (`render.yaml` not created yet) |
| **Vercel** | Hosts the Next.js frontend website (`apps/web`) with a public `https://` URL. | Account ready |
| **Google AI Studio (Gemini)** | Answers AI prompts from Render using Gemini's OpenAI-compatible API *(free tier has rate limits/quotas)*. | Account ready (`openai_configured: false` locally) |
| **Tavily** *(optional)* | Improves live web search quality in Research Mode. | Optional |

### Gemini vs. Ollama Check
- **Local (your MacBook):** Ollama (`qwen3.5:4b` + `nomic-embed-text`) is connected and working.
- **Cloud (Render):** Our existing [model_gateway.py](file:///Users/soham_1901/Downloads/aether/apps/api/app/services/model_gateway.py) already supports **Google AI Studio (Gemini)** through its OpenAI-compatible endpoint — **no code rewrite needed for chat & agents**:
  - `AETHER_OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai`
  - `AETHER_OPENAI_MODEL=gemini-3.5-flash-lite` *(or whichever free-tier Gemini model is enabled in your AI Studio)*
  - `AETHER_MODEL=openai:gemini-3.5-flash-lite` *(tells Render to use Gemini instead of Ollama)*
  - `AETHER_OPENAI_API_KEY` *(paste ONLY into Render's dashboard — never in chat or GitHub)*
- **Embeddings note:** `apps/api/app/services/rag/embeddings.py` still only calls local Ollama (`/api/embed`). To make Knowledge Base upload/search work on Render too, we can add a Gemini embeddings option during Phase 6 prep.

---

## Suggested Step-by-Step Beginner Order

1. **Step 1 (Local prep — I will do this for you once you say "go"):**
   - Add `apps/api/data/` to `.gitignore` (protects uploaded files).
   - Add `asyncpg` to `apps/api/requirements.txt` (enables Supabase PostgreSQL).
   - Create `render.yaml` (tells Render how to build and start `apps/api`).
   - Optionally add a simple **access passcode / API key gate** + **Gemini embeddings** support so your public site is protected and RAG works online.
   - Update `README.md` with clear Phase 6 deployment instructions.
2. **Step 2:** Initialize Git and push AETHER to a **private** GitHub repository.
3. **Step 3:** Create a free Supabase project and copy its PostgreSQL connection string into Render.
4. **Step 4:** Create a free Render Web Service from your GitHub repo and paste your Supabase URL + Gemini API key into Render's **Environment Variables** dashboard.
5. **Step 5:** Deploy `apps/web` on Vercel and set `NEXT_PUBLIC_API_URL` to your Render URL.
6. **Step 6:** Set `AETHER_CORS_ORIGINS` on Render to your exact Vercel URL, then test the live site end to end!
