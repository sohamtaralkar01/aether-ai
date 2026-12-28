"""Safe, tenant-isolated tool registry for LangGraph agents.

Available tools:
- `kb_search`: Hybrid RAG search (FAISS + Devanagari/Latin BM25 + RRF) strictly scoped to `user_id`.
- `web_search`: Permitted web search (Tavily or DuckDuckGo fallback, anti-bot aware, redirects disabled).

Security guarantees:
- `user_id` is ALWAYS taken from the authenticated task session (`state["user_id"]`), never model output.
- All retrieved text is wrapped in `<untrusted_tool_output>` with closing-tag escaping.
- Every tool execution is bounded by `settings.agent_tool_timeout_seconds` and fails gracefully.
- No shell execution, arbitrary HTTP fetching, or filesystem mutations are exposed here.
"""

import asyncio
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from .. import database
from ..config import settings
from ..services.rag.embeddings import EmbeddingUnavailable, embed_texts
from ..services.rag.retriever import hybrid_search
from ..services.research.search import run_web_search

ToolName = Literal["none", "kb_search", "web_search"]
_CLOSE_TAG_RE = re.compile(r"</?\s*untrusted_tool_output[^>]*>", flags=re.IGNORECASE)


def _sanitize_untrusted_text(text: str) -> str:
    """Neutralize delimiter-breakout attempts inside untrusted documents or web snippets."""
    return _CLOSE_TAG_RE.sub("[escaped-tag]", text)


class ToolCallRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    tool: ToolName = "none"
    query: str = Field(default="", max_length=300)
    reason: str = Field(default="", max_length=240)


@dataclass(slots=True)
class ToolSource:
    tool: str
    title: str
    citation: str
    snippet: str
    url: str | None = None

    def to_dict(self) -> dict:
        return {
            "tool": self.tool,
            "title": self.title,
            "citation": self.citation,
            "snippet": self.snippet,
            "url": self.url,
        }


@dataclass(slots=True)
class ToolExecutionResult:
    tool: str
    query: str
    available: bool
    sources: list[ToolSource] = field(default_factory=list)
    error: str | None = None
    status: Literal["ok", "skipped", "failed", "invalid_json"] = "ok"

    def format_for_prompt(self, max_chars: int = 2400) -> str:
        safe_tool = _sanitize_untrusted_text(self.tool)
        safe_query = _sanitize_untrusted_text(self.query).replace('"', "'")
        if not self.available:
            body = f"Tool '{safe_tool}' unavailable: {_sanitize_untrusted_text(self.error or 'no results')}"
        elif not self.sources:
            body = f"Tool '{safe_tool}' returned no relevant matches for query: {safe_query}"
        else:
            lines: list[str] = []
            for idx, src in enumerate(self.sources, start=1):
                safe_citation = _sanitize_untrusted_text(src.citation)
                safe_snippet = _sanitize_untrusted_text(src.snippet[:500])
                label = f"[{safe_tool.upper()}-{idx}] {safe_citation}"
                if src.url:
                    label += f" ({_sanitize_untrusted_text(src.url)})"
                lines.append(f"{label}\n{safe_snippet}")
            body = "\n\n".join(lines)[:max_chars]
        return f'<untrusted_tool_output tool="{safe_tool}" query="{safe_query}">\n{body}\n</untrusted_tool_output>'


async def run_kb_search_tool(query: str, *, user_id: str, top_k: int = 4) -> ToolExecutionResult:
    clean_query = query.strip()[:300]
    if not clean_query:
        return ToolExecutionResult(tool="kb_search", query="", available=False, error="Empty query.")
    if not user_id:
        return ToolExecutionResult(tool="kb_search", query=clean_query, available=False, error="Missing user scope.")

    clamped_k = max(1, min(int(top_k), 5))
    try:
        vectors = await embed_texts([clean_query])
    except EmbeddingUnavailable as exc:
        return ToolExecutionResult(tool="kb_search", query=clean_query, available=False, error=str(exc))

    if not vectors:
        return ToolExecutionResult(tool="kb_search", query=clean_query, available=False, error="No embedding returned.")

    async with database.SessionLocal() as session:
        chunks = await hybrid_search(
            session,
            clean_query,
            vectors[0],
            user_id=user_id,
            top_k=clamped_k,
        )

    sources = [
        ToolSource(
            tool="kb_search",
            title=chunk.filename,
            citation=chunk.citation,
            snippet=chunk.content[:600],
            url=None,
        )
        for chunk in chunks
    ]
    return ToolExecutionResult(tool="kb_search", query=clean_query, available=True, sources=sources)


async def run_web_search_tool(query: str, *, max_results: int = 4) -> ToolExecutionResult:
    clean_query = query.strip()[:300]
    if not clean_query:
        return ToolExecutionResult(tool="web_search", query="", available=False, error="Empty query.")

    clamped_k = max(1, min(int(max_results), 5))
    hits, available, note = await run_web_search(clean_query, max_results=clamped_k)
    if not available:
        return ToolExecutionResult(
            tool="web_search",
            query=clean_query,
            available=False,
            error=note or "Web search unavailable.",
        )

    sources = [
        ToolSource(
            tool="web_search",
            title=hit.title[:240],
            citation=hit.title[:160],
            snippet=hit.snippet[:600],
            url=hit.url,
        )
        for hit in hits
    ]
    return ToolExecutionResult(tool="web_search", query=clean_query, available=True, sources=sources)


async def reserve_daily_web_search(user_id: str) -> tuple[bool, int]:
    """Atomically reserve one daily web search slot for `user_id` via SQL upsert.

    Uses a single `INSERT ... ON CONFLICT (user_id, day_utc) DO UPDATE ... WHERE count < :limit RETURNING count`
    statement so concurrent requests cannot race past the daily cap on PostgreSQL or SQLite 3.35+.
    A limit <= 0 blocks all searches immediately.
    """
    limit = int(settings.web_search_daily_limit_per_user)
    if limit <= 0 or not user_id:
        return False, 0

    now = datetime.now(timezone.utc)
    day = now.strftime("%Y-%m-%d")
    upsert_sql = text(
        """
        INSERT INTO web_search_usage (id, user_id, day_utc, count, updated_at)
        VALUES (:id, :user_id, :day_utc, 1, :updated_at)
        ON CONFLICT (user_id, day_utc) DO UPDATE
          SET count = web_search_usage.count + 1,
              updated_at = :updated_at
          WHERE web_search_usage.count < :limit
        RETURNING count
        """
    )
    async with database.SessionLocal() as session:
        result = await session.execute(
            upsert_sql,
            {
                "id": str(uuid4()),
                "user_id": user_id,
                "day_utc": day,
                "updated_at": now,
                "limit": limit,
            },
        )
        new_count = result.scalar_one_or_none()
        await session.commit()
    if new_count is None:
        return False, 0
    return True, max(0, limit - int(new_count))


async def execute_agent_tool(tool_name: str, query: str, *, user_id: str) -> ToolExecutionResult:
    name = (tool_name or "").strip().lower()
    clean_query = query.strip()[:300]
    timeout = max(1.0, float(settings.agent_tool_timeout_seconds))
    try:
        if name == "kb_search":
            res = await asyncio.wait_for(run_kb_search_tool(clean_query, user_id=user_id), timeout=timeout)
            res.status = "ok" if res.available else "failed"
            return res
        if name == "web_search":
            if not user_id:
                return ToolExecutionResult(
                    tool="web_search",
                    query=clean_query,
                    available=False,
                    error="Missing user scope for web search quota.",
                    status="skipped",
                )
            allowed, _remaining = await reserve_daily_web_search(user_id)
            if not allowed:
                return ToolExecutionResult(
                    tool="web_search",
                    query=clean_query,
                    available=False,
                    error=f"Daily web search limit reached ({settings.web_search_daily_limit_per_user}/day).",
                    status="skipped",
                )
            res = await asyncio.wait_for(run_web_search_tool(clean_query), timeout=timeout)
            res.status = "ok" if res.available else "failed"
            return res
        return ToolExecutionResult(
            tool=name or "unknown",
            query=clean_query,
            available=False,
            error=f"Unsupported tool '{name}'.",
            status="skipped",
        )
    except asyncio.TimeoutError:
        return ToolExecutionResult(
            tool=name or "unknown",
            query=clean_query,
            available=False,
            error=f"Tool '{name}' timed out after {int(timeout)}s.",
            status="failed",
        )
    except Exception as exc:
        return ToolExecutionResult(
            tool=name or "unknown",
            query=clean_query,
            available=False,
            error=f"Tool '{name}' failed: {type(exc).__name__}.",
            status="failed",
        )
