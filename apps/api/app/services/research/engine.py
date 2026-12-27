import json
import time
from datetime import datetime, timezone
from ... import database
from ...agents.state import extract_json_object
from ..model_gateway import ModelUnavailable, generate_with_metadata
from ..rag import EmbeddingUnavailable, embed_texts, hybrid_search
from .search import run_web_search


async def _plan_queries(question: str, model: str, user_id: str | None = None) -> tuple[list[str], int, int]:
    messages = [
        {
            "role": "system",
            "content": (
                "Generate 2 to 3 concise web search queries to research the user's question. "
                'Respond ONLY with valid JSON: {"queries": ["query 1", "query 2"]}'
            ),
        },
        {"role": "user", "content": question},
    ]
    res = await generate_with_metadata(
        messages, model, temperature=0.2, max_tokens=200, user_id=user_id, feature="research"
    )
    parsed = extract_json_object(res.content) or {}
    raw_queries = parsed.get("queries")
    queries: list[str] = []
    if isinstance(raw_queries, list):
        for item in raw_queries:
            if isinstance(item, str) and item.strip():
                queries.append(item.strip()[:160])
    if not queries:
        queries = [question.strip()[:160]]
    return queries[:3], (res.prompt_tokens or 0), (res.completion_tokens or 0)


async def run_research_job(
    run_id: str,
    question: str,
    model: str,
    include_kb: bool,
    user_id: str = "local-dev-user",
) -> None:
    started = time.perf_counter()
    prompt_tokens = 0
    completion_tokens = 0

    async with database.SessionLocal() as session:
        run = await session.get(database.ResearchRun, run_id)
        if run is None:
            return
        run.status = "running"
        await session.commit()

    try:
        # 1. Generate search queries
        queries, pt, ct = await _plan_queries(question, model, user_id=user_id)
        prompt_tokens += pt
        completion_tokens += ct

        # 2. Collect web sources (honestly track availability)
        seen_urls: set[str] = set()
        sources: list[dict] = []
        web_available = False
        provider_used: str | None = None

        for q in queries:
            hits, ok, provider = await run_web_search(q, max_results=3)
            if ok:
                web_available = True
                provider_used = provider or provider_used
            elif provider_used is None:
                provider_used = provider
            for hit in hits:
                if hit.url in seen_urls:
                    continue
                seen_urls.add(hit.url)
                sources.append(
                    {
                        "source_type": "web",
                        "title": hit.title,
                        "url": hit.url,
                        "snippet": hit.snippet,
                    }
                )

        # 3. Optionally collect local Knowledge Base evidence
        if include_kb:
            try:
                q_vec = (await embed_texts([question]))[0]
                async with database.SessionLocal() as session:
                    kb_hits = await hybrid_search(session, question, q_vec, user_id=user_id, top_k=3)
                for hit in kb_hits:
                    sources.append(
                        {
                            "source_type": "knowledge_base",
                            "title": hit.citation,
                            "url": None,
                            "snippet": hit.content[:600],
                        }
                    )
            except EmbeddingUnavailable:
                pass

        # Assign stable citation labels
        for idx, src in enumerate(sources, start=1):
            src["citation_label"] = f"S{idx}"

        # Persist sources & queries immediately
        async with database.SessionLocal() as session:
            run = await session.get(database.ResearchRun, run_id)
            if run is not None:
                run.queries_json = json.dumps(queries)
                run.search_available = 1 if web_available else 0
                run.search_provider = provider_used
                for src in sources:
                    session.add(
                        database.ResearchSource(
                            run_id=run_id,
                            citation_label=src["citation_label"],
                            source_type=src["source_type"],
                            title=src["title"],
                            url=src["url"],
                            snippet=src["snippet"],
                        )
                    )
                await session.commit()

        # If no sources were collected, report honestly — never fabricate research!
        if not sources:
            duration_ms = int((time.perf_counter() - started) * 1000)
            note = (
                "No verifiable sources could be collected. Live web search was unavailable "
                "or returned no results, and no matching documents were found in your Knowledge Base. "
                "AETHER will not fabricate citations."
            )
            async with database.SessionLocal() as session:
                run = await session.get(database.ResearchRun, run_id)
                if run is not None:
                    run.status = "no_sources"
                    run.report = note
                    run.prompt_tokens = prompt_tokens
                    run.completion_tokens = completion_tokens
                    run.duration_ms = duration_ms
                    run.completed_at = datetime.now(timezone.utc)
                    await session.commit()
            return

        # 4. Extract & verify claims strictly against collected snippets
        evidence_text = "\n\n".join(
            f"[{s['citation_label']}] ({s['source_type']}) {s['title']}"
            + (f" — {s['url']}" if s['url'] else "")
            + f"\n{s['snippet']}"
            for s in sources[:8]
        )

        claim_messages = [
            {
                "role": "system",
                "content": (
                    "Extract 2 to 4 factual claims relevant to the question and verify EACH strictly against the "
                    "provided evidence snippets. Verdict must be one of: supported, partially_supported, unverified. "
                    "Do NOT invent source labels or URLs. Respond ONLY with JSON: "
                    '{"claims": [{"claim": "...", "verdict": "supported", "evidence_note": "...", "source_labels": ["S1"]}]}'
                ),
            },
            {"role": "user", "content": f"Question: {question}\n\nEvidence:\n{evidence_text}"},
        ]
        claim_res = await generate_with_metadata(
            claim_messages, model, temperature=0.2, max_tokens=600, user_id=user_id, feature="research"
        )
        prompt_tokens += claim_res.prompt_tokens or 0
        completion_tokens += claim_res.completion_tokens or 0

        parsed_claims = (extract_json_object(claim_res.content) or {}).get("claims", [])
        valid_labels = {s["citation_label"] for s in sources}
        saved_claims: list[dict] = []
        if isinstance(parsed_claims, list):
            for item in parsed_claims[:5]:
                if not isinstance(item, dict) or not item.get("claim"):
                    continue
                verdict = str(item.get("verdict", "unverified")).lower()
                if verdict not in {"supported", "partially_supported", "unverified"}:
                    verdict = "unverified"
                labels = [str(l) for l in (item.get("source_labels") or []) if str(l) in valid_labels]
                saved_claims.append(
                    {
                        "claim": str(item["claim"])[:500],
                        "verdict": verdict,
                        "evidence_note": str(item.get("evidence_note", ""))[:400],
                        "source_labels": labels,
                    }
                )

        # 5. Synthesize structured report clearly separating verified evidence from model conclusions
        report_messages = [
            {
                "role": "system",
                "content": (
                    "You are the AETHER Research Synthesizer. Write a concise, well-structured research report with "
                    "two clearly labeled sections:\n"
                    "1. Verified Evidence (cite exact labels like [S1], [S2])\n"
                    "2. Model Synthesis & Conclusions (explicitly distinguish interpretation from direct evidence)\n"
                    "Never invent URLs, sources, or facts absent from the evidence."
                ),
            },
            {
                "role": "user",
                "content": f"Research Question: {question}\n\nEvidence:\n{evidence_text}",
            },
        ]
        report_res = await generate_with_metadata(
            report_messages, model, temperature=0.25, max_tokens=900, user_id=user_id, feature="research"
        )
        prompt_tokens += report_res.prompt_tokens or 0
        completion_tokens += report_res.completion_tokens or 0

        duration_ms = int((time.perf_counter() - started) * 1000)
        async with database.SessionLocal() as session:
            for c in saved_claims:
                session.add(
                    database.ResearchClaim(
                        run_id=run_id,
                        claim=c["claim"],
                        verdict=c["verdict"],
                        evidence_note=c["evidence_note"],
                        source_labels_json=json.dumps(c["source_labels"]),
                    )
                )
            run = await session.get(database.ResearchRun, run_id)
            if run is not None:
                run.status = "completed"
                run.report = report_res.content
                run.prompt_tokens = prompt_tokens
                run.completion_tokens = completion_tokens
                run.duration_ms = duration_ms
                run.completed_at = datetime.now(timezone.utc)
            await session.commit()

    except ModelUnavailable as exc:
        duration_ms = int((time.perf_counter() - started) * 1000)
        async with database.SessionLocal() as session:
            run = await session.get(database.ResearchRun, run_id)
            if run is not None:
                run.status = "failed"
                run.error = str(exc)
                run.duration_ms = duration_ms
                run.completed_at = datetime.now(timezone.utc)
                await session.commit()
    except Exception as exc:
        duration_ms = int((time.perf_counter() - started) * 1000)
        async with database.SessionLocal() as session:
            run = await session.get(database.ResearchRun, run_id)
            if run is not None:
                run.status = "failed"
                run.error = f"Research pipeline error: {type(exc).__name__}"
                run.duration_ms = duration_ms
                run.completed_at = datetime.now(timezone.utc)
                await session.commit()
