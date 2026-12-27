from unittest.mock import AsyncMock, patch
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.services.model_gateway import ModelResult


def test_conversations_and_chat_persistence():
    with TestClient(app) as client:
        fake = ModelResult(content="Hello from AETHER!", model="qwen3.5:4b", provider="ollama")
        with patch("app.routers.chat.generate_with_metadata", new=AsyncMock(return_value=fake)):
            res = client.post("/api/v1/chat", json={"message": "Say hello"})
        assert res.status_code == 200
        body = res.json()
        assert body["model"] == "qwen3.5:4b"
        assert body["message"]["role"] == "assistant"
        assert body["message"]["content"] == "Hello from AETHER!"
        conv_id = body["conversation_id"]

        convs = client.get("/api/v1/conversations")
        assert convs.status_code == 200
        assert any(c["id"] == conv_id for c in convs.json())

        msgs = client.get(f"/api/v1/conversations/{conv_id}/messages")
        assert msgs.status_code == 200
        items = msgs.json()
        assert len(items) == 2
        assert items[0]["role"] == "user"
        assert items[0]["content"] == "Say hello"
        assert items[1]["role"] == "assistant"
        assert items[1]["content"] == "Hello from AETHER!"


def test_missing_conversation_returns_404():
    with TestClient(app) as client:
        res = client.get("/api/v1/conversations/nonexistent-id/messages")
        assert res.status_code == 404


def test_delete_conversation():
    with TestClient(app) as client:
        created = client.post("/api/v1/conversations")
        assert created.status_code == 200
        conv_id = created.json()["id"]

        deleted = client.delete(f"/api/v1/conversations/{conv_id}")
        assert deleted.status_code == 200
        assert deleted.json()["deleted"] is True
        assert client.get(f"/api/v1/conversations/{conv_id}/messages").status_code == 404
