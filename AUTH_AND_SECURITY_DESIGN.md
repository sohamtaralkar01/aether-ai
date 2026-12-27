# AETHER — Authentication, Data Isolation & Rate Limiting Design

> **Status:** Design complete — **not yet implemented**.  
> Do **not** share your deployed public URL with other users until these protections are implemented and tested.

---

## Why This Matters (In Simple Terms)

Right now, AETHER works like a personal notebook on your laptop:
- Anyone who opens the site sees the **same** chats, uploaded files, agent tasks, and research runs.
- Anyone who finds your API URL could send unlimited requests and use up your free **Google Gemini API** quota.

Before opening AETHER publicly, we need **three layers of protection**:

---

## 1. Authentication (Proving Who You Are)

**Recommended approach (free tier, no extra server):** **Supabase Auth** (already included in your Supabase account).

How it works:
1. User signs in on the **Next.js frontend** (`apps/web`) using email/password or magic link.
2. Supabase returns a signed **JWT access token**.
3. The frontend sends `Authorization: Bearer <token>` on every API request to Render.
4. FastAPI validates the token using a dependency (`get_current_user`) before running any protected route (only `/health` stays public).

### Simpler Option for a Single-Owner Private Demo
If you are the **only** user while testing on Render/Vercel:
- Add an `AETHER_ACCESS_TOKEN` environment variable on Render.
- Require `Authorization: Bearer <token>` on `/api/v1/*` routes using constant-time comparison (`secrets.compare_digest`).
- This blocks random bots and strangers immediately while keeping setup simple.

---

## 2. Per-User Data Isolation (Keeping Each User's Data Separate)

Once authentication is enabled:
1. Add a `user_id` column (indexed string/UUID) to top-level tables in `apps/api/app/database.py`:
   - `conversations`
   - `agent_tasks`
   - `documents`
   - `research_runs`
   - `memory_notes`
   - `knowledge_entities`
2. Child tables (`messages`, `agent_events`, `document_chunks`, `research_sources`, `research_claims`, `knowledge_relations`) inherit ownership through their parent foreign key.
3. Every `SELECT`, `UPDATE`, and `DELETE` query filters by `user_id == current_user.id`.
4. Return `404` (not `403`) if a user tries to access another user's record ID, so attackers cannot guess valid IDs.

---

## 3. API Rate Limiting (Protecting Your Free Gemini Quota)

**Recommended approach:** Add `slowapi` (or a lightweight in-memory token-bucket middleware for a single Render instance).

Suggested limits for free-tier hosting:

| Endpoint Group | Suggested Limit | Reason |
|---|---|---|
| `POST /api/v1/chat` | `15 requests / minute` per user/IP | Protects Gemini RPM limits |
| `POST /api/v1/agents/tasks` | `3 requests / minute` per user/IP | Each agent task makes 5–7 LLM calls |
| `POST /api/v1/research/runs` | `3 requests / minute` per user/IP | Runs web search + multiple LLM calls |
| `POST /api/v1/documents` | `5 uploads / minute` per user/IP | Protects embedding quota & memory |
| `POST /api/v1/knowledge/*` | `15 requests / minute` per user/IP | Protects embedding + chat quota |
| `GET` endpoints | `60 requests / minute` per user/IP | Allows normal UI browsing/polling |

When a limit is exceeded, the API returns **`429 Too Many Requests`** with a friendly message.

---

## 4. Production Security Checklist

- [ ] `AETHER_ENV=production` on Render
- [ ] `AETHER_CORS_ORIGINS` set to your **exact** Vercel URL (`https://your-app.vercel.app`, no `*`, no trailing slash)
- [ ] `AETHER_OPENAI_API_KEY` stored **only** in Render environment variables (never in GitHub or `apps/web`)
- [ ] `NEXT_PUBLIC_API_URL` points to your Render `https://` URL (never includes any secret)
- [ ] Authentication enabled on `/api/v1/*` before sharing the public URL
- [ ] Rate limiting enabled on LLM and upload endpoints
- [ ] `.gitignore` excludes `.env`, `*.db`, and `apps/api/data/` (done in Step 1)
