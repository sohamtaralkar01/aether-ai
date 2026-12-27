import json
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..config import settings
from ..database import Workflow, WorkflowRun, get_session
from ..services.auth import AuthUser, record_audit_log
from ..services.rate_limit import limit_read_requests

router = APIRouter(prefix="/api/v1", tags=["automation"])


class WorkflowCreate(BaseModel):
    name: str = Field(min_length=2, max_length=140)
    description: str | None = Field(default=None, max_length=1000)
    trigger_type: str = Field(default="manual")
    steps: list[str] = Field(default_factory=list, max_length=10)
    requires_approval: bool = True


class WorkflowOut(BaseModel):
    id: str
    name: str
    description: str | None = None
    trigger_type: str
    steps_json: str
    requires_approval: bool
    enabled: bool
    created_at: datetime


class WorkflowRunOut(BaseModel):
    id: str
    workflow_id: str
    status: str
    logs_json: str
    created_at: datetime
    completed_at: datetime | None = None
    model_config = {"from_attributes": True}


def _to_wf_out(w: Workflow) -> WorkflowOut:
    return WorkflowOut(
        id=w.id,
        name=w.name,
        description=w.description,
        trigger_type=w.trigger_type,
        steps_json=w.steps_json,
        requires_approval=bool(w.requires_approval),
        enabled=bool(w.enabled),
        created_at=w.created_at,
    )


@router.get("/workflows", response_model=list[WorkflowOut])
async def list_workflows(
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    rows = await session.scalars(
        select(Workflow).where(Workflow.user_id == user.id).order_by(Workflow.created_at.desc())
    )
    return [_to_wf_out(w) for w in rows]


@router.post("/workflows", response_model=WorkflowOut, status_code=201)
async def create_workflow(
    payload: WorkflowCreate,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    trigger = payload.trigger_type.strip().lower()
    if trigger not in {"manual", "schedule", "webhook"}:
        raise HTTPException(status_code=400, detail="trigger_type must be manual, schedule, or webhook.")
    cleaned_steps = [s.strip()[:200] for s in payload.steps if s.strip()]
    wf = Workflow(
        user_id=user.id,
        name=payload.name.strip(),
        description=(payload.description or "").strip() or None,
        trigger_type=trigger,
        steps_json=json.dumps(cleaned_steps),
        requires_approval=1 if payload.requires_approval else 0,
        enabled=1,
    )
    session.add(wf)
    await session.flush()
    await record_audit_log(
        session,
        action="workflow.create",
        resource_type="workflow",
        user_id=user.id,
        resource_id=wf.id,
        metadata={"name": wf.name, "trigger_type": trigger},
    )
    await session.commit()
    await session.refresh(wf)
    return _to_wf_out(wf)


@router.delete("/workflows/{workflow_id}")
async def delete_workflow(
    workflow_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    wf = await session.get(Workflow, workflow_id)
    if not wf or wf.user_id != user.id:
        raise HTTPException(status_code=404, detail="Workflow not found.")
    await session.delete(wf)
    await session.commit()
    return {"deleted": True, "id": workflow_id}


@router.post("/workflows/{workflow_id}/run", response_model=WorkflowRunOut, status_code=201)
async def trigger_workflow(
    workflow_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    wf = await session.get(Workflow, workflow_id)
    if not wf or wf.user_id != user.id:
        raise HTTPException(status_code=404, detail="Workflow not found.")

    steps = json.loads(wf.steps_json or "[]")
    if wf.requires_approval:
        status = "awaiting_approval"
        logs = [{"event": "queued", "message": "Paused awaiting explicit human approval before execution."}]
        completed_at = None
    else:
        status = "completed"
        logs = [{"event": "step", "message": f"Prepared step: {s}"} for s in steps] or [
            {"event": "complete", "message": "Workflow executed (no steps configured)."}
        ]
        completed_at = datetime.now(timezone.utc)

    run = WorkflowRun(
        workflow_id=wf.id,
        user_id=user.id,
        status=status,
        logs_json=json.dumps(logs),
        completed_at=completed_at,
    )
    session.add(run)
    await session.flush()
    await record_audit_log(
        session,
        action="workflow.run",
        resource_type="workflow_run",
        user_id=user.id,
        resource_id=run.id,
        metadata={"workflow_id": wf.id, "status": status},
    )
    await session.commit()
    await session.refresh(run)
    return run


@router.post("/workflows/runs/{run_id}/approve", response_model=WorkflowRunOut)
async def approve_workflow_run(
    run_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    run = await session.get(WorkflowRun, run_id)
    if not run or run.user_id != user.id:
        raise HTTPException(status_code=404, detail="Workflow run not found.")
    if run.status != "awaiting_approval":
        raise HTTPException(status_code=400, detail=f"Run is in '{run.status}' state.")

    logs = json.loads(run.logs_json or "[]")
    logs.append({"event": "approved", "message": f"Approved by {user.display_name}."})
    run.status = "completed"
    run.logs_json = json.dumps(logs)
    run.completed_at = datetime.now(timezone.utc)
    await record_audit_log(
        session,
        action="workflow_run.approve",
        resource_type="workflow_run",
        user_id=user.id,
        resource_id=run.id,
    )
    await session.commit()
    await session.refresh(run)
    return run


@router.get("/workflows/{workflow_id}/runs", response_model=list[WorkflowRunOut])
async def list_workflow_runs(
    workflow_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    wf = await session.get(Workflow, workflow_id)
    if not wf or wf.user_id != user.id:
        raise HTTPException(status_code=404, detail="Workflow not found.")
    rows = await session.scalars(
        select(WorkflowRun)
        .where(WorkflowRun.workflow_id == workflow_id, WorkflowRun.user_id == user.id)
        .order_by(WorkflowRun.created_at.desc())
        .limit(25)
    )
    return list(rows)


@router.get("/integrations/registry")
async def get_integrations_registry(_user: AuthUser = Depends(limit_read_requests)):
    return [
        {
            "id": "llm_gateway",
            "name": "Multi-LLM Gateway",
            "category": "Inference",
            "status": "active" if settings.openai_configured or not settings.is_production else "needs_config",
            "description": "Unified routing across 10 providers with Fernet-encrypted BYOK vault.",
        },
        {
            "id": "hybrid_rag",
            "name": "Hybrid RAG Pipeline",
            "category": "Retrieval",
            "status": "active",
            "description": "PDF, DOCX, TXT, MD, CSV ingestion with FAISS + BM25 + RRF citations.",
        },
        {
            "id": "web_search",
            "name": "Web Search (Tavily / DuckDuckGo)",
            "category": "Research",
            "status": "active" if settings.tavily_api_key.strip() else "fallback",
            "description": "Tavily API when configured; honest DuckDuckGo HTML fallback otherwise.",
        },
        {
            "id": "knowledge_graph",
            "name": "Knowledge Graph Extractor",
            "category": "Intelligence",
            "status": "active",
            "description": "Deduplicated relational entity & relationship graph.",
        },
        {
            "id": "security_suite",
            "name": "Auth, RBAC & Audit Logging",
            "category": "Governance",
            "status": "active",
            "description": "Rotating refresh sessions, 4-role workspace RBAC, rate limiting & headers.",
        },
    ]
