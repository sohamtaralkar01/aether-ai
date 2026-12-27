from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from app.config import settings
from app.main import app


def test_auth_register_login_isolation_and_401(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "test-secret-for-unit-tests")

    with TestClient(app) as client:
        # Unauthenticated request rejected when auth_required=True
        assert client.get("/api/v1/conversations").status_code == 401
        assert client.get("/api/v1/analytics").status_code == 401

        # Register User A
        reg_a = client.post(
            "/api/v1/auth/register",
            json={"email": "alice@example.com", "password": "password123", "display_name": "Alice"},
        )
        assert reg_a.status_code == 201
        token_a = reg_a.json()["access_token"]
        headers_a = {"Authorization": f"Bearer {token_a}"}

        # Register User B
        reg_b = client.post(
            "/api/v1/auth/register",
            json={"email": "bob@example.com", "password": "password123", "display_name": "Bob"},
        )
        assert reg_b.status_code == 201
        token_b = reg_b.json()["access_token"]
        headers_b = {"Authorization": f"Bearer {token_b}"}

        # Wrong password rejected
        bad_login = client.post(
            "/api/v1/auth/login",
            json={"email": "alice@example.com", "password": "wrong-password"},
        )
        assert bad_login.status_code == 401

        # User A creates a conversation & memory note
        with patch("app.routers.chat.generate", new=AsyncMock(return_value=("Hi Alice", "qwen3.5:4b"))):
            chat_a = client.post("/api/v1/chat", json={"message": "Hello"}, headers=headers_a)
        assert chat_a.status_code == 200
        conv_a_id = chat_a.json()["conversation_id"]

        mem_a = client.post(
            "/api/v1/memory",
            json={"topic": "secret", "content": "Alice private note"},
            headers=headers_a,
        )
        assert mem_a.status_code == 201
        mem_a_id = mem_a.json()["id"]

        # User B cannot see or delete User A's data
        assert client.get("/api/v1/conversations", headers=headers_b).json() == []
        assert client.get(f"/api/v1/conversations/{conv_a_id}/messages", headers=headers_b).status_code == 404
        assert client.delete(f"/api/v1/conversations/{conv_a_id}", headers=headers_b).status_code == 404
        assert client.get("/api/v1/memory", headers=headers_b).json() == []
        assert client.delete(f"/api/v1/memory/{mem_a_id}", headers=headers_b).status_code == 404
        assert client.get("/api/v1/analytics", headers=headers_b).json()["conversations"] == 0

        # User A sees their own data
        assert len(client.get("/api/v1/conversations", headers=headers_a).json()) == 1
        assert client.get("/api/v1/analytics", headers=headers_a).json()["conversations"] == 1


def test_rate_limiting_returns_429(monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_read_per_minute", 2)

    with TestClient(app) as client:
        assert client.get("/api/v1/conversations").status_code == 200
        assert client.get("/api/v1/conversations").status_code == 200
        limited = client.get("/api/v1/conversations")
        assert limited.status_code == 429
        assert "Retry-After" in limited.headers


def test_production_cors_rejects_wildcard(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "cors_origins", "*, https://aether.vercel.app/")
    assert settings.allowed_origins == ["https://aether.vercel.app"]
