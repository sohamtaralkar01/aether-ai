"""Optional Local Whisper STT + Browser TTS fallback (Apple Silicon local dev only).

Honest limits:
- Slower than native speech-to-speech (turn-based STT -> local Ollama -> browser speechSynthesis TTS).
- Requires optional `faster-whisper` or `openai-whisper` installed locally.
- Unavailable on cloud Render free tier.
"""

import importlib.util
import os
import tempfile
from ...config import settings
from .sarvam import pcm16_to_wav_bytes


class LocalWhisperUnavailable(RuntimeError):
    pass


def detect_local_whisper_backend() -> str | None:
    if settings.is_production:
        return None
    if importlib.util.find_spec("faster_whisper"):
        return "faster_whisper"
    if importlib.util.find_spec("whisper"):
        return "whisper"
    return None


def transcribe_pcm16_local(pcm_bytes: bytes, sample_rate: int = 16000, model_size: str = "small") -> str:
    backend = detect_local_whisper_backend()
    if not backend:
        raise LocalWhisperUnavailable(
            "Local Whisper is not installed (or unavailable in production). "
            "Install optional `faster-whisper` locally on Apple Silicon to use this slower fallback."
        )
    if not pcm_bytes:
        raise LocalWhisperUnavailable("No audio bytes provided for local transcription.")

    wav_bytes = pcm16_to_wav_bytes(pcm_bytes, sample_rate=sample_rate)
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp.write(wav_bytes)
            tmp_path = tmp.name

        if backend == "faster_whisper":
            from faster_whisper import WhisperModel  # type: ignore[import-not-found]
            model = WhisperModel(model_size, device="cpu", compute_type="int8")
            segments, _info = model.transcribe(tmp_path)
            return " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()

        import whisper  # type: ignore[import-not-found]
        model = whisper.load_model(model_size)
        result = model.transcribe(tmp_path)
        return str(result.get("text", "")).strip()
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
