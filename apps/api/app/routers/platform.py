from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from ..config import settings
from ..database import (
    AgentTask,
    Conversation,
    Document,
    DocumentChunk,
    KnowledgeEntity,
    KnowledgeRelation,
    MemoryNote,
    Message,
    ResearchClaim,
    ResearchRun,
    get_session,
)
from ..schemas import (
    AnalyticsOut,
    GraphExtractRequest,
    KnowledgeGraphOut,
    SystemInfoOut,
)
from ..services.auth import AuthUser
from ..services.graph_extractor import extract_and_store_graph
from ..services.model_gateway import ModelUnavailable
from ..services.rate_limit import limit_llm_requests, limit_read_requests

router = APIRouter(prefix="/api/v1", tags=["platform"])


@router.get("/graph", response_model=KnowledgeGraphOut)
async def get_knowledge_graph(
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    nodes = list(
        await session.scalars(
            select(KnowledgeEntity)
            .where(KnowledgeEntity.user_id == user.id)
            .order_by(KnowledgeEntity.created_at.desc())
            .limit(100)
        )
    )
    node_ids = {n.id for n in nodes}
    edges = (
        list(
            await session.scalars(
                select(KnowledgeRelation)
                .where(
                    KnowledgeRelation.source_entity_id.in_(node_ids),
                    KnowledgeRelation.target_entity_id.in_(node_ids),
                )
                .limit(200)
            )
        )
        if node_ids
        else []
    )
    return KnowledgeGraphOut(nodes=nodes, edges=edges)


@router.post("/graph/extract")
async def extract_graph(
    payload: GraphExtractRequest,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_llm_requests),
):
    source_text = (payload.text or "").strip()
    source_doc_id: str | None = None

    if payload.document_id:
        doc = await session.get(Document, payload.document_id)
        if not doc or doc.user_id != user.id:
            raise HTTPException(status_code=404, detail="Document not found")
        chunks = list(
            await session.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == doc.id)
                .order_by(DocumentChunk.chunk_index)
                .limit(6)
            )
        )
        source_text = "\n\n".join(c.content for c in chunks)
        source_doc_id = doc.id

    if len(source_text) < 20:
        raise HTTPException(status_code=400, detail="Provide at least 20 characters of text or a valid indexed document.")

    try:
        added_nodes, added_edges = await extract_and_store_graph(
            session, source_text, user_id=user.id, source_doc_id=source_doc_id, model=payload.model
        )
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return {"added_entities": added_nodes, "added_relations": added_edges}


@router.get("/analytics", response_model=AnalyticsOut)
async def get_analytics(
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    async def _count(model, *conditions) -> int:
        stmt = select(func.count()).select_from(model)
        for cond in conditions:
            stmt = stmt.where(cond)
        return int(await session.scalar(stmt) or 0)

    avg_dur_raw = await session.scalar(
        select(func.avg(AgentTask.duration_ms)).where(
            AgentTask.user_id == user.id,
            AgentTask.duration_ms.is_not(None),
        )
    )
    prompt_sum = int(
        await session.scalar(
            select(func.coalesce(func.sum(AgentTask.prompt_tokens), 0)).where(AgentTask.user_id == user.id)
        )
        or 0
    )
    completion_sum = int(
        await session.scalar(
            select(func.coalesce(func.sum(AgentTask.completion_tokens), 0)).where(AgentTask.user_id == user.id)
        )
        or 0
    )
    msg_count = int(
        await session.scalar(
            select(func.count())
            .select_from(Message)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(Conversation.user_id == user.id)
        )
        or 0
    )
    chunk_count = int(
        await session.scalar(
            select(func.count())
            .select_from(DocumentChunk)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(Document.user_id == user.id)
        )
        or 0
    )
    node_ids = select(KnowledgeEntity.id).where(KnowledgeEntity.user_id == user.id)
    rel_count = int(
        await session.scalar(
            select(func.count())
            .select_from(KnowledgeRelation)
            .where(KnowledgeRelation.source_entity_id.in_(node_ids))
        )
        or 0
    )
    run_ids = select(ResearchRun.id).where(ResearchRun.user_id == user.id)

    return AnalyticsOut(
        conversations=await _count(Conversation, Conversation.user_id == user.id),
        messages=msg_count,
        agent_tasks_total=await _count(AgentTask, AgentTask.user_id == user.id),
        agent_tasks_completed=await _count(AgentTask, AgentTask.user_id == user.id, AgentTask.status == "completed"),
        agent_tasks_failed=await _count(AgentTask, AgentTask.user_id == user.id, AgentTask.status == "failed"),
        agent_tasks_budget_exceeded=await _count(
            AgentTask, AgentTask.user_id == user.id, AgentTask.status == "budget_exceeded"
        ),
        agent_avg_duration_ms=int(avg_dur_raw) if avg_dur_raw is not None else None,
        agent_total_tokens=prompt_sum + completion_sum,
        documents=await _count(Document, Document.user_id == user.id),
        document_chunks=chunk_count,
        research_runs=await _count(ResearchRun, ResearchRun.user_id == user.id),
        claims_supported=await _count(
            ResearchClaim, ResearchClaim.run_id.in_(run_ids), ResearchClaim.verdict == "supported"
        ),
        claims_partially_supported=await _count(
            ResearchClaim, ResearchClaim.run_id.in_(run_ids), ResearchClaim.verdict == "partially_supported"
        ),
        claims_unverified=await _count(
            ResearchClaim, ResearchClaim.run_id.in_(run_ids), ResearchClaim.verdict == "unverified"
        ),
        knowledge_entities=await _count(KnowledgeEntity, KnowledgeEntity.user_id == user.id),
        knowledge_relations=rel_count,
        memory_notes=await _count(MemoryNote, MemoryNote.user_id == user.id),
    )


@router.get("/system/info", response_model=SystemInfoOut)
async def get_system_info(_user: AuthUser = Depends(limit_read_requests)):
    db_backend = "postgresql" if "postgres" in settings.database_url.lower() else "sqlite"
    return SystemInfoOut(
        app_name=settings.app_name,
        version="0.5.0",
        env=settings.env,
        database_backend=db_backend,
        ollama_base_url="hidden-in-production" if settings.is_production else settings.ollama_base_url,
        default_model=settings.model,
        fallback_model=settings.fallback_model or None,
        embedding_model=settings.embedding_model,
        num_ctx=settings.num_ctx,
        max_upload_mb=settings.max_upload_mb,
        default_max_agent_iterations=settings.default_max_agent_iterations,
        agent_max_execution_seconds=settings.agent_max_execution_seconds,
        openai_configured=settings.openai_configured,
        tavily_configured=bool(settings.tavily_api_key.strip()),
        auth_required=settings.auth_required,
        rate_limit_enabled=settings.rate_limit_enabled,
    )
