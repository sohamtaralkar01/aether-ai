"""OpenAI Realtime API WebSocket helpers.

Verified against official OpenAI Realtime docs (platform.openai.com):
- Endpoint: wss://api.openai.com/v1/realtime?model=<model>
- Headers: Authorization: Bearer <key>, OpenAI-Beta: realtime=v1
- Audio: base64 raw PCM16 mono little-endian (input_audio_buffer.append / commit)
- Uses ONLY the signed-in user's decrypted Model Hub key (provider="openai"); never falls back to global key.
"""

from sqlalchemy import select
from ..crypto import decrypt_secret
from .gemini_live import BILINGUAL_SYSTEM_INSTRUCTION

OPENAI_REALTIME_WS_BASE = "wss://api.openai.com/v1/realtime"


class OpenAIRealtimeError(RuntimeError):
    pass


def build_openai_realtime_ws_url(model: str) -> str:
    return f"{OPENAI_REALTIME_WS_BASE}?model={model}"


def build_openai_realtime_headers(api_key: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {api_key}",
        "OpenAI-Beta": "realtime=v1",
    }


def build_openai_session_update(voice: str = "verse") -> dict:
    return {
        "type": "session.update",
        "session": {
            "modalities": ["text", "audio"],
            "instructions": BILINGUAL_SYSTEM_INSTRUCTION,
            "voice": voice,
            "input_audio_format": "pcm16",
            "output_audio_format": "pcm16",
            "turn_detection": {"type": "server_vad"},
        },
    }


def build_openai_audio_append(pcm16_b64: str) -> dict:
    return {"type": "input_audio_buffer.append", "audio": pcm16_b64}


def build_openai_audio_commit() -> dict:
    return {"type": "input_audio_buffer.commit"}


def build_openai_response_create() -> dict:
    return {"type": "response.create", "response": {"modalities": ["text", "audio"]}}


def build_openai_response_cancel() -> dict:
    return {"type": "response.cancel"}


def build_openai_text_item(text: str) -> dict:
    return {
        "type": "conversation.item.create",
        "item": {
            "type": "message",
            "role": "user",
            "content": [{"type": "input_text", "text": text}],
        },
    }


async def resolve_user_openai_key(user_id: str) -> str:
    """Return ONLY the signed-in user's decrypted Model Hub OpenAI key."""
    from ... import database

    async with database.SessionLocal() as session:
        row = await session.scalar(
            select(database.ProviderConfig).where(
                database.ProviderConfig.user_id == user_id,
                database.ProviderConfig.provider == "openai",
                database.ProviderConfig.enabled == 1,
            )
        )
    if row is None or not row.api_key_encrypted:
        raise OpenAIRealtimeError(
            "No active OpenAI BYOK API key found. Add your own OpenAI key in Model Hub."
        )
    try:
        api_key = decrypt_secret(row.api_key_encrypted).strip()
    except Exception as exc:
        raise OpenAIRealtimeError(
            "Stored OpenAI key could not be decrypted. Please re-save it in Model Hub."
        ) from exc
    if not api_key:
        raise OpenAIRealtimeError("Stored OpenAI key is empty. Update it in Model Hub.")
    return api_key
