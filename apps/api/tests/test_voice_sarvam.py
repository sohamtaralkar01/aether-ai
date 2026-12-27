import asyncio
import base64
import httpx
import pytest
from fastapi.testclient import TestClient
from app import database
from app.config import settings
from app.main import app
from app.services.crypto import encrypt_secret
from app.services.voice.sarvam import (
    SarvamVoiceError,
    detect_sarvam_language,
    pcm16_to_wav_bytes,
    resolve_user_sarvam_key,
    sarvam_synthesize,
    sarvam_transcribe,
    wav_bytes_to_pcm16,
)


def test_sarvam_wav_roundtrip_and_language_detection():
    raw_pcm = b"\x00\x01\x02\x03" * 200
    wav_bytes = pcm16_to_wav_bytes(raw_pcm, sample_rate=16000)
    assert wav_bytes[:4] == b"RIFF"
    unpacked, sr = wav_bytes_to_pcm16(wav_bytes)
    assert sr == 16000
    assert unpacked == raw_pcm
    assert detect_sarvam_language("नमस्ते एथर") == "hi-IN"
    assert detect_sarvam_language("Hello Aether") == "en-IN"


def test_sarvam_byok_isolation_and_no_global_fallback(monkeypatch):
    monkeypatch.setattr(settings, "encryption_key", "strong-encryption-key-for-sarvam-test-12")
    monkeypatch.setattr(settings, "sarvam_api_key", "sarvam-GLOBAL-DO-NOT-USE-999")

    async def _seed():
        await database.init_db()
        async with database.SessionLocal() as session:
            session.add(
                database.ProviderConfig(
                    user_id="sarvam-user-a",
                    provider="sarvam",
                    display_name="Sarvam A",
                    base_url="https://api.sarvam.ai",
                    api_key_encrypted=encrypt_secret("sarvam-USER-A-111"),
                    masked_key="111",
                    default_model="saaras:v4",
                    enabled=1,
                )
            )
            await session.commit()

    asyncio.run(_seed())
    key_a, base_a = asyncio.run(resolve_user_sarvam_key("sarvam-user-a"))
    assert key_a == "sarvam-USER-A-111"
    assert base_a == "https://api.sarvam.ai"

    with pytest.raises(SarvamVoiceError, match="Model Hub"):
        asyncio.run(resolve_user_sarvam_key("sarvam-user-b"))


def test_sarvam_stt_tts_redacts_key_and_parses_wav(monkeypatch):
    secret_key = "sarvam-SECRET-KEY-222"
    dummy_wav = base64.b64encode(pcm16_to_wav_bytes(b"\x01\x00" * 160, sample_rate=22050)).decode("ascii")

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, files=None, data=None, json=None):
            assert headers["api-subscription-key"] == secret_key
            req = httpx.Request("POST", url)
            if url.endswith("/speech-to-text"):
                return httpx.Response(200, request=req, json={"transcript": "Namaste Aether"})
            return httpx.Response(200, request=req, json={"audios": [dummy_wav]})

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    text = asyncio.run(sarvam_transcribe(secret_key, b"\x00\x00" * 160))
    assert text == "Namaste Aether"
    pcm_b64, out_sr = asyncio.run(sarvam_synthesize(secret_key, "नमस्ते"))
    assert out_sr == 22050
    assert len(base64.b64decode(pcm_b64)) == 320

    class FakeFailClient(FakeClient):
        async def post(self, url, headers=None, files=None, data=None, json=None):
            req = httpx.Request("POST", url)
            return httpx.Response(401, request=req, text=f"bad key {secret_key}")

    monkeypatch.setattr(httpx, "AsyncClient", FakeFailClient)
    with pytest.raises(SarvamVoiceError) as exc_info:
        asyncio.run(sarvam_transcribe(secret_key, b"\x00\x00" * 160))
    assert secret_key not in str(exc_info.value)
    assert "[redacted]" in str(exc_info.value)


def test_sarvam_ws_rejects_user_without_model_hub_key(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", False)
    monkeypatch.setattr(settings, "sarvam_api_key", "sarvam-GLOBAL-DO-NOT-USE-999")

    with TestClient(app) as client:
        with client.websocket_connect("/api/v1/voice/sarvam/live") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "error"
            assert "model hub" in msg["message"].lower()
            state_msg = ws.receive_json()
            assert state_msg == {"type": "state", "state": "idle", "level": 0.0}
