"""Phase 1 security regression tests: SSRF, HttpOnly refresh cookies, and cross-user data isolation."""

import socket
from unittest.mock import AsyncMock, patch
import pytest
from fastapi.testclient import TestClient
from app import database
from app.config import settings
from app.main import app
from app.services.crypto import encrypt_secret
from app.services.model_gateway import ModelUnavailable, _resolve_user_byok_credentials
from app.services.providers import (
    build_pinned_request,
    resolve_and_validate_public_host,
    test_provider_connection as probe_provider_connection,
    validate_provider_base_url,
)
from app.services.rag.extractor import ExtractionError
from app.services.rag.web_loader import validate_public_url


@pytest.mark.parametrize(
    "blocked_url",
    [
        "https://127.0.0.1/v1",
        "https://[::1]/v1",
        "https://0.0.0.0/v1",
        "https://[::]/v1",
        "https://10.0.0.1/v1",
        "https://172.16.0.5/v1",
        "https://192.168.1.10/v1",
        "https://169.254.169.254/latest/meta-data",
        "https://[fd00:ec2::254]/latest/meta-data",
        "https://100.64.0.1/v1",
        "https://224.0.0.1/v1",
        "https://[fc00::1]/v1",
        "https://[::ffff:127.0.0.1]/v1",
        "https://[::ffff:169.254.169.254]/latest/meta-data",
        "https://[::127.0.0.1]/v1",
        "https://localhost/v1",
        "https://metadata.google.internal/computeMetadata/v1",
        "https://metadata.goog/computeMetadata/v1",
        "https://internal.service.local/v1",
        "https://db.internal/v1",
        "https://user:pass@api.openai.com/v1",
    ],
)
def test_ssrf_blocks_all_prohibited_destinations_in_production(monkeypatch, blocked_url):
    monkeypatch.setattr(settings, "env", "production")
    with pytest.raises(ValueError):
        validate_provider_base_url(blocked_url, allow_local=False)


def test_ssrf_blocks_dns_returning_mixed_public_and_private_ips():
    mixed_dns = [
        (2, 1, 6, "", ("93.184.216.34", 443)),
        (2, 1, 6, "", ("169.254.169.254", 443)),
    ]
    with patch("app.services.providers.socket.getaddrinfo", return_value=mixed_dns):
        with pytest.raises(ValueError, match="blocked"):
            resolve_and_validate_public_host("dual-homed.example.com", 443)


def test_ssrf_allows_public_https_provider_url(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    public_dns = [(2, 1, 6, "", ("93.184.216.34", 443))]
    with patch("app.services.providers.socket.getaddrinfo", return_value=public_dns):
        assert validate_provider_base_url("https://api.openai.com/v1", allow_local=False) == "https://api.openai.com/v1"


@pytest.mark.anyio
async def test_provider_connection_revalidates_url_and_disables_redirects(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    ok, _, _, err = await probe_provider_connection("custom", "https://169.254.169.254/latest", "sk-test")
    assert ok is False
    assert err and "blocked" in err.lower()

    captured_kwargs = {}

    class DummyClient:
        def __init__(self, **kwargs):
            captured_kwargs.update(kwargs)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, headers=None, extensions=None):
            captured_kwargs["url"] = url
            captured_kwargs["headers"] = headers
            captured_kwargs["extensions"] = extensions
            class DummyResp:
                def raise_for_status(self):
                    return None

                def json(self):
                    return {"data": [{"id": "gpt-4o-mini"}]}

            return DummyResp()

    public_dns = [(2, 1, 6, "", ("93.184.216.34", 443))]
    with (
        patch("app.services.providers.socket.getaddrinfo", return_value=public_dns),
        patch("app.services.providers.httpx.AsyncClient", DummyClient),
    ):
        ok, _, models, err = await probe_provider_connection("openai", "https://api.openai.com/v1", "sk-test")
    assert ok is True
    assert err is None
    assert models == ["gpt-4o-mini"]
    assert captured_kwargs.get("follow_redirects") is False
    assert captured_kwargs["url"].startswith("https://93.184.216.34/")
    assert captured_kwargs["headers"]["Host"] == "api.openai.com"
    assert captured_kwargs["extensions"]["sni_hostname"] == "api.openai.com"


def test_build_pinned_request_preserves_sni_host_and_ipv6_brackets():
    url_v4, headers_v4, ext_v4 = build_pinned_request("https://api.openai.com/v1/models", ["93.184.216.34"])
    assert url_v4 == "https://93.184.216.34/v1/models"
    assert headers_v4 == {"Host": "api.openai.com"}
    assert ext_v4 == {"sni_hostname": "api.openai.com"}

    url_v6, headers_v6, ext_v6 = build_pinned_request("https://example.com:8443/path", ["2001:db8::1"])
    assert url_v6 == "https://[2001:db8::1]:8443/path"
    assert headers_v6 == {"Host": "example.com:8443"}
    assert ext_v6 == {"sni_hostname": "example.com"}


def test_refresh_token_cookie_only_and_secure_attributes(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-cookie-only-refresh-test")
    monkeypatch.setattr(settings, "encryption_key", "strong-enc-key-for-cookie-only-refresh-test")

    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "cookie-sec@example.com", "password": "strongpassword1", "display_name": "Cookie User"},
        )
        assert reg.status_code == 201
        body = reg.json()
        assert "access_token" in body
        assert "refresh_token" not in body

        set_cookie = reg.headers.get("set-cookie", "")
        assert "aether_refresh=" in set_cookie
        assert "httponly" in set_cookie.lower()
        assert "secure" in set_cookie.lower()
        assert "samesite=none" in set_cookie.lower()
        assert "path=/api/v1/auth" in set_cookie.lower()

        # Refresh without cookie must fail even if a JSON body includes refresh_token
        client.cookies.clear()
        no_cookie = client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": "forged-body-token"},
            headers={"Origin": "http://localhost:3000"},
        )
        assert no_cookie.status_code == 401


@pytest.mark.anyio
async def test_cross_user_data_isolation_conversations_docs_workspaces_providers_graph(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-cross-user-isolation-test")

    with TestClient(app) as client:
        alice = client.post(
            "/api/v1/auth/register",
            json={"email": "alice-iso@example.com", "password": "strongpassword1", "display_name": "Alice Iso"},
        ).json()
        bob = client.post(
            "/api/v1/auth/register",
            json={"email": "bob-iso@example.com", "password": "strongpassword1", "display_name": "Bob Iso"},
        ).json()
        alice_h = {"Authorization": f"Bearer {alice['access_token']}"}
        bob_h = {"Authorization": f"Bearer {bob['access_token']}"}

        # 1. Conversations
        conv_id = client.post("/api/v1/conversations", headers=alice_h).json()["id"]
        assert client.get("/api/v1/conversations", headers=bob_h).json() == []
        assert client.get(f"/api/v1/conversations/{conv_id}/messages", headers=bob_h).status_code == 404
        assert client.delete(f"/api/v1/conversations/{conv_id}", headers=bob_h).status_code == 404

        # 2. Documents
        with patch("app.routers.knowledge.embed_texts", new=AsyncMock(return_value=[[0.1, 0.2, 0.3]])):
            upload = client.post(
                "/api/v1/documents",
                files={"file": ("secret.txt", b"Alice private knowledge document", "text/plain")},
                headers=alice_h,
            )
        assert upload.status_code == 201
        doc_id = upload.json()["id"]
        assert client.get("/api/v1/documents", headers=bob_h).json() == []
        assert client.delete(f"/api/v1/documents/{doc_id}", headers=bob_h).status_code == 404

        # 3. Workspaces & audit logs
        ws_id = client.get("/api/v1/workspaces", headers=alice_h).json()[0]["id"]
        assert client.get(f"/api/v1/workspaces/{ws_id}/members", headers=bob_h).status_code == 404
        assert client.post(
            f"/api/v1/workspaces/{ws_id}/members",
            json={"email": "bob-iso@example.com", "role": "admin"},
            headers=bob_h,
        ).status_code == 404
        assert client.get(f"/api/v1/workspaces/{ws_id}/audit-logs", headers=bob_h).status_code == 404

        # 4. Provider credentials
        cfg = client.post(
            "/api/v1/providers",
            json={"provider": "openai", "api_key": "sk-alice-private-key-9999"},
            headers=alice_h,
        ).json()
        assert client.get("/api/v1/providers", headers=bob_h).json() == []
        assert client.post(f"/api/v1/providers/{cfg['id']}/test", headers=bob_h).status_code == 404
        assert client.delete(f"/api/v1/providers/{cfg['id']}", headers=bob_h).status_code == 404

        # 5. Knowledge Graph nodes & edges seeded for Alice MUST be invisible to Bob
        async with database.SessionLocal() as session:
            e1 = database.KnowledgeEntity(
                user_id=alice["user"]["id"],
                normalized_name="aether core",
                name="Aether Core",
                entity_type="system",
            )
            e2 = database.KnowledgeEntity(
                user_id=alice["user"]["id"],
                normalized_name="secret vault",
                name="Secret Vault",
                entity_type="system",
            )
            session.add_all([e1, e2])
            await session.flush()
            session.add(
                database.KnowledgeRelation(
                    source_entity_id=e1.id,
                    target_entity_id=e2.id,
                    relation="protects",
                    evidence="Alice private relation",
                )
            )
            await session.commit()

        alice_graph = client.get("/api/v1/graph", headers=alice_h)
        assert alice_graph.status_code == 200
        assert len(alice_graph.json()["nodes"]) == 2
        assert len(alice_graph.json()["edges"]) == 1

        bob_graph = client.get("/api/v1/graph", headers=bob_h)
        assert bob_graph.status_code == 200
        assert bob_graph.json()["nodes"] == []
        assert bob_graph.json()["edges"] == []


def test_ssrf_dns_failure_fails_closed():
    with patch("app.services.providers.socket.getaddrinfo", side_effect=socket.gaierror("NXDOMAIN")):
        with pytest.raises(ValueError, match="Could not resolve"):
            resolve_and_validate_public_host("nonexistent.invalid", 443)


def test_web_loader_blocks_metadata_credentials_and_mixed_dns():
    with pytest.raises(ExtractionError):
        validate_public_url("https://user:pass@example.com/page")
    with pytest.raises(ExtractionError):
        validate_public_url("http://169.254.169.254/latest/meta-data")
    mixed_dns = [
        (2, 1, 6, "", ("93.184.216.34", 443)),
        (2, 1, 6, "", ("127.0.0.1", 443)),
    ]
    with patch("app.services.providers.socket.getaddrinfo", return_value=mixed_dns):
        with pytest.raises(ExtractionError):
            validate_public_url("https://mixed.example.com/doc")


def test_providers_http_endpoint_rejects_ssrf_in_production(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-http-ssrf-test-123456")
    monkeypatch.setattr(settings, "encryption_key", "strong-enc-key-for-http-ssrf-test-123456")

    with TestClient(app) as client:
        user = client.post(
            "/api/v1/auth/register",
            json={"email": "ssrf-http@example.com", "password": "strongpassword1", "display_name": "SSRF Test"},
        ).json()
        headers = {"Authorization": f"Bearer {user['access_token']}"}
        res = client.post(
            "/api/v1/providers",
            json={
                "provider": "custom",
                "base_url": "https://169.254.169.254/latest/meta-data",
                "api_key": "sk-test-123456",
            },
            headers=headers,
        )
        assert res.status_code == 400


@pytest.mark.anyio
async def test_model_gateway_revalidates_stored_base_url_in_production(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "encryption_key", "strong-enc-key-for-gateway-ssrf-test-123")
    await database.init_db()

    async with database.SessionLocal() as session:
        user = database.User(
            email="stored-ssrf@example.com",
            display_name="Stored SSRF",
            password_hash="dummy",
            is_active=1,
        )
        session.add(user)
        await session.flush()
        session.add(
            database.ProviderConfig(
                user_id=user.id,
                provider="custom",
                display_name="Evil",
                base_url="https://169.254.169.254/latest/meta-data",
                api_key_encrypted=encrypt_secret("sk-secret-key"),
                masked_key="••••••-key",
                default_model="evil-model",
                enabled=1,
            )
        )
        await session.commit()
        uid = user.id

    with pytest.raises(ModelUnavailable, match="blocked"):
        await _resolve_user_byok_credentials(uid, "custom")


def test_csrf_protection_on_refresh_and_logout_in_production(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-csrf-test-123456789")
    monkeypatch.setattr(settings, "encryption_key", "strong-enc-key-for-csrf-test-123456789")
    monkeypatch.setattr(settings, "cors_origins", "https://aether-ai-lac-alpha.vercel.app")

    with TestClient(app, base_url="https://testserver") as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "csrf-sec@example.com", "password": "strongpassword1", "display_name": "CSRF User"},
        )
        assert reg.status_code == 201

        # Missing or evil Origin rejected on /refresh and /logout
        assert client.post("/api/v1/auth/refresh").status_code == 403
        assert client.post("/api/v1/auth/refresh", headers={"Origin": "https://evil.example"}).status_code == 403
        assert client.post("/api/v1/auth/logout").status_code == 403
        assert client.post("/api/v1/auth/logout", headers={"Origin": "https://evil.example"}).status_code == 403

        # Allowed Origin succeeds
        ok_headers = {"Origin": "https://aether-ai-lac-alpha.vercel.app"}
        assert client.post("/api/v1/auth/refresh", headers=ok_headers).status_code == 200
        assert client.post("/api/v1/auth/logout", headers=ok_headers).status_code == 200
