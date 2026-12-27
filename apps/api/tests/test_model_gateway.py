from unittest.mock import AsyncMock, patch
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.services import model_gateway
from app.services.model_gateway import ModelResult, ModelUnavailable, _resolve_provider


def test_resolve_provider():
    assert _resolve_provider("qwen3.5:4b") == ("ollama", "qwen3.5:4b")
    assert _resolve_provider("ollama:llama3.2:3b") == ("ollama", "llama3.2:3b")
    assert _resolve_provider("openai:gpt-4o-mini") == ("openai_compatible", "gpt-4o-mini")


@pytest.mark.anyio
async def test_gateway_fallback_and_retry(monkeypatch):
    monkeypatch.setattr(model_gateway.settings, "fallback_model", "backup-model")
    monkeypatch.setattr(model_gateway.settings, "max_retries", 0)

    calls: list[str] = []

    async def fake_ollama(messages, model_name, temperature, num_ctx, max_tokens=None):
        calls.append(model_name)
        if model_name == "primary-down":
            raise ModelUnavailable("down")
        return ModelResult(
            content="fallback ok",
            model=model_name,
            provider="ollama",
            prompt_tokens=10,
            completion_tokens=5,
            latency_ms=12,
        )

    monkeypatch.setattr(model_gateway, "_call_ollama", fake_ollama)
    result = await model_gateway.generate_with_metadata(
        [{"role": "user", "content": "hi"}], model="primary-down"
    )
    assert calls == ["primary-down", "backup-model"]
    assert result.content == "fallback ok"
    assert result.prompt_tokens == 10
    assert result.completion_tokens == 5


def test_models_endpoint():
    fake_models = [
        {
            "id": "qwen3.5:4b",
            "name": "qwen3.5:4b",
            "provider": "ollama",
            "local": True,
            "size_gb": 3.73,
            "is_default": True,
            "context_limit": 4096,
        }
    ]
    with TestClient(app) as client:
        with patch("app.routers.models.list_available_models", new=AsyncMock(return_value=fake_models)):
            res = client.get("/api/v1/models")
    assert res.status_code == 200
    body = res.json()
    assert body["default_model"] == "qwen3.5:4b"
    assert len(body["models"]) == 1
    assert body["models"][0]["id"] == "qwen3.5:4b"
