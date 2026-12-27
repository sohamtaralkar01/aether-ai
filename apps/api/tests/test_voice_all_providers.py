import asyncio
import pytest
from fastapi.testclient import TestClient
from app import database
from app.config import settings
from app.main import app
from app.services.crypto import encrypt_secret
from app.services.voice.local_whisper import LocalWhisperUnavailable, transcribe_pcm16_local
from app.services.voice.openai_realtime import (
    OpenAIRealtimeError,
    build_openai_audio_append,
    build_openai_audio_commit,
    build_openai_realtime_headers,
    build_openai_realtime_ws_url,
    build_openai_response_cancel,
    build_openai_response_create,
    build_openai_session_update,
    build_openai_text_item,
    resolve_user_openai_key,
)


def test_openai_realtime_payload_builders():
    assert build_openai_realtime_ws_url("gpt-realtime-2.1") == "wss://api.openai.com/v1/realtime?model=gpt-realtime-2.1"
    headers = build_openai_realtime_headers("sk-test-123")
    assert headers["Authorization"] == "Bearer sk-test-123"
    assert headers["OpenAI-Beta"] == "realtime=v1"
    setup = build_openai_session_update()
    assert setup["type"] == "session.update"
    assert setup["session"]["input_audio_format"] == "pcm16"
    assert build_openai_audio_append("AAAA") == {"type": "input_audio_buffer.append", "audio": "AAAA"}
    assert build_openai_audio_commit() == {"type": "input_audio_buffer.commit"}
    assert build_openai_response_create()["type"] == "response.create"
    assert build_openai_response_cancel() == {"type": "response.cancel"}
    assert build_openai_text_item("Namaste")["type"] == "conversation.item.create"


def test_openai_realtime_byok_isolation_and_ws_rejection(monkeypatch):
    monkeypatch.setattr(settings, "encryption_key", "strong-encryption-key-for-openai-rt-123")
    monkeypatch.setattr(settings, "openai_api_key", "sk-GLOBAL-DO-NOT-USE-999")
    monkeypatch.setattr(settings, "auth_required", False)

    async def _seed():
        await database.init_db()
        async with database.SessionLocal() as session:
            session.add(
                database.ProviderConfig(
                    user_id="oai-rt-user-a",
                    provider="openai",
                    display_name="OpenAI A",
                    base_url="https://api.openai.com/v1",
                    api_key_encrypted=encrypt_secret("sk-USER-A-RT-111"),
                    masked_key="111",
                    default_model="gpt-4o-mini",
                    enabled=1,
                )
            )
            await session.commit()

    asyncio.run(_seed())
    assert asyncio.run(resolve_user_openai_key("oai-rt-user-a")) == "sk-USER-A-RT-111"
    with pytest.raises(OpenAIRealtimeError, match="Model Hub"):
        asyncio.run(resolve_user_openai_key("oai-rt-user-b"))

    with TestClient(app) as client:
        with client.websocket_connect("/api/v1/voice/openai/live") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "error"
            assert "model hub" in msg["message"].lower()


def test_local_whisper_unavailable_honest_message(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    with pytest.raises(LocalWhisperUnavailable, match="faster-whisper"):
        transcribe_pcm16_local(b"\x00\x00" * 160)

    monkeypatch.setattr(settings, "env", "test")
    monkeypatch.setattr(settings, "auth_required", False)
    with TestClient(app) as client:
        with client.websocket_connect("/api/v1/voice/local/live") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "error"
            assert "faster-whisper" in msg["message"].lower()
