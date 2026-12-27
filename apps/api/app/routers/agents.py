import asyncio
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..agents.graph import run_agent_task
from ..config import settings
from ..database import AgentEvent, AgentTask, get_session
from ..schemas import AgentEventOut, AgentTaskCreate, AgentTaskOut
from ..services.auth import AuthUser
from ..services.rate_limit import limit_llm_requests, limit_read_requests

router = APIRouter(prefix="/api/v1/agents", tags=["agents"])

# Sequential execution lock tuned for 16 GB Apple Silicon RAM (avoid concurrent local LLM calls)
_execution_lock = asyncio.Lock()


async def _run_serialized(task_id: str, goal: str, model: str, max_iterations: int) -> None:
    async with _execution_lock:
        await run_agent_task(task_id, goal, model, max_iterations)


@router.post("/tasks", response_model=AgentTaskOut, status_code=202)
async def create_agent_task(
    payload: AgentTaskCreate,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_llm_requests),
):
    selected_model = payload.model or settings.model
    task = AgentTask(
        user_id=user.id,
        goal=payload.goal.strip(),
        conversation_id=payload.conversation_id,
        model=selected_model,
        max_iterations=payload.max_iterations,
        status="queued",
    )
    session.add(task)
    await session.commit()
    await session.refresh(task)

    asyncio.create_task(_run_serialized(task.id, task.goal, selected_model, payload.max_iterations))
    return task


@router.get("/tasks", response_model=list[AgentTaskOut])
async def list_agent_tasks(
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    result = await session.scalars(
        select(AgentTask).where(AgentTask.user_id == user.id).order_by(AgentTask.created_at.desc()).limit(30)
    )
    return list(result)


@router.get("/tasks/{task_id}", response_model=AgentTaskOut)
async def get_agent_task(
    task_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    task = await session.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Agent task not found")
    return task


@router.get("/tasks/{task_id}/events", response_model=list[AgentEventOut])
async def get_agent_task_events(
    task_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    task = await session.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Agent task not found")
    result = await session.scalars(
        select(AgentEvent).where(AgentEvent.task_id == task_id).order_by(AgentEvent.seq)
    )
    return list(result)
