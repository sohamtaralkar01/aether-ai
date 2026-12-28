import json
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient
from app import database
from app.agents.graph import run_agent_task
from app.main import app
from app.services.model_gateway import ModelResult


@pytest.mark.anyio
async def test_langgraph_agent_run_and_events():
    async with database.engine.begin() as conn:
        await conn.run_sync(database.Base.metadata.create_all)

    async with database.SessionLocal() as session:
        task = database.AgentTask(goal="Design a lightweight RAG pipeline", model="qwen3.5:4b", max_iterations=8)
        session.add(task)
        await session.commit()
        await session.refresh(task)
        task_id = task.id

    responses = iter(
        [
            ModelResult(
                content=json.dumps(
                    {
                        "objective": "Design a lightweight RAG pipeline",
                        "steps": [
                            {"step_id": 1, "title": "Choose chunking", "instruction": "Outline chunk size."},
                            {"step_id": 2, "title": "Pick vector store", "instruction": "Recommend FAISS."},
                        ],
                    }
                ),
                model="qwen3.5:4b",
                provider="ollama",
                prompt_tokens=40,
                completion_tokens=30,
                latency_ms=10,
            ),
            ModelResult(content='{"tool": "none", "query": "", "reason": "design decision"}', model="qwen3.5:4b", provider="ollama", prompt_tokens=0, completion_tokens=0, latency_ms=10),
            ModelResult(content="Use 500-token chunks with 80 overlap.", model="qwen3.5:4b", provider="ollama", prompt_tokens=30, completion_tokens=15, latency_ms=10),
            ModelResult(content='{"tool": "none", "query": "", "reason": "design decision"}', model="qwen3.5:4b", provider="ollama", prompt_tokens=0, completion_tokens=0, latency_ms=10),
            ModelResult(content="Use FAISS IndexFlatIP locally.", model="qwen3.5:4b", provider="ollama", prompt_tokens=35, completion_tokens=15, latency_ms=10),
            ModelResult(
                content=json.dumps(
                    {
                        "strengths": ["Clear local design"],
                        "gaps": [],
                        "unsupported_claims": [],
                        "summary": "All key RAG components covered.",
                    }
                ),
                model="qwen3.5:4b",
                provider="ollama",
                prompt_tokens=50,
                completion_tokens=20,
                latency_ms=10,
            ),
            ModelResult(
                content=json.dumps({"approved": True, "score": 9, "feedback": "Concise and accurate.", "revision_instruction": ""}),
                model="qwen3.5:4b",
                provider="ollama",
                prompt_tokens=40,
                completion_tokens=15,
                latency_ms=10,
            ),
            ModelResult(content="# Lightweight RAG Pipeline\nUse 500-token chunks and FAISS.", model="qwen3.5:4b", provider="ollama", prompt_tokens=60, completion_tokens=25, latency_ms=10),
        ]
    )

    async def fake_generate(messages, model=None, **kwargs):
        return next(responses)

    with patch("app.agents.graph.generate_with_metadata", side_effect=fake_generate):
        await run_agent_task(task_id, "Design a lightweight RAG pipeline", "qwen3.5:4b", 8)

    async with database.SessionLocal() as session:
        saved = await session.get(database.AgentTask, task_id)
        assert saved is not None
        assert saved.status == "completed"
        assert "FAISS" in (saved.final_answer or "")
        assert saved.prompt_tokens == 255
        assert saved.completion_tokens == 120
        assert saved.duration_ms is not None

    with TestClient(app) as client:
        res_task = client.get(f"/api/v1/agents/tasks/{task_id}")
        assert res_task.status_code == 200
        assert res_task.json()["status"] == "completed"

        res_events = client.get(f"/api/v1/agents/tasks/{task_id}/events")
        assert res_events.status_code == 200
        agents_seen = [e["agent_name"] for e in res_events.json()]
        assert "planner" in agents_seen
        assert "supervisor" in agents_seen
        assert "executor" in agents_seen
        assert "analyzer" in agents_seen
        assert "critic" in agents_seen
        assert "writer" in agents_seen


@pytest.mark.anyio
async def test_agent_budget_limit():
    async with database.engine.begin() as conn:
        await conn.run_sync(database.Base.metadata.create_all)

    async with database.SessionLocal() as session:
        task = database.AgentTask(goal="Budget test", model="qwen3.5:4b", max_iterations=2)
        session.add(task)
        await session.commit()
        await session.refresh(task)
        task_id = task.id

    async def fake_generate(messages, model=None, **kwargs):
        return ModelResult(
            content="Budgeted output",
            model="qwen3.5:4b",
            provider="ollama",
            prompt_tokens=10,
            completion_tokens=5,
            latency_ms=5,
        )

    with patch("app.agents.graph.generate_with_metadata", side_effect=fake_generate):
        await run_agent_task(task_id, "Budget test", "qwen3.5:4b", 2)

    async with database.SessionLocal() as session:
        saved = await session.get(database.AgentTask, task_id)
        assert saved is not None
        assert saved.status == "budget_exceeded"
        assert saved.final_answer == "Budgeted output"


def test_agent_task_not_found():
    with TestClient(app) as client:
        assert client.get("/api/v1/agents/tasks/missing-id").status_code == 404
        assert client.get("/api/v1/agents/tasks/missing-id/events").status_code == 404
