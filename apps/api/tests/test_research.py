import json
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient
from app import database
from app.main import app
from app.services.model_gateway import ModelResult
from app.services.research import SearchHit, run_research_job


@pytest.mark.anyio
async def test_research_run_with_sources_and_claims():
    async with database.engine.begin() as conn:
        await conn.run_sync(database.Base.metadata.create_all)

    async with database.SessionLocal() as session:
        run = database.ResearchRun(question="What is FAISS?", model="qwen3.5:4b", status="queued")
        session.add(run)
        await session.commit()
        await session.refresh(run)
        run_id = run.id

    llm_responses = iter(
        [
            ModelResult(content=json.dumps({"queries": ["FAISS vector search library"]}), model="qwen3.5:4b", provider="ollama", prompt_tokens=20, completion_tokens=10),
            ModelResult(
                content=json.dumps(
                    {
                        "claims": [
                            {
                                "claim": "FAISS supports dense vector similarity search.",
                                "verdict": "supported",
                                "evidence_note": "Directly stated in snippet.",
                                "source_labels": ["S1"],
                            }
                        ]
                    }
                ),
                model="qwen3.5:4b",
                provider="ollama",
                prompt_tokens=40,
                completion_tokens=25,
            ),
            ModelResult(
                content="## Verified Evidence\nFAISS supports dense vector similarity search [S1].\n\n## Model Synthesis\nIt fits local MVP stacks well.",
                model="qwen3.5:4b",
                provider="ollama",
                prompt_tokens=50,
                completion_tokens=30,
            ),
        ]
    )

    async def fake_llm(messages, model=None, **kwargs):
        return next(llm_responses)

    async def fake_search(query, max_results=4):
        return [
            SearchHit(
                title="FAISS Docs",
                url="https://faiss.ai/",
                snippet="FAISS is a library for efficient similarity search and clustering of dense vectors.",
                provider="duckduckgo",
            )
        ], True, "duckduckgo"

    with patch("app.services.research.engine.generate_with_metadata", side_effect=fake_llm), patch(
        "app.services.research.engine.run_web_search", side_effect=fake_search
    ):
        await run_research_job(run_id, "What is FAISS?", "qwen3.5:4b", False)

    with TestClient(app) as client:
        res = client.get(f"/api/v1/research/runs/{run_id}")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "completed"
        assert body["search_available"] is True
        assert body["search_provider"] == "duckduckgo"
        assert len(body["sources"]) == 1
        assert body["sources"][0]["url"] == "https://faiss.ai/"
        assert len(body["claims"]) == 1
        assert body["claims"][0]["verdict"] == "supported"
        assert "Verified Evidence" in body["report"]


@pytest.mark.anyio
async def test_research_no_sources_is_honest():
    async with database.engine.begin() as conn:
        await conn.run_sync(database.Base.metadata.create_all)

    async with database.SessionLocal() as session:
        run = database.ResearchRun(question="Unsearchable topic", model="qwen3.5:4b", status="queued")
        session.add(run)
        await session.commit()
        await session.refresh(run)
        run_id = run.id

    async def fake_llm(messages, model=None, **kwargs):
        return ModelResult(content=json.dumps({"queries": ["unsearchable"]}), model="qwen3.5:4b", provider="ollama", prompt_tokens=10, completion_tokens=5)

    async def fake_search(query, max_results=4):
        return [], False, "unavailable"

    with patch("app.services.research.engine.generate_with_metadata", side_effect=fake_llm), patch(
        "app.services.research.engine.run_web_search", side_effect=fake_search
    ):
        await run_research_job(run_id, "Unsearchable topic", "qwen3.5:4b", False)

    with TestClient(app) as client:
        res = client.get(f"/api/v1/research/runs/{run_id}")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "no_sources"
        assert body["search_available"] is False
        assert body["sources"] == []
        assert body["claims"] == []
        assert "will not fabricate citations" in body["report"]


def test_memory_crud_and_missing_research_run():
    with TestClient(app) as client:
        assert client.get("/api/v1/research/runs/missing-id").status_code == 404

        created = client.post(
            "/api/v1/memory",
            json={"topic": "hardware", "content": "MacBook Apple Silicon 16 GB unified memory"},
        )
        assert created.status_code == 201
        note_id = created.json()["id"]

        listed = client.get("/api/v1/memory")
        assert listed.status_code == 200
        assert any(n["id"] == note_id for n in listed.json())

        deleted = client.delete(f"/api/v1/memory/{note_id}")
        assert deleted.status_code == 200
        assert client.get("/api/v1/memory").json() == []
