import asyncio
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..config import settings
from ..database import MemoryNote, ResearchClaim, ResearchRun, ResearchSource, get_session
from ..schemas import (
    MemoryNoteCreate,
    MemoryNoteOut,
    ResearchRunCreate,
    ResearchRunDetailOut,
    ResearchRunOut,
)
from ..services.auth import AuthUser
from ..services.quotas import enforce_resource_quota, get_user_quota_summary
from ..services.rate_limit import limit_llm_requests, limit_read_requests
from ..services.research import run_research_job

router = APIRouter(prefix="/api/v1", tags=["research"])

_research_lock = asyncio.Lock()


async def _run_serialized(run_id: str, question: str, model: str, include_kb: bool, user_id: str) -> None:
    async with _research_lock:
        await run_research_job(run_id, question, model, include_kb, user_id=user_id)


@router.post("/research/runs", response_model=ResearchRunOut, status_code=202)
async def create_research_run(
    payload: ResearchRunCreate,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_llm_requests),
):
    selected_model = payload.model or settings.model
    run = ResearchRun(
        user_id=user.id,
        question=payload.question.strip(),
        model=selected_model,
        status="queued",
        search_available=1,
    )
    session.add(run)
    await session.commit()
    await session.refresh(run)

    asyncio.create_task(
        _run_serialized(run.id, run.question, selected_model, payload.include_knowledge_base, user.id)
    )
    return run


@router.get("/research/runs", response_model=list[ResearchRunOut])
async def list_research_runs(
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    result = await session.scalars(
        select(ResearchRun).where(ResearchRun.user_id == user.id).order_by(ResearchRun.created_at.desc()).limit(30)
    )
    return list(result)


@router.get("/research/runs/{run_id}", response_model=ResearchRunDetailOut)
async def get_research_run(
    run_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    run = await session.get(ResearchRun, run_id)
    if not run or run.user_id != user.id:
        raise HTTPException(status_code=404, detail="Research run not found")
    sources = list(
        await session.scalars(
            select(ResearchSource).where(ResearchSource.run_id == run_id).order_by(ResearchSource.created_at)
        )
    )
    claims = list(
        await session.scalars(
            select(ResearchClaim).where(ResearchClaim.run_id == run_id).order_by(ResearchClaim.created_at)
        )
    )
    return ResearchRunDetailOut(
        **ResearchRunOut.model_validate(run).model_dump(),
        sources=sources,
        claims=claims,
    )


@router.get("/memory", response_model=list[MemoryNoteOut])
async def list_memory(
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    result = await session.scalars(
        select(MemoryNote).where(MemoryNote.user_id == user.id).order_by(MemoryNote.created_at.desc()).limit(100)
    )
    return list(result)


@router.post("/memory", response_model=MemoryNoteOut, status_code=201)
async def create_memory(
    payload: MemoryNoteCreate,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    await enforce_resource_quota(
        session,
        model=MemoryNote,
        owner_column=MemoryNote.user_id,
        user_id=user.id,
        limit=settings.quota_max_memory_notes_per_user,
        label="memory notes",
    )
    note = MemoryNote(
        user_id=user.id,
        topic=payload.topic.strip(),
        content=payload.content.strip(),
        source_type=payload.source_type,
    )
    session.add(note)
    await session.commit()
    await session.refresh(note)
    return note


@router.patch("/memory/{note_id}", response_model=MemoryNoteOut)
async def update_memory(
    note_id: str,
    payload: MemoryNoteCreate,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    note = await session.get(MemoryNote, note_id)
    if not note or note.user_id != user.id:
        raise HTTPException(status_code=404, detail="Memory note not found")
    note.topic = payload.topic.strip()
    note.content = payload.content.strip()
    await session.commit()
    await session.refresh(note)
    return note


@router.get("/quotas")
async def get_my_quotas(
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    return await get_user_quota_summary(session, user.id)


@router.delete("/memory/{note_id}")
async def delete_memory(
    note_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    note = await session.get(MemoryNote, note_id)
    if not note or note.user_id != user.id:
        raise HTTPException(status_code=404, detail="Memory note not found")
    await session.delete(note)
    await session.commit()
    return {"deleted": True, "id": note_id}
