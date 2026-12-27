import asyncio
import httpx
import pytest
from fastapi.testclient import TestClient
from app import database
from app.config import settings
from app.main import app
from app.services.crypto import encrypt_secret
from app.services.free_trial import FreeTrialExceeded, get_free_trial_status
from app.services.model_gateway import ModelUnavailable, generate_with_metadata


def _install_fake_gemini(monkeypatch, seen_auth: list[str]):
    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, json=None):
            seen_auth.append((headers or {}).get("Authorization", ""))
            req = httpx.Request("POST", url)
            return httpx.Response(
                200,
                request=req,
                json={
                    "choices": [{"message": {"content": "trial-reply"}}],
                    "usage": {"prompt_tokens": 3, "completion_tokens": 2},
                },
            )

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)


def test_free_trial_per_user_limit_and_status_endpoint(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-free-trial-test-123")
    monkeypatch.setattr(settings, "encryption_key", "strong-encryption-key-for-trial-1234")
    monkeypatch.setattr(settings, "gemini_api_key", "AIzaSERVER-TRIAL-KEY-99999")
    monkeypatch.setattr(settings, "openai_api_key", "")
    monkeypatch.setattr(settings, "free_trial_enabled", True)
    monkeypatch.setattr(settings, "free_trial_model", "gemini-3.5-flash")
    monkeypatch.setattr(settings, "free_trial_per_user_daily", 2)
    monkeypatch.setattr(settings, "free_trial_global_daily", 100)
    monkeypatch.setattr(settings, "max_retries", 0)

    seen_auth: list[str] = []
    _install_fake_gemini(monkeypatch, seen_auth)

    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "trial1@example.com", "password": "strongpassword1", "display_name": "Trial1"},
        ).json()
        headers = {"Authorization": f"Bearer {reg['access_token']}"}

        # Initial status shows 2/2 remaining and never leaks the server key.
        st0 = client.get("/api/v1/chat/trial-status", headers=headers)
        assert st0.status_code == 200
        assert st0.json()["remaining_today"] == 2
        assert st0.json()["has_own_gemini_key"] is False
        assert "AIzaSERVER-TRIAL-KEY-99999" not in st0.text

        # First 2 chat messages succeed using the server key.
        r1 = client.post("/api/v1/chat", headers=headers, json={"message": "hi 1", "model": "gemini:gemini-3.5-flash"})
        assert r1.status_code == 200
        assert r1.json()["trial_remaining"] == 1
        r2 = client.post("/api/v1/chat", headers=headers, json={"message": "hi 2", "model": "openai:gemini-3.5-flash"})
        assert r2.status_code == 200
        assert r2.json()["trial_remaining"] == 0

        # 3rd message hits per-user cap -> HTTP 429 asking for Model Hub BYOK key.
        r3 = client.post("/api/v1/chat", headers=headers, json={"message": "hi 3", "model": "gemini:gemini-3.5-flash"})
        assert r3.status_code == 429
        assert "model hub" in r3.json()["detail"].lower()
        assert "AIzaSERVER-TRIAL-KEY-99999" not in r3.text
        assert len(seen_auth) == 2


def test_free_trial_global_daily_cap_enforced_across_users(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-global-cap-test-123")
    monkeypatch.setattr(settings, "encryption_key", "strong-encryption-key-for-gcap-12345")
    monkeypatch.setattr(settings, "gemini_api_key", "AIzaSERVER-GCAP-KEY-88888")
    monkeypatch.setattr(settings, "openai_api_key", "")
    monkeypatch.setattr(settings, "free_trial_enabled", True)
    monkeypatch.setattr(settings, "free_trial_model", "gemini-3.5-flash")
    monkeypatch.setattr(settings, "free_trial_per_user_daily", 50)
    monkeypatch.setattr(settings, "free_trial_global_daily", 1)
    monkeypatch.setattr(settings, "max_retries", 0)

    seen_auth: list[str] = []
    _install_fake_gemini(monkeypatch, seen_auth)

    async def _reset_usage():
        await database.init_db()
        async with database.SessionLocal() as session:
            from sqlalchemy import delete
            await session.execute(delete(database.FreeTrialUsage))
            await session.commit()

    asyncio.run(_reset_usage())

    with TestClient(app) as client:
        u1 = client.post(
            "/api/v1/auth/register",
            json={"email": "gcap1@example.com", "password": "strongpassword1", "display_name": "G1"},
        ).json()
        u2 = client.post(
            "/api/v1/auth/register",
            json={"email": "gcap2@example.com", "password": "strongpassword1", "display_name": "G2"},
        ).json()

        r1 = client.post(
            "/api/v1/chat",
            headers={"Authorization": f"Bearer {u1['access_token']}"},
            json={"message": "hello", "model": "gemini:gemini-3.5-flash"},
        )
        assert r1.status_code == 200

        # User 2 has 0 personal messages used, yet global cap (1) blocks them with 429.
        r2 = client.post(
            "/api/v1/chat",
            headers={"Authorization": f"Bearer {u2['access_token']}"},
            json={"message": "hello", "model": "gemini:gemini-3.5-flash"},
        )
        assert r2.status_code == 429
        assert "across all users" in r2.json()["detail"].lower()


def test_free_trial_blocks_agents_research_and_other_models(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "AIzaSERVER-BLOCK-KEY-77777")
    monkeypatch.setattr(settings, "openai_api_key", "")
    monkeypatch.setattr(settings, "free_trial_enabled", True)
    monkeypatch.setattr(settings, "free_trial_model", "gemini-3.5-flash")
    monkeypatch.setattr(settings, "free_trial_per_user_daily", 50)
    monkeypatch.setattr(settings, "free_trial_global_daily", 500)
    monkeypatch.setattr(settings, "max_retries", 0)

    asyncio.run(database.init_db())

    # Agents stay strictly BYOK only.
    with pytest.raises(ModelUnavailable, match="Model Hub"):
        asyncio.run(
            generate_with_metadata(
                [{"role": "user", "content": "plan"}],
                "gemini:gemini-3.5-flash",
                user_id="trial-agent-user",
                feature="agent",
            )
        )

    # Research stays strictly BYOK only.
    with pytest.raises(ModelUnavailable, match="Model Hub"):
        asyncio.run(
            generate_with_metadata(
                [{"role": "user", "content": "search"}],
                "gemini:gemini-3.5-flash",
                user_id="trial-research-user",
                feature="research",
            )
        )

    # Other models/providers stay strictly BYOK only even in chat.
    with pytest.raises(ModelUnavailable, match="Model Hub"):
        asyncio.run(
            generate_with_metadata(
                [{"role": "user", "content": "hi"}],
                "openai:gpt-4o-mini",
                user_id="trial-other-model-user",
                feature="chat",
            )
        )


def test_user_with_own_gemini_key_skips_free_trial_quota(monkeypatch):
    monkeypatch.setattr(settings, "encryption_key", "strong-encryption-key-for-ownkey-123")
    monkeypatch.setattr(settings, "gemini_api_key", "AIzaSERVER-SKIP-KEY-66666")
    monkeypatch.setattr(settings, "openai_api_key", "")
    monkeypatch.setattr(settings, "free_trial_enabled", True)
    monkeypatch.setattr(settings, "free_trial_model", "gemini-3.5-flash")
    monkeypatch.setattr(settings, "free_trial_per_user_daily", 50)
    monkeypatch.setattr(settings, "free_trial_global_daily", 500)
    monkeypatch.setattr(settings, "max_retries", 0)

    seen_auth: list[str] = []
    _install_fake_gemini(monkeypatch, seen_auth)

    user_id = "own-gemini-user"
    own_key = "AIzaOWN-USER-KEY-55555"

    async def _seed():
        await database.init_db()
        async with database.SessionLocal() as session:
            session.add(
                database.ProviderConfig(
                    user_id=user_id,
                    provider="gemini",
                    display_name="My Gemini",
                    base_url="https://generativelanguage.googleapis.com/v1beta/openai",
                    api_key_encrypted=encrypt_secret(own_key),
                    masked_key="5555",
                    default_model="gemini-3.5-flash",
                    enabled=1,
                )
            )
            await session.commit()

    asyncio.run(_seed())
    res = asyncio.run(
        generate_with_metadata(
            [{"role": "user", "content": "hi"}],
            "gemini:gemini-3.5-flash",
            user_id=user_id,
            feature="chat",
        )
    )
    assert seen_auth == [f"Bearer {own_key}"]
    assert res.trial_remaining is None
    status = asyncio.run(get_free_trial_status(user_id))
    assert status["has_own_gemini_key"] is True
    assert status["used_today"] == 0
