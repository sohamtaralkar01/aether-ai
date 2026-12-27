"""Sarvam AI voice pipeline helpers (STT: saaras:v4, TTS: bulbul:v4-flash).

Verified against official Sarvam AI REST API docs (docs.sarvam.ai):
- STT: POST https://api.sarvam.ai/speech-to-text
  - Auth header: api-subscription-key
  - Multipart form: file, model="saaras:v4", mode="transcribe"|"codemix"
  - Max duration: 30s per request
- TTS: POST https://api.sarvam.ai/text-to-speech
  - Auth header: api-subscription-key
  - JSON body: text (<=2500 chars), language_code, model="bulbul:v4-flash", speaker="shubh_enhi_ads"
  - Returns JSON {"audios": ["<base64 wav>"]}

Note: This is a turn-based STT -> LLM -> TTS pipeline (not full-duplex speech-to-speech).
Uses ONLY the signed-in user's decrypted Model Hub key (provider="sarvam"); never falls back to a global key.
"""

import base64
import io
import re
import wave
import httpx
from sqlalchemy import select
from ..crypto import decrypt_secret

SARVAM_API_BASE = "https://api.sarvam.ai"
DEFAULT_SARVAM_STT_MODEL = "saaras:v4"
DEFAULT_SARVAM_TTS_MODEL = "bulbul:v4-flash"
DEFAULT_SARVAM_SPEAKER = "shubh_enhi_ads"
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")


class SarvamVoiceError(RuntimeError):
    pass


def detect_sarvam_language(text: str) -> str:
    return "hi-IN" if _DEVANAGARI_RE.search(text or "") else "en-IN"


def pcm16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def wav_bytes_to_pcm16(wav_bytes: bytes) -> tuple[bytes, int]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        sample_rate = wf.getframerate()
        frames = wf.readframes(wf.getnframes())
    return frames, sample_rate


async def resolve_user_sarvam_key(user_id: str) -> tuple[str, str]:
    """Return (api_key, base_url) for ONLY the signed-in user's Model Hub Sarvam key."""
    from ... import database

    async with database.SessionLocal() as session:
        row = await session.scalar(
            select(database.ProviderConfig).where(
                database.ProviderConfig.user_id == user_id,
                database.ProviderConfig.provider == "sarvam",
                database.ProviderConfig.enabled == 1,
            )
        )
    if row is None or not row.api_key_encrypted:
        raise SarvamVoiceError(
            "No active Sarvam AI BYOK API key found. Add your own Sarvam key in Model Hub."
        )
    try:
        api_key = decrypt_secret(row.api_key_encrypted).strip()
    except Exception as exc:
        raise SarvamVoiceError(
            "Stored Sarvam AI key could not be decrypted. Please re-save it in Model Hub."
        ) from exc
    if not api_key:
        raise SarvamVoiceError("Stored Sarvam AI key is empty. Update it in Model Hub.")
    base_url = (row.base_url or SARVAM_API_BASE).strip().rstrip("/")
    return api_key, base_url


async def sarvam_transcribe(
    api_key: str,
    pcm_bytes: bytes,
    *,
    base_url: str = SARVAM_API_BASE,
    sample_rate: int = 16000,
    model: str = DEFAULT_SARVAM_STT_MODEL,
    mode: str = "codemix",
    timeout: float = 20.0,
) -> str:
    if not pcm_bytes:
        raise SarvamVoiceError("No audio bytes provided for transcription.")
    wav_data = pcm16_to_wav_bytes(pcm_bytes, sample_rate=sample_rate)
    headers = {"api-subscription-key": api_key}
    files = {"file": ("speech.wav", wav_data, "audio/wav")}
    data = {"model": model, "mode": mode}

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            res = await client.post(
                f"{base_url.rstrip('/')}/speech-to-text",
                headers=headers,
                files=files,
                data=data,
            )
            res.raise_for_status()
            payload = res.json()
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text.replace(api_key, "[redacted]")[:200]
        raise SarvamVoiceError(f"Sarvam STT returned HTTP {exc.response.status_code}: {detail}") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise SarvamVoiceError(f"Sarvam STT request failed: {type(exc).__name__}") from exc

    transcript = str(payload.get("transcript", "")).strip()
    return transcript


async def sarvam_synthesize(
    api_key: str,
    text: str,
    *,
    base_url: str = SARVAM_API_BASE,
    language_code: str | None = None,
    model: str = DEFAULT_SARVAM_TTS_MODEL,
    speaker: str = DEFAULT_SARVAM_SPEAKER,
    timeout: float = 20.0,
) -> tuple[str, int]:
    clean = (text or "").strip()[:2500]
    if not clean:
        raise SarvamVoiceError("Cannot synthesize empty text.")
    lang = language_code or detect_sarvam_language(clean)
    headers = {
        "api-subscription-key": api_key,
        "Content-Type": "application/json",
    }
    body = {
        "text": clean,
        "language_code": lang,
        "model": model,
        "speaker": speaker,
    }
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            res = await client.post(
                f"{base_url.rstrip('/')}/text-to-speech",
                headers=headers,
                json=body,
            )
            res.raise_for_status()
            payload = res.json()
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text.replace(api_key, "[redacted]")[:200]
        raise SarvamVoiceError(f"Sarvam TTS returned HTTP {exc.response.status_code}: {detail}") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise SarvamVoiceError(f"Sarvam TTS request failed: {type(exc).__name__}") from exc

    audios = payload.get("audios") or []
    if not audios or not isinstance(audios[0], str):
        raise SarvamVoiceError("Sarvam TTS returned no audio data.")
    wav_bytes = base64.b64decode(audios[0])
    pcm_bytes, sample_rate = wav_bytes_to_pcm16(wav_bytes)
    return base64.b64encode(pcm_bytes).decode("ascii"), sample_rate
