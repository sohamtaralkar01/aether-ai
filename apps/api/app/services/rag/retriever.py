import json
import math
import re
from collections import Counter
import faiss
import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ...database import Document, DocumentChunk
from ...schemas import RetrievedChunk

_STOPWORDS = {
    # English
    "the", "and", "for", "that", "this", "with", "from", "your", "are", "was", "were",
    "have", "has", "had", "not", "but", "what", "when", "where", "which", "who", "how",
    "can", "will", "into", "about", "more", "than", "then", "also", "its", "our", "out",
    # Hindi (Devanagari common postpositions/auxiliaries)
    "है", "हैं", "था", "थे", "थी", "और", "या", "के", "का", "की", "को", "में", "से", "पर",
    "एक", "यह", "वह", "इस", "उस", "कर", "करने", "लिए", "भी", "ही", "तो", "ने", "जो",
}


def _tokenize(text: str) -> list[str]:
    # Matches Latin/alphanumeric words (including code tokens) AND Devanagari Hindi words.
    tokens = re.findall(r"[a-zA-Z0-9_]+|[\u0900-\u097F]+", text.lower())
    return [t for t in tokens if len(t) > 1 and t not in _STOPWORDS]


def _bm25_scores(query: str, docs: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
    q_terms = _tokenize(query)
    if not q_terms or not docs:
        return [0.0] * len(docs)

    tokenized = [_tokenize(d) for d in docs]
    doc_lens = [len(t) for t in tokenized]
    avgdl = sum(doc_lens) / max(len(doc_lens), 1)
    n_docs = len(docs)

    df: Counter[str] = Counter()
    for terms in tokenized:
        for unique_term in set(terms):
            df[unique_term] += 1

    scores: list[float] = []
    for terms, dl in zip(tokenized, doc_lens):
        tf = Counter(terms)
        score = 0.0
        for term in q_terms:
            freq = tf.get(term, 0)
            if freq == 0:
                continue
            idf = math.log(1 + (n_docs - df[term] + 0.5) / (df[term] + 0.5))
            denom = freq + k1 * (1 - b + b * (dl / max(avgdl, 1.0)))
            score += idf * (freq * (k1 + 1)) / max(denom, 1e-6)
        scores.append(score)
    return scores


def _faiss_cosine_scores(query_vector: list[float], doc_vectors: list[list[float]]) -> list[float]:
    if not doc_vectors:
        return []
    dim = len(query_vector)
    matrix = np.array(doc_vectors, dtype=np.float32)
    q = np.array([query_vector], dtype=np.float32)
    faiss.normalize_L2(matrix)
    faiss.normalize_L2(q)

    index = faiss.IndexFlatIP(dim)
    index.add(matrix)
    distances, indices = index.search(q, len(doc_vectors))

    scores = [0.0] * len(doc_vectors)
    for score, idx in zip(distances[0], indices[0]):
        if idx >= 0:
            scores[int(idx)] = float(score)
    return scores


async def hybrid_search(
    session: AsyncSession,
    query: str,
    query_embedding: list[float],
    *,
    user_id: str | None = None,
    top_k: int = 5,
    document_ids: list[str] | None = None,
    rrf_k: int = 60,
) -> list[RetrievedChunk]:
    stmt = (
        select(DocumentChunk, Document.filename)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(Document.status == "ready")
    )
    if user_id is not None:
        stmt = stmt.where(Document.user_id == user_id)
    if document_ids:
        stmt = stmt.where(Document.id.in_(document_ids))

    rows = (await session.execute(stmt)).all()
    if not rows:
        return []

    chunks: list[DocumentChunk] = []
    filenames: list[str] = []
    doc_texts: list[str] = []
    doc_vectors: list[list[float]] = []

    for chunk, filename in rows:
        if not chunk.embedding_json:
            continue
        try:
            vec = json.loads(chunk.embedding_json)
        except ValueError:
            continue
        if len(vec) != len(query_embedding):
            continue
        chunks.append(chunk)
        filenames.append(filename)
        doc_texts.append(chunk.content)
        doc_vectors.append(vec)

    if not chunks:
        return []

    sem_scores = _faiss_cosine_scores(query_embedding, doc_vectors)
    kw_scores = _bm25_scores(query, doc_texts)

    sem_order = sorted(range(len(chunks)), key=lambda i: sem_scores[i], reverse=True)
    kw_order = sorted(range(len(chunks)), key=lambda i: kw_scores[i], reverse=True)
    sem_ranks = {idx: rank for rank, idx in enumerate(sem_order, start=1)}
    kw_ranks = {idx: rank for rank, idx in enumerate(kw_order, start=1)}

    q_terms = set(_tokenize(query))
    combined_scores: list[tuple[int, float]] = []
    for i in range(len(chunks)):
        rrf = (1.0 / (rrf_k + sem_ranks[i])) + (1.0 / (rrf_k + kw_ranks[i]))
        # Lightweight reranker boost for direct query term coverage
        chunk_terms = set(_tokenize(doc_texts[i]))
        coverage = (len(q_terms & chunk_terms) / len(q_terms)) if q_terms else 0.0
        final_score = rrf * (1.0 + 0.35 * coverage)
        combined_scores.append((i, final_score))

    combined_scores.sort(key=lambda pair: pair[1], reverse=True)

    results: list[RetrievedChunk] = []
    for idx, score in combined_scores[:top_k]:
        chunk = chunks[idx]
        filename = filenames[idx]
        citation = f"{filename}, p.{chunk.page_number}" if chunk.page_number else f"{filename}, chunk {chunk.chunk_index + 1}"
        results.append(
            RetrievedChunk(
                chunk_id=chunk.id,
                document_id=chunk.document_id,
                filename=filename,
                page_number=chunk.page_number,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                score=round(score, 4),
                semantic_score=round(sem_scores[idx], 4),
                keyword_score=round(kw_scores[idx], 4),
                citation=citation,
            )
        )
    return results
