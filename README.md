# AETHER

Speak in Hindi, English, or Hinglish, and watch a team of agents do the work, with sources.

**Live app:** https://aether-ai-lac-alpha.vercel.app *(3D Core stage: `/stage`)*  
**Backend health:** https://aether-api-kjlr.onrender.com/health

## Architecture

```mermaid
flowchart LR
  UI["Next.js 15 Frontend\n(Talk, Chat, /stage 3D Core + 2D fallback)"]
  API["FastAPI Backend\n(JWT + RBAC + Rate Limiting)"]
  GW["Model Gateway\n(Per-user BYOK for Chat/Agents/Research)"]
  AG["LangGraph 6-Agent Engine\n(Planner -> Supervisor -> Executor -> Analyzer -> Critic -> Writer)"]
  RAG["Hybrid RAG & Research\n(FAISS + BM25 Devanagari/Latin + RRF)"]
  VOICE["Gemini Live WS Relay\n(models/gemini-3.8-live)"]
  DB[("SQLite (dev) /\nSupabase PostgreSQL (prod)")]

  UI -->|REST + SSE| API
  UI -->|WebSocket| VOICE
  API --> GW
  API --> AG
  API --> RAG
  API --> VOICE
  AG --> GW
  RAG --> GW
  API --> DB
```

## Key Features (`0.6.0`)
- **AI Chat** — General-purpose assistant with persistent conversations, history, and model selection.
- **3D Core Stage (`/stage`)** — Lazy-loaded React Three Fiber + drei Core reacting to `idle` / `listening` / `thinking` / `speaking` and real audio levels (saffron `#FFA63D` only while the user speaks), orbiting agent nodes driven by real SSE events, click/keyboard inspector, manual **Use 2D** toggle, and `prefers-reduced-motion` support.
- **Agent Studio** — LangGraph 6-agent workflow (`planner`, `supervisor`, `executor`, `analyzer`, `critic`, `writer`) with real SSE event streaming, **bounded read-only tool calling** (`kb_search` scoped to the logged-in user + `web_search`), prompt-injection delimiters (`<untrusted_tool_output>`), per-task tool-call cap (`3` default), timeouts (`15s`), guaranteed `## Sources` citations, cancel/retry/approve lifecycle, budgets, and token tracking.
  - **Tool-calling model support:** Works with all BYOK providers via structured JSON dispatch (`gemini`, `openai`, `anthropic`, `deepseek`, `mistral`, `groq`, `openrouter`, `together`, `custom`). Small local Ollama models (`<4B`) or prose-only models may emit invalid JSON and gracefully fall back to reasoning-only without crashing.
  - **Web search provider:** Tavily free tier (`1,000` searches/mo via `AETHER_TAVILY_API_KEY`; `$0.008`/credit pay-as-you-go) with DuckDuckGo HTML fallback (`$0`, anti-bot aware).
- **Knowledge Base (Hybrid RAG)** — Upload PDF, TXT, Markdown, DOCX, CSV, or code files, or ingest web URLs (with SSRF guard); chunk with page numbers; retrieve via FAISS + Devanagari/Latin BM25 + RRF fusion with source citations.
- **Research Studio & Memory** — Generates queries, collects permitted web sources (Tavily or DuckDuckGo fallback) and local KB evidence, verifies claims, and stores persistent per-user memory notes.
- **Knowledge Graph & Analytics** — Entity/relationship extraction into SQLite/PostgreSQL with an interactive graph explorer and real usage/token analytics.
- **Model Hub (BYOK) & Auth** — JWT + rotating refresh sessions, 4-role RBAC (`owner`, `admin`, `member`, `viewer`), Fernet-encrypted per-user API keys at rest.

## API Key Scope (BYOK vs Server Keys)
- **Per-user BYOK keys** *(encrypted in Model Hub; no silent fallback to server keys)*: **Chat**, **Agents**, and **Research**.
  - Users without a saved key for a hosted provider receive HTTP `503` / `ModelUnavailable` prompting them to add their key in Model Hub.
  - Local Ollama models (`qwen3.5:4b`, `ollama:*`) require no API key.
  - Any `openai:gemini*` model resolves to the user's saved `gemini` BYOK key.
- **Server/global environment keys** *(not yet migrated to BYOK)*: **Voice** (`AETHER_GEMINI_API_KEY`), **Embeddings** (`AETHER_OPENAI_API_KEY` when `AETHER_EMBEDDING_PROVIDER=openai_compatible`), **RAG Q&A**, and **Knowledge Graph extraction**.

## Voice Status

| Provider | Model | Status | Notes |
|---|---|---|---|
| **Gemini Live** | `models/gemini-3.8-live` | Implemented & live-tested | Active provider shown in UI (`AETHER_GEMINI_API_KEY` required on backend, never exposed to client). Uses typed `realtimeInput.audio` + `audioStreamEnd`. |
| **OpenAI Realtime** | `gpt-realtime-2.1` | Backend adapter only (untested) | Route exists (`WS /api/v1/voice/openai/live`), hidden from UI dropdown until real-mic verified. |
| **Sarvam AI** | `saaras:v4` + `bulbul:v4-flash` | Backend adapter only (untested) | Route exists (`WS /api/v1/voice/sarvam/live`), hidden from UI dropdown until real-mic verified. |
| **Local Whisper + Local TTS** | `whisper-small + browser-tts` | Backend adapter only (untested) | Route exists (`WS /api/v1/voice/local/live`), hidden from UI dropdown until real-mic verified. |

### Measured Live Test Results (`models/gemini-3.8-live`)
- **English TTFA:** `1600 ms` *(target: `< 1500 ms`)*
- **Hindi TTFA:** `1600 ms` *(target: `< 1500 ms`)*
- **Hinglish TTFA:** `1600 ms` *(target: `< 1500 ms`)*
- **Barge-in:** pass
- **Agent task and stop:** pass

## Bilingual RAG Evaluation (`eval/latest_scores.json`)
Evaluated on **30 questions** using retriever `bm25_devanagari_latin_v1`:

| Language | Questions | Hit@1 | Hit@3 | MRR |
|---|---:|---:|---:|---:|
| **Overall** | 30 | `0.9333` | `1.0` | `0.9667` |
| English (`en`) | 15 | `0.8667` | `1.0` | `0.9333` |
| Hindi (`hi`) | 10 | `1.0` | `1.0` | `1.0` |
| Hinglish (`hinglish`) | 5 | `1.0` | `1.0` | `1.0` |

Re-run with:
```bash
apps/api/.venv/bin/python eval/run_rag_eval.py
```

## Local Development Setup

### Requirements
- Python `3.12` (tested)
- Node.js `22 LTS` (tested)
- Ollama (native app for local models on macOS Apple Silicon; do not run Ollama in Docker)

### Backend (`apps/api`)
```bash
cd apps/api
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Optional: add AETHER_GEMINI_API_KEY in apps/api/.env for Gemini Live voice
uvicorn app.main:app --reload --port 8000
```
API docs: http://localhost:8000/docs  
Health check: http://localhost:8000/health

Optional local models:
```bash
ollama pull qwen3.5:4b
ollama pull nomic-embed-text
```

### Frontend (`apps/web`)
```bash
cd apps/web
npm install
cp .env.local.example .env.local
npm run dev
```
Open http://localhost:3000 (or http://localhost:3000/stage for the 3D Core stage).

### Tests & Build
```bash
# Backend tests (no real API keys required)
cd apps/api
.venv/bin/pytest -q

# Frontend production build
cd apps/web
npm run build
```

## Deployment (Free Tiers)
- **Database:** Supabase PostgreSQL (`AETHER_DATABASE_URL` = `postgresql+asyncpg://...`, persists across Render redeploys)
- **Backend:** Render (`render.yaml`, `AETHER_ENCRYPTION_KEY` generated once and kept across normal redeploys)
- **Frontend:** Vercel (`NEXT_PUBLIC_API_URL` set to your Render backend URL)

Never commit `.env` files, API keys, database files, or private credentials. Set secrets only in Render/Vercel dashboards.

## Key Documentation
- [PHASE6_STATUS.md](PHASE6_STATUS.md) — Deployment readiness inspection.
- [AUTH_AND_SECURITY_DESIGN.md](AUTH_AND_SECURITY_DESIGN.md) — Auth, per-user data isolation, and rate-limiting design.
- [SECURITY.md](SECURITY.md) — Security controls and vulnerability reporting policy.
- [docs/AETHER_ARCHITECTURE_AUDIT.md](docs/AETHER_ARCHITECTURE_AUDIT.md) — Architecture audit and roadmap.

## Security Highlights
- **First-party cookie auth:** Next.js rewrites proxy `/api/v1/:path*` so the `HttpOnly; Secure; SameSite=None` refresh cookie is first-party (no JWTs or refresh tokens stored in `localStorage`).
- **CSRF protection:** Cookie-authenticated `/refresh` and `/logout` validate `Origin` (or `Referer`) against `AETHER_CORS_ORIGINS` in production.
- **SSRF defense-in-depth:** Blocks private, loopback, link-local, reserved, multicast, unspecified, CGNAT, IPv4-mapped IPv6, and cloud metadata endpoints, pins validated IPs with TLS SNI, and disables outbound HTTP redirects.
- **Automated tests:** `100` passing backend `pytest` tests (auth, RBAC, BYOK isolation, SSRF, CSRF, agents, RAG, voice) plus TypeScript and Next.js build checks in GitHub Actions.
