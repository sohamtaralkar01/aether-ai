from fastapi.testclient import TestClient
from app.config import settings
from app.main import app
from app.services.voice import (
    BILINGUAL_SYSTEM_INSTRUCTION,
    build_audio_input_payload,
    build_audio_stream_end_payload,
    build_setup_payload,
    build_text_input_payload,
)


def test_gemini_live_payload_builders():
    setup = build_setup_payload("gemini-3.8-live")
    assert setup["setup"]["model"] == "models/gemini-3.8-live"
    assert "AUDIO" in setup["setup"]["generationConfig"]["responseModalities"]
    assert "Hindi" in BILINGUAL_SYSTEM_INSTRUCTION
    assert "Hinglish" in BILINGUAL_SYSTEM_INSTRUCTION
    audio_msg = build_audio_input_payload("AAAA", 16000)
    assert "mediaChunks" not in audio_msg["realtimeInput"]
    assert audio_msg["realtimeInput"]["audio"] == {
        "mimeType": "audio/pcm;rate=16000",
        "data": "AAAA",
    }
    end_msg = build_audio_stream_end_payload()
    assert end_msg == {"realtimeInput": {"audioStreamEnd": True}}
    text_msg = build_text_input_payload("Namaste")
    assert text_msg["clientContent"]["turnComplete"] is True


def test_voice_config_requires_auth_and_hides_secrets(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-voice-config-test-123")
    monkeypatch.setattr(settings, "gemini_api_key", "AIzaFAKEKEYDONOTEXPOSE12345")

    with TestClient(app) as client:
        assert client.get("/api/v1/voice/config").status_code == 401
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "voice@example.com", "password": "strongpassword1", "display_name": "Voice User"},
        ).json()
        res = client.get("/api/v1/voice/config", headers={"Authorization": f"Bearer {reg['access_token']}"})
        assert res.status_code == 200
        body = res.json()
        assert body["configured"] is True
        assert body["barge_in"] is True
        assert body["ttfa_target_ms"] == 1500
        assert "hands_free" in body["modes"]
        assert "AIzaFAKEKEYDONOTEXPOSE12345" not in str(body)
        assert body["states"] == ["idle", "listening", "thinking", "speaking"]


def test_voice_command_detection():
    from app.routers.voice import detect_voice_command

    assert detect_voice_command("stop") == ("stop", "")
    assert detect_voice_command("रुको") == ("stop", "")
    assert detect_voice_command("task: compare FAISS and Qdrant") == ("agent_task", "compare FAISS and Qdrant")
    assert detect_voice_command("एजेंट: रिसर्च रिपोर्ट बनाओ") == ("agent_task", "रिसर्च रिपोर्ट बनाओ")
    assert detect_voice_command("Namaste Aether") == ("chat", "Namaste Aether")


def test_voice_providers_endpoint_and_no_secret_leak(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-voice-providers-123")
    monkeypatch.setattr(settings, "sarvam_api_key", "sarvam-secret-value-xyz")
    monkeypatch.setattr(settings, "openai_realtime_api_key", "sk-rt-secret-value-xyz")

    with TestClient(app) as client:
        assert client.get("/api/v1/voice/providers").status_code == 401
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "vp@example.com", "password": "strongpassword1", "display_name": "VP"},
        ).json()
        res = client.get("/api/v1/voice/providers", headers={"Authorization": f"Bearer {reg['access_token']}"})
        assert res.status_code == 200
        body = res.json()
        ids = {p["id"] for p in body["providers"]}
        assert ids == {"gemini_live", "openai_realtime", "sarvam", "local_whisper"}
        assert "sarvam-secret-value-xyz" not in str(body)
        assert "sk-rt-secret-value-xyz" not in str(body)
        whisper = next(p for p in body["providers"] if p["id"] == "local_whisper")
        assert "slower" in whisper["latency_tier"].lower()
        assert whisper["ws_path"] == "/api/v1/voice/local/live"
        for pid, expected_path in (
            ("gemini_live", "/api/v1/voice/live"),
            ("openai_realtime", "/api/v1/voice/openai/live"),
            ("sarvam", "/api/v1/voice/sarvam/live"),
            ("local_whisper", "/api/v1/voice/local/live"),
        ):
            entry = next(p for p in body["providers"] if p["id"] == pid)
            assert entry["supported"] is True
            assert entry["ws_path"] == expected_path
        gemini = next(p for p in body["providers"] if p["id"] == "gemini_live")
        assert gemini["status"] == "implemented_tested"
        for pid in ("openai_realtime", "sarvam", "local_whisper"):
            entry = next(p for p in body["providers"] if p["id"] == pid)
            assert entry["status"] == "implemented_untested"
            assert "untested" in entry["name"].lower()


def test_voice_ws_rejects_non_gemini_providers_on_default_route(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", False)
    monkeypatch.setattr(settings, "gemini_api_key", "AIzaFAKEKEYDONOTEXPOSE12345")

    with TestClient(app) as client:
        for pid in ("openai_realtime", "sarvam", "local_whisper"):
            with client.websocket_connect(f"/api/v1/voice/live?provider={pid}") as ws:
                msg = ws.receive_json()
                assert msg["type"] == "error"
                assert "dedicated endpoint" in msg["message"].lower()
                assert pid in msg["message"].lower()
                state_msg = ws.receive_json()
                assert state_msg == {"type": "state", "state": "idle", "level": 0.0}


def test_voice_ws_reports_error_when_unconfigured(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", False)
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "openai_api_key", "")
    monkeypatch.setattr(settings, "openai_base_url", "")

    with TestClient(app) as client:
        with client.websocket_connect("/api/v1/voice/live") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "error"
            assert "not configured" in msg["message"].lower()
