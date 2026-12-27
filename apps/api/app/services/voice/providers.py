"""Swappable voice provider registry (Phase 2 Step 4).

Model names verified against official docs:
- Gemini Live: models/gemini-live-2.5-flash-native-audio
- OpenAI Realtime: gpt-realtime-2.1 (wss://api.openai.com/v1/live/sessions)
- Sarvam AI: saaras:v4 (STT) + bulbul:v4-flash (TTS) for Hindi/Hinglish
- Local Whisper + Local TTS: slower local fallback (never faked as fast)
"""

import importlib.util
from ...config import settings


def list_voice_providers() -> list[dict]:
    openai_rt_key = settings.openai_realtime_api_key.strip() or (
        settings.openai_api_key.strip() if "api.openai.com" in settings.openai_base_url.lower() else ""
    )
    whisper_installed = bool(
        importlib.util.find_spec("faster_whisper") or importlib.util.find_spec("whisper")
    )
    return [
        {
            "id": "gemini_live",
            "name": "Gemini Live",
            "model": settings.gemini_live_model,
            "kind": "speech_to_speech",
            "languages": ["en", "hi", "hinglish"],
            "configured": settings.voice_configured,
            "latency_tier": "realtime (<1.5s target)",
            "is_default": settings.voice_provider == "gemini_live",
        },
        {
            "id": "openai_realtime",
            "name": "OpenAI Realtime",
            "model": settings.openai_realtime_model,
            "kind": "speech_to_speech",
            "endpoint": "wss://api.openai.com/v1/live/sessions",
            "languages": ["en", "hi", "hinglish"],
            "configured": bool(openai_rt_key),
            "latency_tier": "realtime (<1.5s target)",
            "is_default": settings.voice_provider == "openai_realtime",
        },
        {
            "id": "sarvam",
            "name": "Sarvam AI (Hindi / Hinglish)",
            "model": f"{settings.sarvam_stt_model} + {settings.sarvam_tts_model}",
            "kind": "stt_tts_pipeline",
            "languages": ["hi", "hinglish", "en"],
            "configured": bool(settings.sarvam_api_key.strip()),
            "latency_tier": "low-latency (sub-250ms TTS)",
            "is_default": settings.voice_provider == "sarvam",
        },
        {
            "id": "local_whisper",
            "name": "Local Whisper + Local TTS (slower)",
            "model": "whisper-small + browser-tts",
            "kind": "local_fallback",
            "languages": ["en", "hi"],
            "configured": whisper_installed and not settings.is_production,
            "latency_tier": "slower — local fallback",
            "note": (
                "Available locally on Apple Silicon."
                if (whisper_installed and not settings.is_production)
                else "Install optional faster-whisper locally (unavailable on cloud Render)."
            ),
            "is_default": settings.voice_provider == "local_whisper",
        },
    ]
