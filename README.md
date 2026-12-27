# AETHER

**Autonomous Intelligence & Research Operating System** — a modular, local-first multi-agent AI platform built for Apple Silicon (16 GB unified memory) and cloud-ready deployment.

## Current Features (`0.5.0`)
- **AI Chat** — General-purpose assistant with persistent conversation history, delete support, and live model selector.
- **Agent Studio** — LangGraph 6-agent workflow (Planner → Supervisor → Executor → Analyzer → Critic → Writer) with iteration/time budgets, real-time event timeline, and token tracking.
- **Knowledge Base (Hybrid RAG)** — Upload PDF, TXT, Markdown, DOCX, or CSV files; chunk with page numbers; embed via Ollama (`nomic-embed-text`) or hosted OpenAI-compatible API (`gemini-embedding-001`); retrieve with FAISS + BM25 + RRF fusion and inline citations.
- **Research Engine & Project Memory** — Generates search queries, collects permitted web sources (Tavily or DuckDuckGo HTML fallback) and local Knowledge Base evidence, verifies claims (`supported` / `partially_supported` / `unverified`), never fabricates citations, and stores persistent memory notes.
- **Knowledge Graph** — Extracts deduplicated entities and relationships into SQLite/PostgreSQL with an interactive SVG explorer.
- **Analytics** — Real live counts, agent duration, token totals, and claim verification stats.
- **Settings** — Read-only runtime configuration summary (never exposes API keys).

## Requirements (Local Development)
- macOS (Apple Silicon optimized)
- Python `3.11+` (`3.12` tested)
- Node.js `20+` (`22 LTS` tested)
- Ollama (native macOS app, no Docker needed)

## 1. Local Development Setup

### Start the Backend (`apps/api`)
```bash
cd apps/api
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Download local models with Ollama:
```bash
ollama pull qwen3.5:4b
ollama pull nomic-embed-text
```

Run the API:
```bash
uvicorn app.main:app --reload --port 8000
```
API docs: http://localhost:8000/docs  
Health check: http://localhost:8000/health

### Start the Frontend (`apps/web`)
In a second terminal:
```bash
cd apps/web
npm install
cp .env.local.example .env.local
npm run dev
```
Open http://localhost:3000.

## 2. Running Tests
```bash
cd apps/api
.venv/bin/pytest -v
```

Frontend production build check:
```bash
cd apps/web
npm run build
```

## 3. Cloud Deployment Guide (Beginner-Friendly, Free Tiers)

> **Important Security Notice:** Before sharing your public link widely, implement authentication and rate limiting as outlined in [AUTH_AND_SECURITY_DESIGN.md](AUTH_AND_SECURITY_DESIGN.md). Never paste API keys into GitHub, frontend code, or chat.

Render cannot connect to Ollama on your MacBook. In production, AETHER uses:
- **GitHub** — stores your code (use a **private** repository).
- **Supabase (Free Tier)** — hosted PostgreSQL database.
- **Render (Free Tier)** — hosts the FastAPI backend (`apps/api`) using `render.yaml`.
- **Vercel (Free Tier)** — hosts the Next.js frontend (`apps/web`).
- **Google AI Studio (Gemini API)** — hosted chat (`gemini-2.5-flash`) and embeddings (`gemini-embedding-001`) via Gemini's OpenAI-compatible endpoint *(free tier has RPM/RPD limits)*.

### Render Environment Variables (`apps/api`)
Paste secret values **only** in the Render Dashboard:

| Variable | Value |
|---|---|
| `AETHER_ENV` | `production` |
| `AETHER_DATABASE_URL` | Your Supabase PostgreSQL URL (`postgresql+asyncpg://...`) |
| `AETHER_CORS_ORIGINS` | Your exact Vercel URL (e.g. `https://your-app.vercel.app`, no trailing slash) |
| `AETHER_MODEL` | `openai:gemini-2.5-flash` |
| `AETHER_OPENAI_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai` |
| `AETHER_OPENAI_MODEL` | `gemini-2.5-flash` |
| `AETHER_OPENAI_API_KEY` | Your Google AI Studio API key *(secret)* |
| `AETHER_EMBEDDING_PROVIDER` | `openai_compatible` |
| `AETHER_OPENAI_EMBEDDING_MODEL` | `gemini-embedding-001` |
| `AETHER_TAVILY_API_KEY` | Optional Tavily key for Research Mode *(secret)* |

### Vercel Environment Variables (`apps/web`)
| Variable | Value |
|---|---|
| `NEXT_PUBLIC_API_URL` | Your Render backend URL (e.g. `https://aether-api.onrender.com`) |

### Free-Tier Caveats
- Render free web services sleep after inactivity (first request after sleep takes ~30–60s).
- Render free disk is ephemeral (uploaded raw files disappear on restart; chunk text and embeddings stay safe in Supabase PostgreSQL).
- Google AI Studio free tier has rate limits; exceeding them returns HTTP `429`.

## Voice Status

| Provider | Model | Status | Notes |
|---|---|---|---|
| **Gemini Live** | `models/gemini-3.8-live` | Implemented & live-tested | Default provider (`AETHER_GEMINI_API_KEY` required on backend, never exposed to client). |
| **OpenAI Realtime** | `gpt-realtime-2.1` | Coming soon (listed only) | No transport adapter implemented yet; disabled in UI and rejected by `WS /api/v1/voice/live`. |
| **Sarvam AI** | `saaras:v4` + `bulbul:v4-flash` | Coming soon (listed only) | No STT/TTS transport adapter implemented yet; disabled in UI and rejected by `WS /api/v1/voice/live`. |
| **Local Whisper + Local TTS** | `whisper-small + browser-tts` | Coming soon (listed only) | Slower local fallback planned; no runner/transport adapter implemented yet. Disabled in UI and rejected by `WS /api/v1/voice/live`. |

### Live Test Results (`models/gemini-3.8-live`)
- **English TTFA:** `1600 ms` *(target: `< 1500 ms`)*
- **Hindi TTFA:** `1600 ms` *(target: `< 1500 ms`)*
- **Hinglish TTFA:** `1600 ms` *(target: `< 1500 ms`)*
- **Barge-in:** pass
- **Agent task and stop:** pass

## Key Documentation
- [PHASE6_STATUS.md](PHASE6_STATUS.md) — Current deployment readiness inspection.
- [AUTH_AND_SECURITY_DESIGN.md](AUTH_AND_SECURITY_DESIGN.md) — Auth, per-user data isolation, and rate-limiting plan.
