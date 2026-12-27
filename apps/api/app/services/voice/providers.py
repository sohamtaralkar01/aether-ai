"""Swappable voice provider registry (Phase 2 Step 4).

Transport status:
- Gemini Live (models/gemini-3.8-live): implemented and live-tested (/api/v1/voice/live)
- OpenAI Realtime (gpt-realtime-2.1): adapter implemented, not yet live-tested (/api/v1/voice/openai/live, Model Hub BYOK)
- Sarvam AI (saaras:v4 + bulbul:v4-flash): adapter implemented, not yet live-tested (/api/v1/voice/sarvam/live, Model Hub BYOK)
- Local Whisper + Local TTS: optional slower local fallback, not yet live-tested (/api/v1/voice/local/live)
"""

import importlib.util
from ...config import settings

SUPPORTED_VOICE_PROVIDERS = {"gemini_live", "openai_realtime", "sarvam", "local_whisper"}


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
            "ws_path": "/api/v1/voice/live",
            "kind": "speech_to_speech",
            "languages": ["en", "hi", "hinglish"],
            "configured": settings.voice_configured,
            "supported": True,
            "status": "implemented_tested",
            "latency_tier": "realtime (<1.5s target)",
            "is_default": settings.voice_provider == "gemini_live" or settings.voice_provider not in SUPPORTED_VOICE_PROVIDERS,
        },
        {
            "id": "openai_realtime",
            "name": "OpenAI Realtime (untested)",
            "model": settings.openai_realtime_model,
            "ws_path": "/api/v1/voice/openai/live",
            "kind": "speech_to_speech",
            "endpoint": "wss://api.openai.com/v1/realtime",
            "languages": ["en", "hi", "hinglish"],
            "configured": bool(openai_rt_key),
            "supported": True,
            "status": "implemented_untested",
            "latency_tier": "realtime (Model Hub OpenAI key required)",
            "note": "Uses your own OpenAI key from Model Hub. Not yet live-tested with a real mic.",
            "is_default": settings.voice_provider == "openai_realtime",
        },
        {
            "id": "sarvam",
            "name": "Sarvam AI (untested)",
            "model": f"{settings.sarvam_stt_model} + {settings.sarvam_tts_model}",
            "ws_path": "/api/v1/voice/sarvam/live",
            "kind": "stt_tts_pipeline",
            "languages": ["hi", "hinglish", "en"],
            "configured": bool(settings.sarvam_api_key.strip()),
            "supported": True,
            "status": "implemented_untested",
            "latency_tier": "turn-based STT/LLM/TTS (Model Hub Sarvam key required)",
            "note": "Uses your own Sarvam key from Model Hub. Not yet live-tested with a real mic.",
            "is_default": settings.voice_provider == "sarvam",
        },
        {
            "id": "local_whisper",
            "name": "Local Whisper + TTS (slower, untested)",
            "model": "whisper-small + browser-tts",
            "ws_path": "/api/v1/voice/local/live",
            "kind": "local_fallback",
            "languages": ["en", "hi"],
            "configured": whisper_installed and not settings.is_production,
            "supported": True,
            "status": "implemented_untested",
            "latency_tier": "slower — local fallback",
            "note": (
                "Available locally on Apple Silicon (not yet live-tested)."
                if (whisper_installed and not settings.is_production)
                else "Install optional faster-whisper locally (unavailable on cloud Render)."
            ),
            "is_default": settings.voice_provider == "local_whisper",
        },
    ]
