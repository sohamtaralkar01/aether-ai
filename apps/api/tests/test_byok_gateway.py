import asyncio
import httpx
import pytest
from fastapi.testclient import TestClient
from app import database
from app.config import settings
from app.main import app
from app.services.crypto import encrypt_secret
from app.services.model_gateway import ModelUnavailable, generate_with_metadata


async def _seed_provider_config(
    *,
    user_id: str,
    provider: str,
    api_key: str,
    base_url: str = "https://api.openai.com/v1",
    enabled: int = 1,
    raw_encrypted: str | None = None,
) -> None:
    async with database.SessionLocal() as session:
        session.add(
            database.ProviderConfig(
                user_id=user_id,
                provider=provider,
                display_name=f"{provider} key",
                base_url=base_url,
                default_model="gpt-4o-mini",
                api_key_encrypted=raw_encrypted if raw_encrypted is not None else encrypt_secret(api_key),
                masked_key="test",
                enabled=enabled,
            )
        )
        await session.commit()


def test_byok_cross_user_isolation_and_no_global_fallback(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-byok-tests-123456")
    monkeypatch.setattr(settings, "encryption_key", "strong-encryption-key-for-byok-123456")
    monkeypatch.setattr(settings, "openai_api_key", "sk-GLOBAL-DO-NOT-USE-99999")
    monkeypatch.setattr(settings, "openai_base_url", "https://api.openai.com/v1")
    monkeypatch.setattr(settings, "openai_model", "gpt-4o-mini")
    monkeypatch.setattr(settings, "max_retries", 0)

    captured_auth: list[str] = []

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, json=None):
            captured_auth.append((headers or {}).get("Authorization", ""))
            req = httpx.Request("POST", url)
            return httpx.Response(
                200,
                request=req,
                json={
                    "choices": [{"message": {"content": "ok-from-byok"}}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 3},
                },
            )

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    user_a_id = "user-a-byok"
    user_b_id = "user-b-byok"
    user_a_key = "sk-USER-A-SECRET-11111"

    asyncio.run(database.init_db())
    asyncio.run(_seed_provider_config(user_id=user_a_id, provider="openai", api_key=user_a_key))

    # User A uses ONLY their own decrypted key.
    res_a = asyncio.run(
        generate_with_metadata(
            [{"role": "user", "content": "hi"}],
            "openai:gpt-4o-mini",
            user_id=user_a_id,
            feature="chat",
        )
    )
    assert res_a.content == "ok-from-byok"
    assert captured_auth == [f"Bearer {user_a_key}"]
    assert "sk-GLOBAL-DO-NOT-USE-99999" not in captured_auth[0]

    # User B has NO key — must fail clearly and MUST NOT use User A's key or the global key.
    with pytest.raises(ModelUnavailable) as exc_info:
        asyncio.run(
            generate_with_metadata(
                [{"role": "user", "content": "hi"}],
                "openai:gpt-4o-mini",
                user_id=user_b_id,
                feature="chat",
            )
        )
    assert "no active byok api key" in str(exc_info.value).lower()
    assert len(captured_auth) == 1  # No HTTP call was made for User B.


def test_byok_failure_redacts_key_and_does_not_fall_back_to_global(monkeypatch):
    monkeypatch.setattr(settings, "encryption_key", "strong-encryption-key-for-byok-fail-1234")
    monkeypatch.setattr(settings, "openai_api_key", "sk-GLOBAL-DO-NOT-USE-99999")
    monkeypatch.setattr(settings, "openai_base_url", "https://api.openai.com/v1")
    monkeypatch.setattr(settings, "max_retries", 0)

    user_id = "user-fail-byok"
    user_key = "sk-USER-FAIL-KEY-22222"
    calls: list[str] = []

    class FakeFailingClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, json=None):
            calls.append((headers or {}).get("Authorization", ""))
            req = httpx.Request("POST", url)
            return httpx.Response(
                401,
                request=req,
                json={"error": {"message": f"Invalid API key {user_key}"}},
            )

    monkeypatch.setattr(httpx, "AsyncClient", FakeFailingClient)
    asyncio.run(database.init_db())
    asyncio.run(_seed_provider_config(user_id=user_id, provider="openai", api_key=user_key))

    with pytest.raises(ModelUnavailable) as exc_info:
        asyncio.run(
            generate_with_metadata(
                [{"role": "user", "content": "hi"}],
                "openai:gpt-4o-mini",
                user_id=user_id,
                feature="agent",
            )
        )
    msg = str(exc_info.value)
    assert user_key not in msg
    assert "[redacted]" in msg
    assert calls == [f"Bearer {user_key}"]  # Never retried with global key.


def test_byok_disabled_and_corrupted_keys_rejected(monkeypatch):
    monkeypatch.setattr(settings, "encryption_key", "strong-encryption-key-for-byok-edge-1234")
    monkeypatch.setattr(settings, "openai_api_key", "sk-GLOBAL-DO-NOT-USE-99999")
    monkeypatch.setattr(settings, "max_retries", 0)

    asyncio.run(database.init_db())
    asyncio.run(_seed_provider_config(user_id="user-disabled", provider="openai", api_key="sk-disabled", enabled=0))
    asyncio.run(
        _seed_provider_config(
            user_id="user-corrupt",
            provider="openai",
            api_key="ignored",
            raw_encrypted="not-valid-fernet-token",
        )
    )

    with pytest.raises(ModelUnavailable, match="No active BYOK"):
        asyncio.run(
            generate_with_metadata(
                [{"role": "user", "content": "hi"}],
                "openai:gpt-4o-mini",
                user_id="user-disabled",
                feature="research",
            )
        )

    with pytest.raises(ModelUnavailable, match="could not be decrypted"):
        asyncio.run(
            generate_with_metadata(
                [{"role": "user", "content": "hi"}],
                "openai:gpt-4o-mini",
                user_id="user-corrupt",
                feature="research",
            )
        )


def test_byok_anthropic_protocol_and_chat_endpoint_rejection(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-byok-chat-123456")
    monkeypatch.setattr(settings, "encryption_key", "strong-encryption-key-for-byok-chat-1234")
    monkeypatch.setattr(settings, "openai_api_key", "sk-GLOBAL-DO-NOT-USE-99999")
    monkeypatch.setattr(settings, "max_retries", 0)

    seen_headers: list[dict] = []

    class FakeAnthropicClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, json=None):
            seen_headers.append(dict(headers or {}))
            req = httpx.Request("POST", url)
            return httpx.Response(
                200,
                request=req,
                json={
                    "content": [{"type": "text", "text": "hello-from-claude"}],
                    "usage": {"input_tokens": 4, "output_tokens": 2},
                },
            )

    monkeypatch.setattr(httpx, "AsyncClient", FakeAnthropicClient)
    asyncio.run(database.init_db())
    asyncio.run(
        _seed_provider_config(
            user_id="user-claude",
            provider="anthropic",
            api_key="sk-ant-USER-KEY-33333",
            base_url="https://api.anthropic.com",
        )
    )

    res = asyncio.run(
        generate_with_metadata(
            [{"role": "system", "content": "Be brief"}, {"role": "user", "content": "hi"}],
            "anthropic:claude-3-5-haiku-latest",
            user_id="user-claude",
            feature="chat",
        )
    )
    assert res.content == "hello-from-claude"
    assert res.provider == "anthropic"
    assert seen_headers[0]["x-api-key"] == "sk-ant-USER-KEY-33333"

    # Chat endpoint with a brand-new user (no BYOK key) returns 503 with clear BYOK message.
    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "nobyo@example.com", "password": "strongpassword1", "display_name": "NoKey"},
        ).json()
        chat_res = client.post(
            "/api/v1/chat",
            headers={"Authorization": f"Bearer {reg['access_token']}"},
            json={"message": "hello", "model": "openai:gpt-4o-mini"},
        )
        assert chat_res.status_code == 503
        assert "no active byok api key" in chat_res.json()["detail"].lower()


def test_byok_gemini_only_key_works_for_chat_agent_and_research(monkeypatch):
    monkeypatch.setattr(settings, "encryption_key", "strong-encryption-key-for-gemini-only-12")
    monkeypatch.setattr(settings, "openai_api_key", "sk-GLOBAL-DO-NOT-USE-99999")
    monkeypatch.setattr(settings, "openai_base_url", "https://generativelanguage.googleapis.com/v1beta/openai")
    monkeypatch.setattr(settings, "openai_model", "gemini-3.5-flash")
    monkeypatch.setattr(settings, "free_trial_enabled", False)
    monkeypatch.setattr(settings, "max_retries", 0)

    seen_auth: list[str] = []

    class FakeGeminiClient:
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
                    "choices": [{"message": {"content": "gemini-ok"}}],
                    "usage": {"prompt_tokens": 3, "completion_tokens": 2},
                },
            )

    monkeypatch.setattr(httpx, "AsyncClient", FakeGeminiClient)
    asyncio.run(database.init_db())
    user_id = "user-gemini-only"
    gemini_key = "AIzaUSER-GEMINI-ONLY-44444"
    asyncio.run(
        _seed_provider_config(
            user_id=user_id,
            provider="gemini",
            api_key=gemini_key,
            base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        )
    )

    for feature in ("chat", "agent", "research"):
        res = asyncio.run(
            generate_with_metadata(
                [{"role": "user", "content": "hi"}],
                "openai:gemini-3.5-flash",
                user_id=user_id,
                feature=feature,
            )
        )
        assert res.content == "gemini-ok"
        assert res.provider == "gemini"

    assert seen_auth == [f"Bearer {gemini_key}"] * 3

    # User without a Gemini key sees the clear Model Hub message.
    with pytest.raises(ModelUnavailable, match="Add your own API key in Model Hub"):
        asyncio.run(
            generate_with_metadata(
                [{"role": "user", "content": "hi"}],
                "openai:gemini-3.5-flash",
                user_id="user-no-gemini-key",
                feature="chat",
            )
        )
