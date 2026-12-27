# AETHER — Complete Architecture Audit & MAP Reference Comparison

**Audit Date:** 2026-12-27  
**AETHER Repository:** `https://github.com/sohamtaralkar01/aether-ai`  
- Branch: `main`  
- Commit SHA: `d0a46db9bd8047d41d9d79b7309a3c923a3594ce`  
- Version: `0.5.0`  
- Production Frontend: `https://aether-ai-lac-alpha.vercel.app/`  
- Production Backend: `https://aether-api-kjlr.onrender.com`  

**MAP Reference Repository:** `https://github.com/Yad4o/MAP.git`  
- Local Reference Path: `/tmp/MAP-reference` (outside AETHER repo; never committed)  
- Branch: `main`  
- Commit SHA: `2cb59e351f79ce00829adabb8eaf5fdb367f8cab`  
- License Note: README displays an MIT License badge (`LICENSE` file was not present in the root directory of the shallow clone). AETHER will be authored independently as original code without copying MAP files.

> **Audit Scope:** Read-only inspection. No application code was rewritten or deleted during Phase 1.

---

## 1. Existing Working Features (AETHER `0.5.0`)

Verified via automated tests (`25/25 passed`) and live local/production checks:

1. **General AI Chat** (`apps/api/app/routers/chat.py`):
   - Create/list/delete conversations, message history, model selection per request.
   - Persisted in SQLite (local) and Supabase PostgreSQL (production).
2. **Model Gateway** (`apps/api/app/services/model_gateway.py`):
   - Supports local **Ollama** (`qwen3.5:4b` default locally) and **OpenAI-compatible** hosted APIs (Google Gemini `gemini-2.5-flash` in production).
   - Retries with exponential backoff, timeout handling, fallback model, token usage (`prompt_tokens`, `completion_tokens`), and latency tracking.
   - Live model discovery via Ollama `/api/tags`.
3. **LangGraph Multi-Agent Engine** (`apps/api/app/agents/graph.py`, `state.py`):
   - 6-agent `StateGraph`: **Planner → Supervisor → Executor → Analyzer → Critic → Writer**.
   - Typed state, Pydantic JSON extraction with fallback, iteration & time budgets, serialized lock (16 GB Apple Silicon friendly), persisted `agent_tasks` and `agent_events`.
4. **Hybrid RAG Engine** (`apps/api/app/services/rag/`):
   - Supports `PDF` (with page numbers), `TXT`, `Markdown`, `DOCX`, `CSV`.
   - File validation, filename sanitization, overlapping chunking, Ollama (`nomic-embed-text`) and OpenAI-compatible (`gemini-embedding-001`) embedding adapters.
   - FAISS `IndexFlatIP` cosine similarity + pure-Python BM25 + Reciprocal Rank Fusion (RRF) + term-coverage reranking + grounded inline citations.
5. **Research Engine & Project Memory** (`apps/api/app/services/research/`):
   - Query generation, Tavily (optional) / DuckDuckGo HTML fallback, Knowledge Base evidence fallback, claim verification (`supported`, `partially_supported`, `unverified`), honest `no_sources` reporting.
   - Memory notes CRUD (`GET/POST/DELETE /api/v1/memory`).
6. **Knowledge Graph** (`apps/api/app/services/graph_extractor.py`):
   - Entity & relationship extraction from indexed documents, normalized-name deduplication, interactive SVG visualization.
7. **Analytics & System Info** (`apps/api/app/routers/platform.py`):
   - Real SQL aggregates across conversations, messages, agent tasks, tokens, documents, research runs, claims, graph entities/relations, and memory notes.
   - Read-only `/api/v1/system/info` (no secrets exposed).
8. **Basic Authentication, Isolation & Rate Limiting**:
   - `scrypt` password hashing with random per-user salt.
   - HS256 JWT access tokens (`POST /api/v1/auth/register`, `login`, `GET /api/v1/auth/me`).
   - `user_id` ownership filtering across all routers (`404` on cross-user access).
   - Sliding-window in-memory rate limiter (`429 Too Many Requests` + `Retry-After`).
   - Production CORS wildcard stripping.
9. **PostgreSQL Compatibility Fix (`d0a46db`)**:
   - `normalize_database_url()` converts `postgres://` / `postgresql://` → `postgresql+asyncpg://`.
   - `statement_cache_size=0` for Supabase pooler compatibility.
   - `_ensure_user_id_columns()` uses `inspect()` to prevent PostgreSQL aborted transactions (`f405`).
10. **Adaptive Light/Dark UI** (`apps/web/app/page.tsx`):
    - Single-page Next.js 15 app with 7 views (AI Chat, Agent Studio, Research, Knowledge Base, Knowledge Graph, Analytics, Settings) and sign-in/register modal.

---

## 2. Partially Implemented Features

1. **Authentication UX & Lifecycle**:
   - Frontend still shows a **"Continue local"** button in the sign-in modal when `auth_required` is `false`, and briefly renders the workspace before `/api/v1/auth/me` resolves (dashboard flash / initial auth delay).
   - Missing refresh token rotation, server-side session revocation (`sessions` table), password reset, email verification, and RBAC.
2. **Multi-LLM Provider Hub**:
   - Backend currently supports only **2** adapter types (`ollama` and a single global `openai_compatible` config via env vars).
   - Users cannot add their own provider API keys, test connections, discover remote models, or configure per-agent/per-conversation/per-workspace routing.
3. **Environment-Aware Gemini + Qwen Visibility**:
   - Topbar model dropdown shows whatever `/api/v1/models` returns — it does not show distinct Gemini + Qwen status badges with live latency and availability checks.
4. **Agent Orchestration**:
   - Sequential-only execution (no parallel step execution), no cancel/pause/resume endpoints, no human approval gate, no per-agent model selection, no custom user-defined agents, and no SSE token streaming.
5. **AI Chat Workspace**:
   - No streaming responses, no conversation search, no message edit/regenerate, no markdown/code-block renderer, no conversation export, no file attachment directly in chat.
6. **Knowledge Base / RAG**:
   - Render free disk is ephemeral (raw uploaded files reset on restart; chunk text + embeddings remain in PostgreSQL).
   - No document collections or background ingestion progress status.
7. **Knowledge Graph**:
   - Basic circular SVG layout only; no search, filtering, entity detail drawer, or conversation-to-entity links.
8. **Frontend Architecture**:
   - Entire UI lives in a single monolithic `apps/web/app/page.tsx` (~950+ lines) and single `globals.css` — no Tailwind design tokens, no component library, no dedicated routes.

---

## 3. Missing Features (Target Platform Scope)

- **Workspaces & RBAC** (`Owner`, `Admin`, `Member`, `Viewer`) with server-side permission checks.
- **Sessions & Refresh Token Rotation** (revocable DB-backed sessions + password reset flow).
- **Encrypted Per-User BYOK Provider Keys** (Fernet AES encryption at rest, masked preview, never returned or logged).
- **Dedicated Provider Adapters** for OpenAI, Anthropic Claude, DeepSeek, Mistral, Groq, OpenRouter, Together AI, Google Gemini, Ollama, and custom OpenAI-compatible endpoints.
- **Intelligent Model Router & Circuit Breaker** (task-type/latency/cost routing + automatic provider fallback).
- **Real-Time SSE Streaming** for chat responses and live agent step execution.
- **Autonomous Task Studio** (pause, resume, cancel, retry, dependency graph, human approval).
- **Automation Studio** (triggers, conditions, actions, schedules, webhooks, approval steps, execution logs).
- **Integrations & Developer Studio** (tool registry, API keys, webhook manager, audit log viewer).
- **Alembic Migrations** (currently relying on `create_all` + `_ensure_user_id_columns()`).
- **Premium Monochrome Design System** (black, white, dark grey, light grey, neutral borders, light/dark modes, Framer Motion with reduced-motion support).
- **Frontend Component & E2E Tests** (currently only backend `pytest` exists).

---

## 4. Existing Bugs & Technical Debt

1. **Monolithic Frontend (`page.tsx`)**: All 7 views, API calls, modals, and state live in one file, making incremental UI upgrades fragile and hard to test.
2. **Auth Modal Flash & "Continue local" Bypass**: On initial load before `/api/v1/auth/me` finishes, the app briefly renders the dashboard shell; `"Continue local"` violates the strict mandatory-auth requirement.
3. **Hardcoded `local-dev-user` Fallback**: `database.py` defaults `user_id` to `"local-dev-user"`. Once mandatory auth is enabled across environments, every record must belong to a real authenticated user (preserving existing migrated accounts).
4. **No Schema Versioning (Alembic)**: Changes to SQLAlchemy models require manual migration helpers instead of repeatable Alembic revisions.
5. **No Duplicate-Email Race Protection**: `POST /api/v1/auth/register` checks `SELECT` before `INSERT` without catching `IntegrityError` to return `409 Conflict` under concurrent requests.
6. **Knowledge Base `system/info` Hardcoded Version**: `/health` and `/api/v1/system/info` still report `"0.5.0"` and do not report live Gemini/Ollama latency or provider statuses.
7. **In-Memory Rate Limiter**: Resets on server restart and does not share state across multiple workers (acceptable for a single Render free-tier instance, needs optional Redis backend later).
8. **No `asyncio` Background Task Registry**: Running agent/research tasks are launched with bare `asyncio.create_task()` without tracking handles for clean cancellation.
9. **DuckDuckGo HTML Search Fragility**: Often returns empty/unavailable from cloud IPs; Tavily (or optional search providers) must be clearly surfaced as optional integrations.

---

## 5. Security Weaknesses

| Severity | Finding | Remediation |
|---|---|---|
| **High** | No refresh token rotation or session revocation (`sessions` table missing); logout only clears `localStorage`. | Add `sessions` table, short-lived access token + hashed rotating refresh token, `POST /auth/refresh` & `POST /auth/logout` revocation. |
| **High** | `JWT` secret defaults to `"dev-only-change-me-in-production"` if unset. | Fail fast on startup when `AETHER_ENV=production` and `AETHER_JWT_SECRET` is weak or default. |
| **High** | JWT stored in `localStorage` (accessible to XSS if any script injection occurs). | Move to `HttpOnly; Secure; SameSite` cookies for refresh tokens and keep short-lived access tokens safely scoped; add strict Markdown sanitization. |
| **Medium** | No per-user encrypted API key vault (`ENCRYPTION_KEY` / Fernet) for BYOK multi-LLM providers. | Implement `app/core/crypto.py` (Fernet AES + HMAC) with masked previews (`******a1b2`) and zero logging/leakage. |
| **Medium** | No Workspaces or RBAC (`Owner`, `Admin`, `Member`, `Viewer`). | Add `workspaces`, `workspace_members`, and server-side RBAC dependency checks. |
| **Medium** | No Audit Log table for sensitive actions (auth, key changes, task approvals, deletions). | Add `audit_logs` table and record security-relevant mutations. |
| **Medium** | `auth_required` defaults to `False` and UI has `"Continue local"`. | Remove `"Continue local"` / guest bypass from UI; enforce mandatory auth cleanly in production and provide a proper login screen immediately on load. |
| **Low** | No SSRF validation on user-supplied base URLs for custom OpenAI-compatible providers. | Reject private/loopback/metadata IP ranges (except explicit local Ollama in dev mode). |
| **Low** | Missing `IntegrityError` handling in `register` and missing security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`). | Add FastAPI security headers middleware and `IntegrityError` → `409`. |

---

## 6. MAP vs AETHER Feature Comparison

| Capability | MAP Reference (`Yad4o/MAP`, `2cb59e35`) | AETHER Current (`0.5.0`, `d0a46db`) | AETHER Target |
|---|---|---|---|
| **Frontend Stack** | React 18 + Vite + Tailwind + Framer Motion + React Flow (`@xyflow/react`) + GSAP + MSW + Playwright | Next.js 15 + React 19 + single `globals.css` (no Tailwind/Framer Motion yet) | Next.js 15 + React 19 + Tailwind + Framer Motion + Monochrome Design System + component tests |
| **Visual Design** | Wise-inspired sage/lime (`#e8ebe6` / `#9fe870`) + dark auth pages | Dark/light violet/blue accent theme | **Original Premium Monochrome** (black, white, dark grey, light grey, neutral borders) |
| **Backend Stack** | FastAPI + SQLAlchemy 2.0 + Alembic + Celery + Redis + Structlog | FastAPI + SQLAlchemy 2.1 + asyncpg/aiosqlite (no Celery/Redis/Alembic yet) | FastAPI + SQLAlchemy + Alembic (Redis/Celery strictly optional) |
| **Auth & Sessions** | RS256/JWT + `sessions` table + OAuth + email verify + password reset + `USER`/`ADMIN`/`SYSTEM` | `scrypt` + HS256 JWT + basic `user_id` isolation (no refresh/sessions/RBAC yet) | Mandatory Auth + rotating refresh sessions + revocation + reset + **Workspaces & 4-role RBAC** |
| **BYOK Key Encryption** | Fernet AES (`core/crypto.py`) in `user.metadata_` (`provider_keys`) | Single global env-var provider only | Dedicated `provider_configs` table + Fernet encryption + masked preview + key rotation |
| **Multi-LLM Support** | Gemini, OpenAI, Anthropic, Groq + BentoML local fallback + Redis circuit breaker | Ollama (`qwen3.5:4b`) + generic OpenAI-compatible (Gemini `2.5-flash`) | **10+ adapters** (Gemini, OpenAI, Claude, DeepSeek, Mistral, Groq, OpenRouter, Together AI, Ollama, Custom) + smart router + in-DB/memory circuit breaker |
| **Agent Engine** | 4 agents (Planner, Executor ReAct, Analyzer, Memory) + Celery + SSE token stream | 6 agents (Planner, Supervisor, Executor, Analyzer, Critic, Writer) in LangGraph | **10+ agents** + custom user agents + cancel/pause/resume + human approval + parallel steps + SSE streaming |
| **Chat Workspace** | Task-based follow-up threads (`task_messages`) | Dedicated multi-conversation AI Chat | Full AI Workspace (streaming, markdown/code, search, edit/regenerate, export, attachments, model switcher) |
| **RAG & Documents** | FileReader tool + FAISS memory | Full Hybrid RAG (`PDF/DOCX/TXT/MD/CSV`, FAISS + BM25 + RRF + citations + page numbers) | Collections, chat attachments, reranking, workspace isolation, persistent metadata |
| **Research Studio** | `duckduckgo-search` tool | Full Research Engine (queries, claim verification, KB fallback, honest `no_sources`) | Multi-source research, contradiction detection, Markdown/PDF export |
| **Memory** | Vector store per user | Memory notes CRUD | Categorized memory (conversation, preference, project, task) + semantic retrieval + editing |
| **Knowledge Graph** | Not present | Entity/relation extraction + SVG explorer | Interactive filterable graph + doc/conversation links + details drawer |
| **Automation Studio** | Not present | Not present | Visual workflow builder, triggers, conditions, approvals, webhooks, logs |
| **Integrations & Dev** | API keys + Admin + Logs pages | Read-only `/system/info` | Integration manager, tool registry, API keys, audit logs, playground |
| **Analytics** | Logs page | Live KPI aggregates from real DB | Filterable analytics (date, workspace, model, provider, agent, cost estimates) |
| **Testing** | 239+ backend tests + Vitest + Playwright E2E | 25 backend pytest tests (0 frontend tests) | Expanded backend + frontend component + E2E smoke tests |
| **Deployment** | Docker Compose + Render + Vercel + Neon | Render + Vercel + Supabase PostgreSQL | Same free-tier friendly Render + Vercel + Supabase stack |

---

## 7. Recommended Improvements (High-Impact First)

1. **Remove Auth Bypass & Harden Sessions First**: Eliminate `"Continue local"`, eliminate dashboard flash, add `sessions` refresh/revocation, add `workspaces` + RBAC (`Owner`, `Admin`, `Member`, `Viewer`), and add security headers middleware.
2. **Adopt Modular Next.js + Tailwind Monochrome Architecture**: Split `page.tsx` into `src/components/`, `src/lib/api.ts`, `src/types/`, and dedicated App Router pages (`/login`, `/register`, `/dashboard`, `/chat`, `/agents`, `/tasks`, `/research`, `/knowledge`, `/documents`, `/memory`, `/graph`, `/automation`, `/models`, `/integrations`, `/analytics`, `/settings`).
3. **Build Dedicated Multi-LLM Provider Hub**: Fernet-encrypted `provider_configs` table, provider-specific adapters (starting with Gemini, OpenAI, Anthropic, DeepSeek, Mistral, Groq, OpenRouter, Together AI, Ollama, Custom), connection tester, model discovery, and environment-aware Gemini/Qwen status.
4. **Upgrade LangGraph to Full Streaming & Control**: Add SSE streaming, task cancellation, human approval checkpoints, parallel step support, and per-agent model selection.
5. **Keep Infrastructure Lightweight**: Preserve zero-cost Render + Vercel + Supabase PostgreSQL deployment and 16 GB Apple Silicon Ollama compatibility; keep Redis/Celery/Qdrant strictly optional.

---

## 8. Target AETHER Architecture Diagram

```mermaid
flowchart TB
    subgraph Client["Frontend — Next.js 15 / React 19 / Tailwind Monochrome (Vercel)"]
        UI["App Shell (Sidebar + Header Status Bar)"]
        Pages["Dashboard | AI Workspace | Agents | Tasks | Research | RAG | Graph | Automation | Model Hub | Analytics"]
        AuthUI["Login / Register (Immediate Gate, No Guest Mode)"]
    end

    subgraph API["Backend — FastAPI Modular Monolith (Render / Local Mac)"]
        MW["Security Headers | CORS | Rate Limiter | Audit Logger"]
        AuthSvc["Auth & RBAC (JWT + Refresh Sessions + Workspaces)"]
        Gateway["Multi-LLM Gateway + Router + Circuit Breaker + Fernet Vault"]
        Agents["LangGraph Engine (10+ Agents, SSE, Budgets, Approval, Cancel)"]
        RAG["Hybrid RAG (PDF/DOCX/TXT/MD/CSV + FAISS + BM25 + RRF)"]
        Research["Research Studio + Claim Verifier + Knowledge Graph"]
        Auto["Automation Studio + Tool Registry + Webhooks"]
    end

    subgraph Data["Persistence Layer"]
        DB["Supabase PostgreSQL (prod) / SQLite (local) + Alembic"]
    end

    subgraph Providers["AI Providers (User-Isolated BYOK + Env Defaults)"]
        Gemini["Google Gemini 2.5 Flash (Default Cloud)"]
        Ollama["Ollama Qwen 3.5 4B (Local Mac Only)"]
        Others["OpenAI | Claude | DeepSeek | Mistral | Groq | OpenRouter | Together | Custom"]
    end

    UI --> MW
    AuthUI --> MW
    Pages --> MW
    MW --> AuthSvc
    MW --> Gateway
    MW --> Agents
    MW --> RAG
    MW --> Research
    MW --> Auto
    AuthSvc --> DB
    Agents --> Gateway
    Agents --> RAG
    Agents --> DB
    RAG --> DB
    Research --> Gateway
    Research --> DB
    Auto --> Agents
    Auto --> DB
    Gateway --> Gemini
    Gateway --> Ollama
    Gateway --> Others
```

---

## 9. Database Improvement Plan

Keep all existing tables and data intact (`conversations`, `messages`, `agent_tasks`, `agent_events`, `documents`, `document_chunks`, `research_runs`, `research_sources`, `research_claims`, `memory_notes`, `knowledge_entities`, `knowledge_relations`, `users`). Introduce **Alembic** for additive migrations only:

1. **Auth & Multi-Tenancy**:
   - `sessions` (`id`, `user_id`, `refresh_token_hash`, `jti`, `user_agent`, `expires_at`, `revoked_at`, `created_at`).
   - `password_reset_tokens` (`id`, `user_id`, `token_hash`, `expires_at`, `used_at`).
   - `workspaces` (`id`, `name`, `slug`, `owner_id`, `default_model`, `created_at`).
   - `workspace_members` (`id`, `workspace_id`, `user_id`, `role` [`owner|admin|member|viewer`], `created_at`).
   - Add nullable `workspace_id` (backfilled to each user's default workspace) to top-level resource tables.
2. **Multi-LLM Hub & Routing**:
   - `provider_configs` (`id`, `user_id`, `workspace_id`, `provider`, `display_name`, `base_url`, `api_key_encrypted`, `masked_key`, `enabled`, `default_model`, `last_status`, `last_latency_ms`, `last_checked_at`, `created_at`).
   - `model_usage_logs` (`id`, `user_id`, `workspace_id`, `provider`, `model`, `feature`, `prompt_tokens`, `completion_tokens`, `latency_ms`, `status`, `error_summary`, `created_at`).
3. **Governance, Agents & Automation**:
   - `audit_logs` (`id`, `user_id`, `workspace_id`, `action`, `resource_type`, `resource_id`, `metadata_json`, `created_at`).
   - `custom_agents` (`id`, `user_id`, `workspace_id`, `name`, `role`, `system_prompt`, `model_override`, `tools_json`, `created_at`).
   - `workflows` & `workflow_runs` (`id`, `user_id`, `workspace_id`, `name`, `definition_json`, `trigger_type`, `enabled`, `status`, `logs_json`, `created_at`).

---

## 10. Phased Implementation Roadmap

| Phase | Scope | Verification Gate |
|---|---|---|
| **Phase 1** | **AETHER & MAP Audit** *(current — complete)* | `docs/AETHER_ARCHITECTURE_AUDIT.md` created & approved |
| **Phase 2** | **Architecture & Migration Plan Approval** | Confirm exact env vars, Alembic baseline, UI token spec |
| **Phase 3** | **Auth, Sessions, Workspaces, RBAC & Security Fixes** (remove guest/local bypass, eliminate auth flash, add refresh rotation, logout revocation, security headers) | Pytest auth/RBAC/isolation suite passes; zero `401` flash |
| **Phase 4** | **Premium Monochrome Design System** (Tailwind, Framer Motion, tokens, light/dark modes, reusable UI primitives) | Frontend build & visual check across desktop/mobile |
| **Phase 5** | **New App Shell, Dashboard & Full Sidebar Navigation** (live Gemini/Qwen header status, real KPIs) | All routes render real API data |
| **Phase 6** | **Multi-LLM Provider Gateway & Model Hub** (10 provider adapters, Fernet key vault, connection test, model discovery, fallback/routing) | Unit + mocked adapter tests; zero key leakage |
| **Phase 7** | **Environment-Aware Gemini & Qwen Integration** (live status, latency, local Ollama vs cloud Render awareness) | Verified locally & safely degrades in prod |
| **Phase 8** | **Upgraded LangGraph Multi-Agent Engine** (10+ agents, custom agents, SSE streaming, cancel, retry, human approval) | Agent lifecycle tests + live run |
| **Phase 9** | **AI Workspace & Autonomous Task Studio** (streaming chat, markdown/code, search, edit/regenerate, export, task graph) | End-to-end flow tests |
| **Phase 10** | **Research Studio & Advanced RAG** (collections, multi-source verify, export) | RAG + research tests |
| **Phase 11** | **Long-Term Memory & Interactive Knowledge Graph** (categorized memory, search/edit, filterable graph explorer) | CRUD + isolation tests |
| **Phase 12** | **Automation Studio & Integrations** (workflow builder, tool registry, approval gates, audit logs) | Safe execution tests |
| **Phase 13** | **Advanced Analytics & Governance** (filtered real metrics, audit log viewer) | Aggregate accuracy tests |
| **Phase 14** | **Full QA, Performance Optimization & Deployment** (backend + frontend tests, build, Render/Vercel checklist) | All green before approved push |
