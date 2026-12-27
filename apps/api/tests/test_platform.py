import json
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from app.main import app
from app.services.model_gateway import ModelResult


def test_graph_extract_dedup_analytics_and_system_info():
    fake_res = ModelResult(
        content=json.dumps(
            {
                "entities": [
                    {"name": "AETHER", "type": "platform"},
                    {"name": "FastAPI", "type": "technology"},
                    {"name": "fastapi", "type": "technology"},
                ],
                "relations": [
                    {"source": "AETHER", "target": "FastAPI", "relation": "uses", "evidence": "Built with FastAPI backend."},
                ],
            }
        ),
        model="qwen3.5:4b",
        provider="ollama",
        prompt_tokens=30,
        completion_tokens=20,
    )

    with TestClient(app) as client:
        with patch("app.services.graph_extractor.generate_with_metadata", new=AsyncMock(return_value=fake_res)):
            ext = client.post(
                "/api/v1/graph/extract",
                json={"text": "AETHER is an AI platform built with a FastAPI backend and SQLite storage."},
            )
        assert ext.status_code == 200
        assert ext.json()["added_entities"] == 2  # FastAPI deduplicated
        assert ext.json()["added_relations"] == 1

        graph = client.get("/api/v1/graph")
        assert graph.status_code == 200
        assert len(graph.json()["nodes"]) == 2
        assert len(graph.json()["edges"]) == 1

        analytics = client.get("/api/v1/analytics")
        assert analytics.status_code == 200
        a = analytics.json()
        assert a["knowledge_entities"] == 2
        assert a["knowledge_relations"] == 1

        info = client.get("/api/v1/system/info")
        assert info.status_code == 200
        body = info.json()
        assert body["version"] == "0.5.0"
        assert "openai_api_key" not in body
        assert "tavily_api_key" not in body
