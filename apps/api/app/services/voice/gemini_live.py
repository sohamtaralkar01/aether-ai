"""Gemini Live (BidiGenerateContent) WebSocket helpers.

Model name & endpoint checked against Google Gemini Live API docs:
- Endpoint: wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent
- Default model: models/gemini-3.8-live
- Audio: PCM 16-bit little-endian (16 kHz input, 24 kHz output)
"""

from ...config import settings

GEMINI_LIVE_WS_URL = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
)

BILINGUAL_SYSTEM_INSTRUCTION = (
    "You are Aether AI, a voice-first bilingual assistant for Hindi, English, and Hinglish. "
    "Automatically detect the user's language (even when they switch mid-sentence between Hindi and English) "
    "and reply naturally in the same language and register. Keep spoken replies concise, helpful, and direct. "
    "Never fabricate facts, citations, or tool results."
)


def build_gemini_live_ws_url(api_key: str) -> str:
    return f"{GEMINI_LIVE_WS_URL}?key={api_key}"


def build_setup_payload(model: str | None = None) -> dict:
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
                "parts": [{"text": BILINGUAL_SYSTEM_INSTRUCTION}]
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
