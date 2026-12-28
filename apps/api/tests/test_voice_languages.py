"""Tests for the 100-language Gemini Live voice catalog and setup payload."""

from fastapi.testclient import TestClient
from app.main import app
from app.services.voice.gemini_live import build_setup_payload, build_system_instruction
from app.services.voice.languages import SUPPORTED_VOICE_LANGUAGES, resolve_voice_language


def test_catalog_has_100_unique_languages_plus_auto():
    codes = [lang["code"] for lang in SUPPORTED_VOICE_LANGUAGES]
    assert len(codes) == len(set(codes))
    assert codes[0] == "auto"
    assert len(codes) - 1 == 100
    for required in ("en", "hi", "hi-en", "mr", "bn", "ta", "te", "gu", "es", "fr", "de", "ja", "ko", "ar", "zh"):
        assert required in codes


def test_resolve_voice_language_and_system_instruction():
    assert resolve_voice_language("auto")["code"] == "auto"
    assert resolve_voice_language("MR")["name"] == "Marathi"
    assert resolve_voice_language("unknown-xx")["code"] == "auto"

    auto_prompt = build_system_instruction("auto")
    assert "100+ languages" in auto_prompt

    ja_payload = build_setup_payload(language="ja")
    text = ja_payload["setup"]["systemInstruction"]["parts"][0]["text"]
    assert "Japanese" in text
    assert "日本語" in text


def test_voice_config_exposes_100_languages():
    with TestClient(app) as client:
        res = client.get("/api/v1/voice/config")
    assert res.status_code == 200
    body = res.json()
    assert body["language_mode"] == "auto"
    assert body["language_count"] == 100
    assert len(body["languages"]) == 100
    assert len(body["supported_languages"]) == 101
