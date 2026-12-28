from unittest.mock import AsyncMock, patch
import pytest
from fastapi.testclient import TestClient
from app.config import settings
from app.main import app
from app.services.crypto import decrypt_secret, encrypt_secret, mask_secret
from app.services.providers import validate_provider_base_url


def test_crypto_encrypt_decrypt_and_mask():
    raw = "sk-test-super-secret-value-9876"
    token = encrypt_secret(raw)
    assert raw not in token
    assert decrypt_secret(token) == raw
    assert mask_secret(raw) == "••••••9876"


def test_ssrf_blocks_localhost_in_production(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    with pytest.raises(ValueError):
        validate_provider_base_url("http://127.0.0.1:11434", allow_local=False)
    with pytest.raises(ValueError):
        validate_provider_base_url("http://api.openai.com/v1", allow_local=False)
    fake_public = [(2, 1, 6, "", ("93.184.216.34", 443))]
    with patch("app.services.providers.socket.getaddrinfo", return_value=fake_public):
        assert validate_provider_base_url("https://api.openai.com/v1", allow_local=False) == "https://api.openai.com/v1"


def test_provider_hub_crud_isolation_and_no_key_leak(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-test-secret-for-phase-6-hub")

    with TestClient(app) as client:
        alice = client.post(
            "/api/v1/auth/register",
            json={"email": "alice-hub@example.com", "password": "password123", "display_name": "Alice"},
        ).json()
        bob = client.post(
            "/api/v1/auth/register",
            json={"email": "bob-hub@example.com", "password": "password123", "display_name": "Bob"},
        ).json()
        alice_h = {"Authorization": f"Bearer {alice['access_token']}"}
        bob_h = {"Authorization": f"Bearer {bob['access_token']}"}

        # Catalog lists 11 providers (including Sarvam AI)
        catalog = client.get("/api/v1/providers/catalog", headers=alice_h)
        assert catalog.status_code == 200
        assert len(catalog.json()) == 11

        # Add OpenAI key for Alice — raw key MUST never appear in response
        secret_key = "sk-live-secret-key-abcd"
        created = client.post(
            "/api/v1/providers",
            json={"provider": "openai", "api_key": secret_key, "is_default": True},
            headers=alice_h,
        )
        assert created.status_code == 201
        body = created.json()
        assert secret_key not in str(body)
        assert body["masked_key"] == "••••••abcd"
        cfg_id = body["id"]

        # Bob cannot view, test, or delete Alice's provider config
        assert client.get("/api/v1/providers", headers=bob_h).json() == []
        assert client.post(f"/api/v1/providers/{cfg_id}/test", headers=bob_h).status_code == 404
        assert client.delete(f"/api/v1/providers/{cfg_id}", headers=bob_h).status_code == 404

        # Alice tests connection (mocked)
        with patch(
            "app.routers.providers.test_provider_connection",
            new=AsyncMock(return_value=(True, 142, ["gpt-4o-mini"], None)),
        ):
            tested = client.post(f"/api/v1/providers/{cfg_id}/test", headers=alice_h)
        assert tested.status_code == 200
        assert tested.json()["ok"] is True
        assert tested.json()["latency_ms"] == 142

        # Delete
        assert client.delete(f"/api/v1/providers/{cfg_id}", headers=alice_h).status_code == 200
        assert client.get("/api/v1/providers", headers=alice_h).json() == []


def test_environment_aware_status_in_production(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-test-secret-for-prod-status-check")
    monkeypatch.setattr(settings, "encryption_key", "strong-enc-key-for-prod-status-check")
    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "status-check@example.com", "password": "password123", "display_name": "Checker"},
        ).json()
        res = client.get("/api/v1/providers/status", headers={"Authorization": f"Bearer {reg['access_token']}"})
    assert res.status_code == 200
    assert res.json()["qwen"]["available"] is False
    assert res.json()["qwen"]["environment"] == "local_only"
