import json
from pathlib import Path
from uuid import uuid4
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..config import settings
from ..database import Document, DocumentChunk, get_session
from ..schemas import (
    DocumentOut,
    KnowledgeAskRequest,
    KnowledgeAskResponse,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
)
from ..services.auth import AuthUser
from ..services.quotas import enforce_resource_quota
from ..services.model_gateway import ModelUnavailable, generate_with_metadata
from ..services.rag import (
    EmbeddingUnavailable,
    ExtractionError,
    chunk_segments,
    embed_texts,
    extract_document,
    hybrid_search,
    validate_upload,
)
from ..services.rate_limit import limit_llm_requests, limit_read_requests

router = APIRouter(prefix="/api/v1", tags=["knowledge"])


@router.post("/documents", response_model=DocumentOut, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_llm_requests),
):
    await enforce_resource_quota(
        session,
        model=Document,
        owner_column=Document.user_id,
        user_id=user.id,
        limit=settings.quota_max_documents_per_user,
        label="documents",
    )
    raw_bytes = await file.read()
    try:
        safe_name, ext = validate_upload(file.filename or "document.txt", len(raw_bytes), settings.max_upload_mb)
    except ExtractionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    doc_id = str(uuid4())
    upload_root = Path(settings.upload_dir)
    upload_root.mkdir(parents=True, exist_ok=True)
    stored_path = upload_root / f"{doc_id}_{safe_name}"
    stored_path.write_bytes(raw_bytes)

    doc = Document(
        id=doc_id,
        user_id=user.id,
        filename=safe_name,
        file_type=ext,
        size_bytes=len(raw_bytes),
        storage_path=str(stored_path),
        status="processing",
        chunk_count=0,
    )
    session.add(doc)
    await session.commit()

    try:
        segments = extract_document(stored_path, ext)
        chunks = chunk_segments(segments)
        if not chunks:
            raise ExtractionError("Document produced no indexable text chunks.")

        vectors = await embed_texts([c.content for c in chunks])
        for chunk, vector in zip(chunks, vectors):
            session.add(
                DocumentChunk(
                    document_id=doc.id,
                    chunk_index=chunk.chunk_index,
                    page_number=chunk.page_number,
                    content=chunk.content,
                    char_count=len(chunk.content),
                    embedding_json=json.dumps(vector),
                )
            )
        doc.status = "ready"
        doc.chunk_count = len(chunks)
        await session.commit()
        await session.refresh(doc)
        return doc
    except (ExtractionError, EmbeddingUnavailable) as exc:
        doc.status = "failed"
        doc.error = str(exc)
        await session.commit()
        raise HTTPException(status_code=422 if isinstance(exc, ExtractionError) else 503, detail=str(exc)) from exc


from pydantic import BaseModel, Field
from ..services.rag.web_loader import fetch_webpage_segments


class UrlIngestRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2000)


@router.post("/documents/url", response_model=DocumentOut, status_code=201)
async def ingest_webpage(
    payload: UrlIngestRequest,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_llm_requests),
):
    try:
        host, segments = await fetch_webpage_segments(payload.url)
        chunks = chunk_segments(segments)
        if not chunks:
            raise ExtractionError("Webpage produced no indexable text chunks.")
        vectors = await embed_texts([c.content for c in chunks])
    except ExtractionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except EmbeddingUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    doc = Document(
        id=str(uuid4()),
        user_id=user.id,
        filename=f"{host}.html"[:255],
        file_type="web",
        size_bytes=sum(len(c.content.encode("utf-8")) for c in chunks),
        storage_path=payload.url[:1000],
        status="ready",
        chunk_count=len(chunks),
    )
    session.add(doc)
    await session.flush()
    for chunk, vector in zip(chunks, vectors):
        session.add(
            DocumentChunk(
                document_id=doc.id,
                chunk_index=chunk.chunk_index,
                page_number=None,
                content=chunk.content,
                char_count=len(chunk.content),
                embedding_json=json.dumps(vector),
            )
        )
    await session.commit()
    await session.refresh(doc)
    return doc


@router.get("/documents", response_model=list[DocumentOut])
async def list_documents(
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    result = await session.scalars(
        select(Document).where(Document.user_id == user.id).order_by(Document.created_at.desc()).limit(100)
    )
    return list(result)


@router.delete("/documents/{document_id}")
async def delete_document(
    document_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    doc = await session.get(Document, document_id)
    if not doc or doc.user_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found")
    path = Path(doc.storage_path)
    await session.delete(doc)
    await session.commit()
    if path.exists():
        try:
            path.unlink()
        except OSError:
            pass
    return {"deleted": True, "id": document_id}


@router.post("/knowledge/search", response_model=KnowledgeSearchResponse)
async def search_knowledge(
    payload: KnowledgeSearchRequest,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_llm_requests),
):
    try:
        query_vec = (await embed_texts([payload.query]))[0]
    except EmbeddingUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    results = await hybrid_search(
        session,
        payload.query,
        query_vec,
        user_id=user.id,
        top_k=payload.top_k,
        document_ids=payload.document_ids,
    )
    return KnowledgeSearchResponse(query=payload.query, results=results)


@router.post("/knowledge/ask", response_model=KnowledgeAskResponse)
async def ask_knowledge(
    payload: KnowledgeAskRequest,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_llm_requests),
):
    try:
        query_vec = (await embed_texts([payload.question]))[0]
    except EmbeddingUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    sources = await hybrid_search(
        session,
        payload.question,
        query_vec,
        user_id=user.id,
        top_k=payload.top_k,
        document_ids=payload.document_ids,
    )

    if not sources:
        return KnowledgeAskResponse(
            question=payload.question,
            answer=(
                "No relevant passages were found in your Knowledge Base for this question. "
                "Upload matching documents first (PDF, TXT, Markdown, DOCX, or CSV)."
            ),
            model=payload.model or settings.model,
            grounded=False,
            sources=[],
        )

    evidence_blocks = "\n\n".join(
        f"[Source {i}: {s.citation}]\n{s.content}" for i, s in enumerate(sources, start=1)
    )
    messages = [
        {
            "role": "system",
            "content": (
                "You are AETHER's grounded Knowledge Base assistant. Answer the user's question using ONLY the "
                "provided source passages. Cite sources inline using their exact bracket label, e.g. [Source 1]. "
                "If the sources do not contain enough evidence to answer, say so clearly and do not fabricate facts."
            ),
        },
        {
            "role": "user",
            "content": f"Question: {payload.question}\n\nRetrieved evidence:\n{evidence_blocks}",
        },
    ]

    try:
        result = await generate_with_metadata(messages, payload.model, temperature=0.2, max_tokens=750)
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return KnowledgeAskResponse(
        question=payload.question,
        answer=result.content,
        model=result.model,
        grounded=True,
        sources=sources,
    )
