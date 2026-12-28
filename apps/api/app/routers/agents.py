import asyncio
import json
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..agents.graph import run_agent_task
from ..config import settings
from ..database import AgentEvent, AgentTask, Conversation, CustomAgent, get_session
from ..schemas import AgentEventOut, AgentTaskCreate, AgentTaskOut
from ..services.auth import AuthUser, record_audit_log
from ..services.quotas import enforce_resource_quota
from ..services.rate_limit import limit_llm_requests, limit_read_requests

router = APIRouter(prefix="/api/v1/agents", tags=["agents"])

# Sequential execution lock tuned for 16 GB Apple Silicon RAM (avoid concurrent local LLM calls)
_execution_lock = asyncio.Lock()
_running_handles: dict[str, asyncio.Task] = {}


class CustomAgentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    role: str = Field(min_length=2, max_length=120)
    system_prompt: str = Field(min_length=5, max_length=4000)
    model_override: str | None = Field(default=None, max_length=140)


class CustomAgentOut(BaseModel):
    id: str
    name: str
    role: str
    system_prompt: str
    model_override: str | None = None
    created_at: datetime
    model_config = {"from_attributes": True}


class TaskActionResponse(BaseModel):
    id: str
    status: str
    message: str


async def _run_serialized(task_id: str, goal: str, model: str, max_iterations: int) -> None:
    try:
        async with _execution_lock:
            await run_agent_task(task_id, goal, model, max_iterations)
    except asyncio.CancelledError:
        async with __import__("app.database", fromlist=["SessionLocal"]).SessionLocal() as session:
            t = await session.get(AgentTask, task_id)
            if t and t.status in {"queued", "running"}:
                t.status = "cancelled"
                t.completed_at = datetime.now(timezone.utc)
                await session.commit()
    finally:
        _running_handles.pop(task_id, None)


def _schedule_task(task_id: str, goal: str, model: str, max_iterations: int) -> None:
    handle = asyncio.create_task(_run_serialized(task_id, goal, model, max_iterations))
    _running_handles[task_id] = handle


@router.post("/tasks", response_model=AgentTaskOut, status_code=202)
async def create_agent_task(
    payload: AgentTaskCreate,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_llm_requests),
):
    selected_model = payload.model or settings.model
    if payload.conversation_id:
        conv = await session.get(Conversation, payload.conversation_id)
        if not conv or conv.user_id != user.id:
            raise HTTPException(status_code=404, detail="Conversation not found")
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

    _schedule_task(task.id, task.goal, selected_model, payload.max_iterations)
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


@router.get("/tasks/{task_id}/stream")
async def stream_agent_task_events(
    task_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    task = await session.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Agent task not found")

    async def event_generator():
        from .. import database
        last_seq = 0
        terminal = {"completed", "failed", "budget_exceeded", "cancelled"}
        for _ in range(180):
            async with database.SessionLocal() as s:
                current = await s.get(AgentTask, task_id)
                events = list(
                    await s.scalars(
                        select(AgentEvent)
                        .where(AgentEvent.task_id == task_id, AgentEvent.seq > last_seq)
                        .order_by(AgentEvent.seq)
                    )
                )
            for ev in events:
                last_seq = ev.seq
                payload = {
                    "seq": ev.seq,
                    "agent_name": ev.agent_name,
                    "event_type": ev.event_type,
                    "summary": ev.summary,
                    "duration_ms": ev.duration_ms,
                }
                yield f"event: agent_event\ndata: {json.dumps(payload)}\n\n"
            if not current or current.status in terminal:
                status_payload = {"task_id": task_id, "status": current.status if current else "missing"}
                yield f"event: done\ndata: {json.dumps(status_payload)}\n\n"
                return
            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@router.post("/tasks/{task_id}/cancel", response_model=TaskActionResponse)
async def cancel_agent_task(
    task_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    task = await session.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Agent task not found")
    if task.status not in {"queued", "running", "awaiting_approval"}:
        raise HTTPException(status_code=400, detail=f"Cannot approve task in '{task.status}' state.")
    if task.status not in {"queued", "running", "awaiting_approval"}:
        raise HTTPException(status_code=400, detail=f"Cannot cancel task in '{task.status}' state.")

    handle = _running_handles.pop(task_id, None)
    if handle and not handle.done():
        handle.cancel()

    task.status = "cancelled"
    task.completed_at = datetime.now(timezone.utc)
    await record_audit_log(
        session,
        action="agent_task.cancel",
        resource_type="agent_task",
        user_id=user.id,
        resource_id=task.id,
    )
    await session.commit()
    return TaskActionResponse(id=task.id, status="cancelled", message="Task cancellation requested.")


@router.post("/tasks/{task_id}/retry", response_model=AgentTaskOut, status_code=202)
async def retry_agent_task(
    task_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_llm_requests),
):
    original = await session.get(AgentTask, task_id)
    if not original or original.user_id != user.id:
        raise HTTPException(status_code=404, detail="Agent task not found")

    new_task = AgentTask(
        user_id=user.id,
        goal=original.goal,
        conversation_id=original.conversation_id,
        model=original.model,
        max_iterations=original.max_iterations,
        status="queued",
    )
    session.add(new_task)
    await session.flush()
    await record_audit_log(
        session,
        action="agent_task.retry",
        resource_type="agent_task",
        user_id=user.id,
        resource_id=new_task.id,
        metadata={"retried_from": original.id},
    )
    await session.commit()
    await session.refresh(new_task)

    _schedule_task(new_task.id, new_task.goal, new_task.model, new_task.max_iterations)
    return new_task


@router.post("/tasks/{task_id}/approve", response_model=TaskActionResponse)
async def approve_agent_task(
    task_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    task = await session.get(AgentTask, task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Agent task not found")
    if task.status not in {"queued", "running", "awaiting_approval"}:
        raise HTTPException(status_code=400, detail=f"Cannot approve task in '{task.status}' state.")

    next_seq = 1
    existing_events = list(
        await session.scalars(select(AgentEvent).where(AgentEvent.task_id == task.id).order_by(AgentEvent.seq.desc()).limit(1))
    )
    if existing_events:
        next_seq = existing_events[0].seq + 1

    session.add(
        AgentEvent(
            task_id=task.id,
            seq=next_seq,
            agent_name="human",
            event_type="approval",
            summary=f"Approved by {user.display_name}.",
        )
    )
    await record_audit_log(
        session,
        action="agent_task.approve",
        resource_type="agent_task",
        user_id=user.id,
        resource_id=task.id,
    )
    await session.commit()
    return TaskActionResponse(id=task.id, status=task.status, message="Human approval recorded.")


@router.get("/custom", response_model=list[CustomAgentOut])
async def list_custom_agents(
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    rows = await session.scalars(
        select(CustomAgent).where(CustomAgent.user_id == user.id).order_by(CustomAgent.created_at.desc())
    )
    return list(rows)


@router.post("/custom", response_model=CustomAgentOut, status_code=201)
async def create_custom_agent(
    payload: CustomAgentCreate,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    await enforce_resource_quota(
        session,
        model=CustomAgent,
        owner_column=CustomAgent.user_id,
        user_id=user.id,
        limit=settings.quota_max_custom_agents_per_user,
        label="custom agents",
    )
    agent = CustomAgent(
        user_id=user.id,
        name=payload.name.strip(),
        role=payload.role.strip(),
        system_prompt=payload.system_prompt.strip(),
        model_override=(payload.model_override or "").strip() or None,
    )
    session.add(agent)
    await session.flush()
    await record_audit_log(
        session,
        action="custom_agent.create",
        resource_type="custom_agent",
        user_id=user.id,
        resource_id=agent.id,
        metadata={"name": agent.name},
    )
    await session.commit()
    await session.refresh(agent)
    return agent


@router.delete("/custom/{agent_id}")
async def delete_custom_agent(
    agent_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    agent = await session.get(CustomAgent, agent_id)
    if not agent or agent.user_id != user.id:
        raise HTTPException(status_code=404, detail="Custom agent not found")
    await session.delete(agent)
    await session.commit()
    return {"deleted": True, "id": agent_id}
