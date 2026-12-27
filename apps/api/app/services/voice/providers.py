"""Swappable voice provider registry (Phase 2 Step 4).

Transport status:
- Gemini Live (models/gemini-live-2.5-flash-native-audio): implemented, not live-tested
- OpenAI Realtime (gpt-realtime-2.1): coming soon — listed only, no transport adapter yet
- Sarvam AI (saaras:v4 + bulbul:v4-flash): coming soon — listed only, no transport adapter yet
- Local Whisper + Local TTS: coming soon — listed only, no local STT runner/transport yet
"""

import importlib.util
from ...config import settings

SUPPORTED_VOICE_PROVIDERS = {"gemini_live"}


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
            "supported": True,
            "status": "implemented_untested",
            "latency_tier": "realtime (<1.5s target)",
            "is_default": settings.voice_provider == "gemini_live" or settings.voice_provider not in SUPPORTED_VOICE_PROVIDERS,
        },
        {
            "id": "openai_realtime",
            "name": "OpenAI Realtime (coming soon)",
            "model": settings.openai_realtime_model,
            "kind": "speech_to_speech",
            "endpoint": "wss://api.openai.com/v1/live/sessions",
            "languages": ["en", "hi", "hinglish"],
            "configured": bool(openai_rt_key),
            "supported": False,
            "status": "coming_soon",
            "latency_tier": "coming soon — transport not implemented",
            "note": "Coming soon — listed only; no transport adapter is implemented yet.",
            "is_default": False,
        },
        {
            "id": "sarvam",
            "name": "Sarvam AI (coming soon)",
            "model": f"{settings.sarvam_stt_model} + {settings.sarvam_tts_model}",
            "kind": "stt_tts_pipeline",
            "languages": ["hi", "hinglish", "en"],
            "configured": bool(settings.sarvam_api_key.strip()),
            "supported": False,
            "status": "coming_soon",
            "latency_tier": "coming soon — transport not implemented",
            "note": "Coming soon — listed only; no STT/TTS transport adapter is implemented yet.",
            "is_default": False,
        },
        {
            "id": "local_whisper",
            "name": "Local Whisper + Local TTS (coming soon)",
            "model": "whisper-small + browser-tts",
            "kind": "local_fallback",
            "languages": ["en", "hi"],
            "configured": whisper_installed and not settings.is_production,
            "supported": False,
            "status": "coming_soon",
            "latency_tier": "coming soon — slower local fallback",
            "note": "Coming soon — listed only; local Whisper + TTS transport is not implemented yet.",
            "is_default": False,
        },
    ]
