"""Gemini Live (BidiGenerateContent) WebSocket helpers.

Model name & endpoint checked against Google Gemini Live API docs:
- Endpoint: wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent
- Default model: models/gemini-3.8-live
- Audio: PCM 16-bit little-endian (16 kHz input, 24 kHz output)
"""

from ...config import settings
from .languages import resolve_voice_language

GEMINI_LIVE_WS_URL = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
)

MULTILINGUAL_SYSTEM_INSTRUCTION = (
    "You are Aether AI, a voice-first multilingual assistant supporting 100+ languages including "
    "English, Hindi, Hinglish, Marathi, Bengali, Tamil, Telugu, Gujarati, Kannada, Malayalam, Punjabi, "
    "Urdu, Spanish, French, German, Japanese, Korean, Mandarin, Arabic, Portuguese, Russian, and more. "
    "Automatically detect the user's spoken language (including mid-sentence code-switching such as Hinglish) "
    "and reply naturally in the same language and register. Keep spoken replies concise, helpful, and direct. "
    "Never fabricate facts, citations, or tool results."
)

# Backward-compatible alias
BILINGUAL_SYSTEM_INSTRUCTION = MULTILINGUAL_SYSTEM_INSTRUCTION


def build_system_instruction(language: str | None = None) -> str:
    selected = resolve_voice_language(language)
    if selected["code"] == "auto":
        return MULTILINGUAL_SYSTEM_INSTRUCTION
    return (
        f"You are Aether AI, a voice-first multilingual assistant. "
        f"The user's preferred language is {selected['name']} ({selected['native_name']}, code '{selected['code']}'). "
        f"Reply naturally in {selected['name']} unless the user explicitly switches to another language. "
        "Keep spoken replies concise, helpful, and direct. Never fabricate facts, citations, or tool results."
    )


def build_gemini_live_ws_url(api_key: str) -> str:
    return f"{GEMINI_LIVE_WS_URL}?key={api_key}"


def build_setup_payload(model: str | None = None, language: str | None = None) -> dict:
    selected_model = model or settings.gemini_live_model
    if not selected_model.startswith("models/"):
        selected_model = f"models/{selected_model}"
    return {
        "setup": {
            "model": selected_model,
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": "Aoede"}
                    }
                },
            },
            "systemInstruction": {
                "parts": [{"text": build_system_instruction(language)}]
            },
            "inputAudioTranscription": {},
            "outputAudioTranscription": {},
        }
    }


def build_audio_input_payload(pcm16_b64: str, sample_rate: int = 16000) -> dict:
    # Uses the current Gemini Live API typed `audio` field (not deprecated `mediaChunks`).
    return {
        "realtimeInput": {
            "audio": {
                "mimeType": f"audio/pcm;rate={sample_rate}",
                "data": pcm16_b64,
            }
        }
    }


def build_audio_stream_end_payload() -> dict:
    return {"realtimeInput": {"audioStreamEnd": True}}


def build_text_input_payload(text: str) -> dict:
    return {
        "clientContent": {
            "turns": [{"role": "user", "parts": [{"text": text}]}],
            "turnComplete": True,
        }
    }
