import pytest
from fastapi.testclient import TestClient
from app.config import settings
from app.main import app
from app.services.model_gateway import estimate_cost_usd
from app.services.rag.extractor import validate_upload
from app.services.rag.retriever import _bm25_scores, _tokenize
from app.services.rag.web_loader import validate_public_url
from app.services.rag.extractor import ExtractionError


def test_devanagari_hindi_tokenizer_and_bm25():
    tokens = _tokenize("हाइब्रिड RAG में FAISS वेक्टर सर्च का उपयोग होता है।")
    assert "हाइब्रिड" in tokens
    assert "rag" in tokens
    assert "faiss" in tokens
    assert "में" not in tokens  # Hindi stopword filtered

    docs = [
        "Authentication uses scrypt password hashing.",
        "हाइब्रिड RAG में FAISS वेक्टर सर्च और BM25 का उपयोग होता है।",
    ]
    scores = _bm25_scores("FAISS वेक्टर सर्च कैसे काम करता है?", docs)
    assert scores[1] > scores[0]


def test_code_file_extension_allowed():
    name, ext = validate_upload("agent_router.py", 420, 15)
    assert name == "agent_router.py"
    assert ext == "py"


def test_webpage_ssrf_blocks_localhost():
    with pytest.raises(ExtractionError):
        validate_public_url("http://127.0.0.1:8000/health")
    with pytest.raises(ExtractionError):
        validate_public_url("http://localhost:11434/api/tags")


def test_cost_estimator():
    cost = estimate_cost_usd("openai:gemini-2.5-flash", 1000, 500)
    assert cost is not None and cost > 0
    assert estimate_cost_usd("qwen3.5:4b", 1000, 500) is None


def test_agent_sse_stream_endpoint(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-sse-stream-test-123")

    with TestClient(app) as client:
        alice = client.post(
            "/api/v1/auth/register",
            json={"email": "alice-sse@example.com", "password": "strongpassword1", "display_name": "Alice"},
        ).json()
        headers = {"Authorization": f"Bearer {alice['access_token']}"}

        # Create task and cancel immediately so SSE stream closes with terminal event
        from unittest.mock import AsyncMock, patch
        with patch("app.routers.agents.run_agent_task", new=AsyncMock(return_value=None)):
            task_id = client.post(
                "/api/v1/agents/tasks",
                json={"goal": "Stream test goal", "max_iterations": 4},
                headers=headers,
            ).json()["id"]
        client.post(f"/api/v1/agents/tasks/{task_id}/cancel", headers=headers)

        stream_res = client.get(f"/api/v1/agents/tasks/{task_id}/stream", headers=headers)
        assert stream_res.status_code == 200
        assert "text/event-stream" in stream_res.headers["content-type"]
        assert "event: done" in stream_res.text
        assert "cancelled" in stream_res.text
