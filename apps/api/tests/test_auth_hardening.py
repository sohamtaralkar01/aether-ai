import base64
import json
from unittest.mock import AsyncMock, patch
import pytest
from fastapi.testclient import TestClient
from app.config import settings
from app.main import app
from app.services.auth import decode_access_token


def test_blank_password_rejected():
    with TestClient(app) as client:
        res = client.post(
            "/api/v1/auth/register",
            json={"email": "blank@example.com", "password": "          ", "display_name": "Blank"},
        )
        assert res.status_code == 422


def test_jwt_header_alg_enforced(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-alg-enforcement-test")
    header = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).rstrip(b"=").decode()
    payload = base64.urlsafe_b64encode(json.dumps({"sub": "u1", "exp": 9999999999}).encode()).rstrip(b"=").decode()
    assert decode_access_token(f"{header}.{payload}.sig") is None


def test_prod_requires_encryption_key(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-prod-check-123456")
    monkeypatch.setattr(settings, "encryption_key", "")
    with pytest.raises(RuntimeError, match="AETHER_ENCRYPTION_KEY"):
        settings.validate_production_security()


def test_refresh_reuse_revokes_all_user_sessions(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-reuse-detection-test")

    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "reuse@example.com", "password": "strongpassword1", "display_name": "Reuse"},
        )
        assert reg.status_code == 201
        assert "refresh_token" not in reg.json()
        r1 = reg.cookies.get("aether_refresh")
        assert r1

        # Normal cookie rotation produces r2
        ref = client.post("/api/v1/auth/refresh")
        assert ref.status_code == 200
        assert "refresh_token" not in ref.json()
        r2 = ref.cookies.get("aether_refresh")
        assert r2 and r2 != r1

        # Reusing revoked r1 cookie triggers reuse detection and revokes r2 too
        client.cookies.clear()
        client.cookies.set("aether_refresh", r1)
        assert client.post("/api/v1/auth/refresh").status_code == 401
        client.cookies.clear()
        client.cookies.set("aether_refresh", r2)
        assert client.post("/api/v1/auth/refresh").status_code == 401


def test_login_per_email_rate_limit(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-login-rl-test-123")

    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/register",
            json={"email": "victim@example.com", "password": "strongpassword1", "display_name": "Victim"},
        )
        statuses = []
        for i in range(11):
            res = client.post(
                "/api/v1/auth/login",
                json={"email": "victim@example.com", "password": "wrong-password"},
                headers={"X-Forwarded-For": f"10.0.0.{i}"},
            )
            statuses.append(res.status_code)
        assert 429 in statuses


def test_agent_task_rejects_foreign_conversation_id(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-idor-check-12345")

    with TestClient(app) as client:
        alice = client.post(
            "/api/v1/auth/register",
            json={"email": "alice-idor@example.com", "password": "strongpassword1", "display_name": "Alice"},
        ).json()
        bob = client.post(
            "/api/v1/auth/register",
            json={"email": "bob-idor@example.com", "password": "strongpassword1", "display_name": "Bob"},
        ).json()
        alice_h = {"Authorization": f"Bearer {alice['access_token']}"}
        bob_h = {"Authorization": f"Bearer {bob['access_token']}"}

        conv_id = client.post("/api/v1/conversations", headers=alice_h).json()["id"]
        with patch("app.routers.agents.run_agent_task", new=AsyncMock(return_value=None)):
            res = client.post(
                "/api/v1/agents/tasks",
                json={"goal": "Try linking Alice convo", "conversation_id": conv_id},
                headers=bob_h,
            )
        assert res.status_code == 404
