"""Backend-enforced per-user free-tier resource quotas (no fake usage data)."""

from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from ..config import settings
from ..database import (
    AgentTask,
    CustomAgent,
    Document,
    FreeTrialUsage,
    MemoryNote,
    ResearchRun,
    WebSearchUsage,
    Workspace,
)


async def enforce_resource_quota(
    session: AsyncSession,
    *,
    model,
    owner_column,
    user_id: str,
    limit: int,
    label: str,
) -> None:
    if limit <= 0:
        raise HTTPException(status_code=429, detail=f"{label} quota is currently disabled (limit 0).")
    count = int(
        (await session.scalar(select(func.count()).select_from(model).where(owner_column == user_id))) or 0
    )
    if count >= limit:
        raise HTTPException(
            status_code=429,
            detail=f"Free-tier limit reached: maximum {limit} {label} per account.",
        )


async def get_user_quota_summary(session: AsyncSession, user_id: str) -> dict:
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    async def _count(model, *filters) -> int:
        return int((await session.scalar(select(func.count()).select_from(model).where(*filters))) or 0)

    trial_row = await session.scalar(
        select(FreeTrialUsage.count).where(
            FreeTrialUsage.user_id == user_id,
            FreeTrialUsage.day_utc == day,
        )
    )
    search_row = await session.scalar(
        select(WebSearchUsage.count).where(
            WebSearchUsage.user_id == user_id,
            WebSearchUsage.day_utc == day,
        )
    )
    return {
        "day_utc": day,
        "projects": {
            "used": await _count(Workspace, Workspace.owner_id == user_id),
            "limit": settings.quota_max_workspaces_per_user,
        },
        "custom_agents": {
            "used": await _count(CustomAgent, CustomAgent.user_id == user_id),
            "limit": settings.quota_max_custom_agents_per_user,
        },
        "documents": {
            "used": await _count(Document, Document.user_id == user_id),
            "limit": settings.quota_max_documents_per_user,
        },
        "memory_notes": {
            "used": await _count(MemoryNote, MemoryNote.user_id == user_id),
            "limit": settings.quota_max_memory_notes_per_user,
        },
        "tasks_total": await _count(AgentTask, AgentTask.user_id == user_id),
        "research_runs_total": await _count(ResearchRun, ResearchRun.user_id == user_id),
        "free_trial_llm_today": {
            "used": int(trial_row or 0),
            "limit": settings.free_trial_per_user_daily,
        },
        "web_searches_today": {
            "used": int(search_row or 0),
            "limit": settings.web_search_daily_limit_per_user,
        },
    }
