import asyncio
import base64
import json
import logging
import time
import websockets
from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect

logger = logging.getLogger("aether.voice")
from sqlalchemy import select
from .. import database
from ..config import settings
from ..services.auth import AuthUser, decode_access_token
from ..services.rate_limit import limit_read_requests
from ..services.voice import (
    build_audio_input_payload,
    build_audio_stream_end_payload,
    build_gemini_live_ws_url,
    build_setup_payload,
    build_text_input_payload,
)

router = APIRouter(prefix="/api/v1/voice", tags=["voice"])

_AGENT_PREFIXES = ("run task:", "agent:", "task:", "research:", "एजेंट:", "काम:")
_STOP_WORDS = {"stop", "cancel", "abort", "रुको", "बंद करो", "रोको"}


def detect_voice_command(text: str) -> tuple[str, str]:
    clean = text.strip()
    lower = clean.lower()
    if lower in _STOP_WORDS:
        return "stop", ""
    for prefix in _AGENT_PREFIXES:
        if lower.startswith(prefix):
            goal = clean[len(prefix):].strip()
            if len(goal) >= 3:
                return "agent_task", goal
    return "chat", clean


from ..services.voice.languages import SUPPORTED_VOICE_LANGUAGES, resolve_voice_language
from ..services.voice.providers import SUPPORTED_VOICE_PROVIDERS, list_voice_providers


@router.get("/providers")
async def get_voice_providers(_user: AuthUser = Depends(limit_read_requests)):
    """List swappable voice providers with real availability (never exposes API keys)."""
    active = settings.voice_provider if settings.voice_provider in SUPPORTED_VOICE_PROVIDERS else "gemini_live"
    return {"active": active, "providers": list_voice_providers()}


@router.get("/config")
async def get_voice_config(_user: AuthUser = Depends(limit_read_requests)):
    """Return safe, secret-free voice capabilities and active provider info."""
    active = settings.voice_provider if settings.voice_provider in SUPPORTED_VOICE_PROVIDERS else "gemini_live"
    return {
        "provider": active,
        "model": settings.gemini_live_model,
        "configured": settings.voice_configured,
        "language_mode": "auto",
        "language_count": len(SUPPORTED_VOICE_LANGUAGES) - 1,
        "languages": [lang["code"] for lang in SUPPORTED_VOICE_LANGUAGES if lang["code"] != "auto"],
        "supported_languages": SUPPORTED_VOICE_LANGUAGES,
        "modes": ["push_to_talk", "hands_free", "text_fallback"],
        "agent_bridge": True,
        "barge_in": True,
        "ttfa_target_ms": 1500,
        "sample_rate_in": 16000,
        "sample_rate_out": 24000,
        "states": ["idle", "listening", "thinking", "speaking"],
    }


@router.websocket("/live")
async def voice_live_ws(
    websocket: WebSocket,
    token: str | None = Query(default=None),
    provider: str | None = Query(default=None),
    language: str | None = Query(default="auto"),
):
    """Server-side relay to Gemini Live so API keys never leave the backend.

    Emits normalized events for the UI and Phase 3 3D Core:
      - {"type": "state", "state": "idle"|"listening"|"thinking"|"speaking", "level": 0.0-1.0}
      - {"type": "transcript", "role": "user"|"assistant", "text": "..."}
      - {"type": "audio", "data": "<base64 PCM16>", "sample_rate": 24000}
      - {"type": "turn_complete"}
      - {"type": "error", "message": "..."}
    """
    if settings.auth_required:
        payload = decode_access_token(token or "")
        if not payload or not payload.get("sub"):
            await websocket.close(code=4401, reason="Authentication required")
            return

    await websocket.accept()
    requested_provider = (provider or settings.voice_provider or "gemini_live").strip().lower()
    if requested_provider != "gemini_live":
        await websocket.send_json(
            {
                "type": "error",
                "message": (
                    f"Use the dedicated endpoint for '{requested_provider}' "
                    "(/api/v1/voice/openai/live, /api/v1/voice/sarvam/live, or /api/v1/voice/local/live)."
                ),
            }
        )
        await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
        await websocket.close(code=1008)
        return

    api_key = settings.effective_gemini_api_key
    if not api_key:
        await websocket.send_json(
            {
                "type": "error",
                "message": "Gemini Live API key is not configured on the server. Set AETHER_GEMINI_API_KEY (or AETHER_OPENAI_API_KEY with Gemini base URL).",
            }
        )
        await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
        await websocket.close(code=1011)
        return

    selected_language = resolve_voice_language(language)
    upstream_url = build_gemini_live_ws_url(api_key)
    await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})

    try:
        async with websockets.connect(upstream_url, max_size=4 * 1024 * 1024) as upstream:
            await upstream.send(json.dumps(build_setup_payload(language=selected_language["code"])))
            # Wait briefly for setupComplete acknowledgement
            setup_ack = await asyncio.wait_for(upstream.recv(), timeout=15.0)
            ack_data = json.loads(setup_ack) if isinstance(setup_ack, str) else {}
            if "error" in ack_data:
                msg = ack_data["error"].get("message", "Gemini Live setup rejected.")
                await websocket.send_json({"type": "error", "message": msg.replace(api_key, "[redacted]")})
                return

            await websocket.send_json({
                "type": "ready",
                "model": settings.gemini_live_model,
                "language": selected_language["code"],
            })
            logger.info("voice_session_ready model=%s lang=%s", settings.gemini_live_model, selected_language["code"])
            turn_started_at: float | None = None
            ttfa_sent = False
            turn_audio_chunks = 0
            turn_audio_bytes = 0

            async def client_to_upstream() -> None:
                nonlocal turn_started_at, ttfa_sent, turn_audio_chunks, turn_audio_bytes
                while True:
                    raw = await websocket.receive_text()
                    msg = json.loads(raw)
                    mtype = msg.get("type")
                    if mtype == "audio" and msg.get("data"):
                        level = float(msg.get("level", 0.0))
                        sample_rate = int(msg.get("sample_rate", 16000))
                        b64_data = str(msg["data"])
                        try:
                            pcm_bytes = len(base64.b64decode(b64_data, validate=False))
                        except Exception:
                            pcm_bytes = 0
                        turn_audio_chunks += 1
                        turn_audio_bytes += pcm_bytes
                        if turn_audio_chunks == 1 or turn_audio_chunks % 20 == 0:
                            logger.info(
                                "voice_client_audio chunks=%d total_bytes=%d chunk_bytes=%d rate=%d",
                                turn_audio_chunks,
                                turn_audio_bytes,
                                pcm_bytes,
                                sample_rate,
                            )
                        await websocket.send_json({"type": "state", "state": "listening", "level": min(max(level, 0.0), 1.0)})
                        await upstream.send(json.dumps(build_audio_input_payload(b64_data, sample_rate)))
                    elif mtype == "text" and msg.get("text"):
                        text_val = str(msg["text"]).strip()
                        if text_val:
                            logger.info("voice_client_event type=text chars=%d", len(text_val))
                            cmd, cmd_arg = detect_voice_command(text_val)
                            if cmd == "stop":
                                await websocket.send_json({"type": "transcript", "role": "user", "text": text_val})
                                await websocket.send_json({"type": "agent_command", "action": "stop"})
                                await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
                            elif cmd == "agent_task":
                                await websocket.send_json({"type": "transcript", "role": "user", "text": text_val})
                                await websocket.send_json({"type": "agent_command", "action": "start", "goal": cmd_arg})
                                await websocket.send_json({"type": "state", "state": "thinking", "level": 0.25})
                            else:
                                turn_started_at = time.perf_counter()
                                ttfa_sent = False
                                await websocket.send_json({"type": "transcript", "role": "user", "text": text_val})
                                await websocket.send_json({"type": "state", "state": "thinking", "level": 0.2})
                                await upstream.send(json.dumps(build_text_input_payload(text_val)))
                    elif mtype == "stop_listening":
                        logger.info(
                            "voice_client_event type=stop_listening chunks=%d total_bytes=%d",
                            turn_audio_chunks,
                            turn_audio_bytes,
                        )
                        if turn_audio_chunks == 0 or turn_audio_bytes == 0:
                            await websocket.send_json(
                                {
                                    "type": "error",
                                    "message": "No microphone audio reached the server. Check your input device and try again.",
                                }
                            )
                            await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
                            continue
                        turn_audio_chunks = 0
                        turn_audio_bytes = 0
                        turn_started_at = time.perf_counter()
                        ttfa_sent = False
                        await websocket.send_json({"type": "state", "state": "thinking", "level": 0.15})
                        await upstream.send(json.dumps(build_audio_stream_end_payload()))
                    elif mtype == "interrupt":
                        logger.info("voice_client_event type=interrupt")
                        turn_audio_chunks = 0
                        turn_audio_bytes = 0
                        turn_started_at = time.perf_counter()
                        ttfa_sent = False
                        await websocket.send_json({"type": "interrupted"})
                        await websocket.send_json({"type": "state", "state": "listening", "level": 0.0})

            async def upstream_to_client() -> None:
                nonlocal turn_started_at, ttfa_sent
                async for raw in upstream:
                    data = json.loads(raw) if isinstance(raw, (str, bytes)) else {}
                    if "error" in data:
                        err_msg = str((data.get("error") or {}).get("message", "Upstream error")).replace(api_key, "[redacted]")[:220]
                        logger.warning("voice_upstream_error message=%s", err_msg)
                        await websocket.send_json({"type": "error", "message": err_msg})
                        await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
                        continue
                    sc = data.get("serverContent") or {}
                    if sc:
                        logger.info("voice_upstream_event keys=%s", ",".join(sorted(sc.keys())))
                    if sc.get("interrupted"):
                        await websocket.send_json({"type": "interrupted"})
                        await websocket.send_json({"type": "state", "state": "listening", "level": 0.0})
                        continue
                    if sc.get("inputTranscription", {}).get("text"):
                        await websocket.send_json(
                            {"type": "transcript", "role": "user", "text": sc["inputTranscription"]["text"]}
                        )
                    if sc.get("outputTranscription", {}).get("text"):
                        await websocket.send_json(
                            {"type": "transcript", "role": "assistant", "text": sc["outputTranscription"]["text"]}
                        )
                    model_turn = sc.get("modelTurn") or {}
                    for part in model_turn.get("parts") or []:
                        inline = part.get("inlineData") or {}
                        if inline.get("data") and "audio" in (inline.get("mimeType") or ""):
                            if turn_started_at is not None and not ttfa_sent:
                                ttfa_ms = int((time.perf_counter() - turn_started_at) * 1000)
                                ttfa_sent = True
                                logger.info("voice_ttfa_ms=%d", ttfa_ms)
                                await websocket.send_json({"type": "metrics", "ttfa_ms": ttfa_ms})
                            await websocket.send_json({"type": "state", "state": "speaking", "level": 0.65})
                            await websocket.send_json(
                                {"type": "audio", "data": inline["data"], "sample_rate": 24000}
                            )
                        elif part.get("text"):
                            await websocket.send_json(
                                {"type": "transcript", "role": "assistant", "text": part["text"]}
                            )
                    if sc.get("turnComplete"):
                        logger.info("voice_upstream_event type=turnComplete")
                        turn_started_at = None
                        ttfa_sent = False
                        await websocket.send_json({"type": "turn_complete"})
                        await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})

            tasks = [
                asyncio.create_task(client_to_upstream()),
                asyncio.create_task(upstream_to_client()),
            ]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for p in pending:
                p.cancel()
    except WebSocketDisconnect:
        return
    except Exception as exc:
        safe_msg = str(exc).replace(api_key, "[redacted]")[:220]
        try:
            await websocket.send_json({"type": "error", "message": f"Voice session error: {type(exc).__name__} {safe_msg}".strip()})
            await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
        except Exception:
            pass


# Max 30s of 16 kHz mono PCM16 (Sarvam STT REST API limit).
_SARVAM_MAX_AUDIO_BYTES = 16000 * 2 * 30


@router.websocket("/sarvam/live")
async def voice_sarvam_ws(
    websocket: WebSocket,
    token: str | None = Query(default=None),
    model: str | None = Query(default=None),
):
    """Turn-based Sarvam AI voice pipeline (STT: saaras:v4 -> LLM -> TTS: bulbul:v4-flash).

    Uses ONLY the signed-in user's decrypted Model Hub key (provider="sarvam").
    Kept behind its own endpoint while Sarvam remains "coming soon" in the UI until real-mic verified.
    """
    from ..services.model_gateway import ModelUnavailable, generate_with_metadata
    from ..services.voice.sarvam import (
        SarvamVoiceError,
        detect_sarvam_language,
        resolve_user_sarvam_key,
        sarvam_synthesize,
        sarvam_transcribe,
    )

    user_id = "local-dev-user"
    if settings.auth_required:
        payload = decode_access_token(token or "")
        if not payload or not payload.get("sub"):
            await websocket.close(code=4401, reason="Authentication required")
            return
        user_id = str(payload["sub"])

    await websocket.accept()
    try:
        sarvam_key, sarvam_base_url = await resolve_user_sarvam_key(user_id)
    except SarvamVoiceError as exc:
        await websocket.send_json({"type": "error", "message": str(exc)})
        await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
        await websocket.close(code=1008)
        return

    await websocket.send_json({"type": "ready", "provider": "sarvam", "model": settings.sarvam_stt_model})
    await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
    logger.info("sarvam_session_ready stt_model=%s tts_model=%s", settings.sarvam_stt_model, settings.sarvam_tts_model)

    audio_buf = bytearray()
    audio_chunks = 0
    sample_rate = 16000
    in_flight: asyncio.Task | None = None

    async def _cancel_turn() -> None:
        nonlocal in_flight
        if in_flight and not in_flight.done():
            in_flight.cancel()
            try:
                await in_flight
            except asyncio.CancelledError:
                pass
        in_flight = None

    async def _run_turn(user_text: str | None, pcm_bytes: bytes, sr: int) -> None:
        started = time.perf_counter()
        try:
            text_val = (user_text or "").strip()
            if not text_val:
                text_val = await sarvam_transcribe(
                    sarvam_key,
                    pcm_bytes,
                    base_url=sarvam_base_url,
                    sample_rate=sr,
                    model=settings.sarvam_stt_model,
                )
            if not text_val:
                await websocket.send_json({"type": "error", "message": "Could not transcribe any speech. Please try again."})
                await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
                return

            await websocket.send_json({"type": "transcript", "role": "user", "text": text_val})
            cmd, cmd_arg = detect_voice_command(text_val)
            if cmd == "stop":
                await websocket.send_json({"type": "agent_command", "action": "stop"})
                await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
                return
            if cmd == "agent_task":
                await websocket.send_json({"type": "agent_command", "action": "start", "goal": cmd_arg})
                await websocket.send_json({"type": "state", "state": "thinking", "level": 0.25})
                return

            reply = await generate_with_metadata(
                [
                    {
                        "role": "system",
                        "content": (
                            "You are Aether AI, a concise bilingual assistant for Hindi, English, and Hinglish. "
                            "Reply in the user's language and keep spoken answers brief."
                        ),
                    },
                    {"role": "user", "content": text_val},
                ],
                model or settings.model,
                temperature=0.3,
                max_tokens=300,
                user_id=user_id,
                feature="chat",
            )
            await websocket.send_json({"type": "transcript", "role": "assistant", "text": reply.content})

            lang_code = detect_sarvam_language(reply.content)
            pcm_b64, out_sr = await sarvam_synthesize(
                sarvam_key,
                reply.content,
                base_url=sarvam_base_url,
                language_code=lang_code,
                model=settings.sarvam_tts_model,
            )
            ttfa_ms = int((time.perf_counter() - started) * 1000)
            logger.info("sarvam_ttfa_ms=%d out_rate=%d", ttfa_ms, out_sr)
            await websocket.send_json({"type": "metrics", "ttfa_ms": ttfa_ms})
            await websocket.send_json({"type": "state", "state": "speaking", "level": 0.65})
            await websocket.send_json({"type": "audio", "data": pcm_b64, "sample_rate": out_sr})
            await websocket.send_json({"type": "turn_complete"})
            await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
        except asyncio.CancelledError:
            raise
        except (SarvamVoiceError, ModelUnavailable) as exc:
            safe_msg = str(exc).replace(sarvam_key, "[redacted]")[:220]
            logger.warning("sarvam_turn_error message=%s", safe_msg)
            await websocket.send_json({"type": "error", "message": safe_msg})
            await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})

    try:
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)
            mtype = msg.get("type")
            if mtype == "audio" and msg.get("data"):
                level = float(msg.get("level", 0.0))
                sample_rate = int(msg.get("sample_rate", 16000))
                chunk = base64.b64decode(str(msg["data"]), validate=False)
                if len(audio_buf) + len(chunk) <= _SARVAM_MAX_AUDIO_BYTES:
                    audio_buf.extend(chunk)
                audio_chunks += 1
                if audio_chunks == 1 or audio_chunks % 20 == 0:
                    logger.info("sarvam_client_audio chunks=%d total_bytes=%d rate=%d", audio_chunks, len(audio_buf), sample_rate)
                await websocket.send_json({"type": "state", "state": "listening", "level": min(max(level, 0.0), 1.0)})
            elif mtype == "stop_listening":
                logger.info("sarvam_client_event type=stop_listening chunks=%d total_bytes=%d", audio_chunks, len(audio_buf))
                if not audio_buf:
                    await websocket.send_json({"type": "error", "message": "No microphone audio reached the server."})
                    await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
                    continue
                pcm = bytes(audio_buf)
                sr = sample_rate
                audio_buf.clear()
                audio_chunks = 0
                await _cancel_turn()
                await websocket.send_json({"type": "state", "state": "thinking", "level": 0.2})
                in_flight = asyncio.create_task(_run_turn(None, pcm, sr))
            elif mtype == "text" and msg.get("text"):
                text_val = str(msg["text"]).strip()
                if text_val:
                    logger.info("sarvam_client_event type=text chars=%d", len(text_val))
                    await _cancel_turn()
                    await websocket.send_json({"type": "state", "state": "thinking", "level": 0.2})
                    in_flight = asyncio.create_task(_run_turn(text_val, b"", sample_rate))
            elif mtype == "interrupt":
                logger.info("sarvam_client_event type=interrupt")
                audio_buf.clear()
                audio_chunks = 0
                await _cancel_turn()
                await websocket.send_json({"type": "interrupted"})
                await websocket.send_json({"type": "state", "state": "listening", "level": 0.0})
    except WebSocketDisconnect:
        await _cancel_turn()


@router.websocket("/openai/live")
async def voice_openai_realtime_ws(
    websocket: WebSocket,
    token: str | None = Query(default=None),
):
    """OpenAI Realtime API relay (BYOK only — uses the signed-in user's Model Hub OpenAI key).

    Kept behind its own endpoint while OpenAI Realtime remains "coming soon" in the UI until real-mic verified.
    """
    from ..services.voice.openai_realtime import (
        OpenAIRealtimeError,
        build_openai_audio_append,
        build_openai_audio_commit,
        build_openai_realtime_headers,
        build_openai_realtime_ws_url,
        build_openai_response_cancel,
        build_openai_response_create,
        build_openai_session_update,
        build_openai_text_item,
        resolve_user_openai_key,
    )

    user_id = "local-dev-user"
    if settings.auth_required:
        payload = decode_access_token(token or "")
        if not payload or not payload.get("sub"):
            await websocket.close(code=4401, reason="Authentication required")
            return
        user_id = str(payload["sub"])

    await websocket.accept()
    try:
        api_key = await resolve_user_openai_key(user_id)
    except OpenAIRealtimeError as exc:
        await websocket.send_json({"type": "error", "message": str(exc)})
        await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
        await websocket.close(code=1008)
        return

    ws_url = build_openai_realtime_ws_url(settings.openai_realtime_model)
    headers = build_openai_realtime_headers(api_key)
    await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})

    try:
        async with websockets.connect(ws_url, additional_headers=headers, max_size=4 * 1024 * 1024) as upstream:
            await upstream.send(json.dumps(build_openai_session_update()))
            await websocket.send_json({"type": "ready", "provider": "openai_realtime", "model": settings.openai_realtime_model})
            logger.info("openai_realtime_session_ready model=%s", settings.openai_realtime_model)

            turn_started_at: float | None = None
            ttfa_sent = False
            turn_audio_chunks = 0
            turn_audio_bytes = 0

            async def client_to_upstream() -> None:
                nonlocal turn_started_at, ttfa_sent, turn_audio_chunks, turn_audio_bytes
                while True:
                    raw = await websocket.receive_text()
                    msg = json.loads(raw)
                    mtype = msg.get("type")
                    if mtype == "audio" and msg.get("data"):
                        level = float(msg.get("level", 0.0))
                        b64_data = str(msg["data"])
                        try:
                            pcm_bytes = len(base64.b64decode(b64_data, validate=False))
                        except Exception:
                            pcm_bytes = 0
                        turn_audio_chunks += 1
                        turn_audio_bytes += pcm_bytes
                        if turn_audio_chunks == 1 or turn_audio_chunks % 20 == 0:
                            logger.info(
                                "openai_client_audio chunks=%d total_bytes=%d",
                                turn_audio_chunks,
                                turn_audio_bytes,
                            )
                        await websocket.send_json({"type": "state", "state": "listening", "level": min(max(level, 0.0), 1.0)})
                        await upstream.send(json.dumps(build_openai_audio_append(b64_data)))
                    elif mtype == "text" and msg.get("text"):
                        text_val = str(msg["text"]).strip()
                        if text_val:
                            cmd, cmd_arg = detect_voice_command(text_val)
                            await websocket.send_json({"type": "transcript", "role": "user", "text": text_val})
                            if cmd == "stop":
                                await websocket.send_json({"type": "agent_command", "action": "stop"})
                                await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
                            elif cmd == "agent_task":
                                await websocket.send_json({"type": "agent_command", "action": "start", "goal": cmd_arg})
                                await websocket.send_json({"type": "state", "state": "thinking", "level": 0.25})
                            else:
                                turn_started_at = time.perf_counter()
                                ttfa_sent = False
                                await websocket.send_json({"type": "state", "state": "thinking", "level": 0.2})
                                await upstream.send(json.dumps(build_openai_text_item(text_val)))
                                await upstream.send(json.dumps(build_openai_response_create()))
                    elif mtype == "stop_listening":
                        logger.info(
                            "openai_client_event type=stop_listening chunks=%d total_bytes=%d",
                            turn_audio_chunks,
                            turn_audio_bytes,
                        )
                        if turn_audio_chunks == 0 or turn_audio_bytes == 0:
                            await websocket.send_json({"type": "error", "message": "No microphone audio reached the server."})
                            await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
                            continue
                        turn_audio_chunks = 0
                        turn_audio_bytes = 0
                        turn_started_at = time.perf_counter()
                        ttfa_sent = False
                        await websocket.send_json({"type": "state", "state": "thinking", "level": 0.2})
                        await upstream.send(json.dumps(build_openai_audio_commit()))
                        await upstream.send(json.dumps(build_openai_response_create()))
                    elif mtype == "interrupt":
                        logger.info("openai_client_event type=interrupt")
                        turn_audio_chunks = 0
                        turn_audio_bytes = 0
                        await upstream.send(json.dumps(build_openai_response_cancel()))
                        await websocket.send_json({"type": "interrupted"})
                        await websocket.send_json({"type": "state", "state": "listening", "level": 0.0})

            async def upstream_to_client() -> None:
                nonlocal turn_started_at, ttfa_sent
                async for raw in upstream:
                    data = json.loads(raw) if isinstance(raw, (str, bytes)) else {}
                    etype = str(data.get("type", ""))
                    if etype == "error":
                        err_msg = str((data.get("error") or {}).get("message", "OpenAI Realtime error")).replace(api_key, "[redacted]")[:220]
                        logger.warning("openai_upstream_error message=%s", err_msg)
                        await websocket.send_json({"type": "error", "message": err_msg})
                        await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
                    elif etype == "response.audio.delta" and data.get("delta"):
                        if turn_started_at is not None and not ttfa_sent:
                            ttfa_ms = int((time.perf_counter() - turn_started_at) * 1000)
                            ttfa_sent = True
                            logger.info("openai_ttfa_ms=%d", ttfa_ms)
                            await websocket.send_json({"type": "metrics", "ttfa_ms": ttfa_ms})
                        await websocket.send_json({"type": "state", "state": "speaking", "level": 0.65})
                        await websocket.send_json({"type": "audio", "data": data["delta"], "sample_rate": 24000})
                    elif etype == "response.audio_transcript.done" and data.get("transcript"):
                        await websocket.send_json({"type": "transcript", "role": "assistant", "text": data["transcript"]})
                    elif etype == "conversation.item.input_audio_transcription.completed" and data.get("transcript"):
                        await websocket.send_json({"type": "transcript", "role": "user", "text": data["transcript"]})
                    elif etype == "response.done":
                        turn_started_at = None
                        ttfa_sent = False
                        await websocket.send_json({"type": "turn_complete"})
                        await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})

            tasks = [
                asyncio.create_task(client_to_upstream()),
                asyncio.create_task(upstream_to_client()),
            ]
            _done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for p in pending:
                p.cancel()
    except WebSocketDisconnect:
        return
    except Exception as exc:
        safe_msg = str(exc).replace(api_key, "[redacted]")[:220]
        try:
            await websocket.send_json({"type": "error", "message": f"OpenAI Realtime error: {type(exc).__name__} {safe_msg}".strip()})
            await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
        except Exception:
            pass


@router.websocket("/local/live")
async def voice_local_whisper_ws(
    websocket: WebSocket,
    token: str | None = Query(default=None),
    model: str | None = Query(default=None),
):
    """Local Whisper STT + Ollama LLM + browser TTS fallback (slower, local dev only)."""
    from ..services.model_gateway import ModelUnavailable, generate_with_metadata
    from ..services.voice.local_whisper import (
        LocalWhisperUnavailable,
        detect_local_whisper_backend,
        transcribe_pcm16_local,
    )

    user_id = "local-dev-user"
    if settings.auth_required:
        payload = decode_access_token(token or "")
        if not payload or not payload.get("sub"):
            await websocket.close(code=4401, reason="Authentication required")
            return
        user_id = str(payload["sub"])

    await websocket.accept()
    backend = detect_local_whisper_backend()
    if not backend:
        await websocket.send_json(
            {
                "type": "error",
                "message": "Local Whisper is not installed (or unavailable in production). Install optional `faster-whisper` locally on Apple Silicon.",
            }
        )
        await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
        await websocket.close(code=1008)
        return

    await websocket.send_json({"type": "ready", "provider": "local_whisper", "model": f"{backend}-small"})
    await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})

    audio_buf = bytearray()
    audio_chunks = 0
    sample_rate = 16000
    in_flight: asyncio.Task | None = None

    async def _cancel_turn() -> None:
        nonlocal in_flight
        if in_flight and not in_flight.done():
            in_flight.cancel()
            try:
                await in_flight
            except asyncio.CancelledError:
                pass
        in_flight = None

    async def _run_turn(user_text: str | None, pcm_bytes: bytes, sr: int) -> None:
        started = time.perf_counter()
        try:
            text_val = (user_text or "").strip()
            if not text_val:
                text_val = await asyncio.to_thread(transcribe_pcm16_local, pcm_bytes, sr, "small")
            if not text_val:
                await websocket.send_json({"type": "error", "message": "Local Whisper heard no speech."})
                await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
                return

            await websocket.send_json({"type": "transcript", "role": "user", "text": text_val})
            cmd, cmd_arg = detect_voice_command(text_val)
            if cmd == "stop":
                await websocket.send_json({"type": "agent_command", "action": "stop"})
                await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
                return
            if cmd == "agent_task":
                await websocket.send_json({"type": "agent_command", "action": "start", "goal": cmd_arg})
                await websocket.send_json({"type": "state", "state": "thinking", "level": 0.25})
                return

            reply = await generate_with_metadata(
                [{"role": "user", "content": text_val}],
                model or settings.model,
                temperature=0.3,
                max_tokens=250,
                user_id=user_id,
                feature="chat",
            )
            ttfa_ms = int((time.perf_counter() - started) * 1000)
            logger.info("local_whisper_ttfa_ms=%d", ttfa_ms)
            await websocket.send_json({"type": "metrics", "ttfa_ms": ttfa_ms})
            await websocket.send_json({"type": "transcript", "role": "assistant", "text": reply.content})
            await websocket.send_json({"type": "state", "state": "speaking", "level": 0.55})
            # Browser TTS fallback renders `tts_text` via speechSynthesis.
            await websocket.send_json({"type": "tts_text", "text": reply.content})
            await websocket.send_json({"type": "turn_complete"})
            await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
        except asyncio.CancelledError:
            raise
        except (LocalWhisperUnavailable, ModelUnavailable) as exc:
            await websocket.send_json({"type": "error", "message": str(exc)[:220]})
            await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})

    try:
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)
            mtype = msg.get("type")
            if mtype == "audio" and msg.get("data"):
                sample_rate = int(msg.get("sample_rate", 16000))
                chunk = base64.b64decode(str(msg["data"]), validate=False)
                if len(audio_buf) + len(chunk) <= _SARVAM_MAX_AUDIO_BYTES:
                    audio_buf.extend(chunk)
                audio_chunks += 1
                await websocket.send_json({"type": "state", "state": "listening", "level": min(max(float(msg.get("level", 0.0)), 0.0), 1.0)})
            elif mtype == "stop_listening":
                if not audio_buf:
                    await websocket.send_json({"type": "error", "message": "No microphone audio reached the server."})
                    await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})
                    continue
                pcm = bytes(audio_buf)
                sr = sample_rate
                audio_buf.clear()
                audio_chunks = 0
                await _cancel_turn()
                await websocket.send_json({"type": "state", "state": "thinking", "level": 0.2})
                in_flight = asyncio.create_task(_run_turn(None, pcm, sr))
            elif mtype == "text" and msg.get("text"):
                text_val = str(msg["text"]).strip()
                if text_val:
                    await _cancel_turn()
                    await websocket.send_json({"type": "state", "state": "thinking", "level": 0.2})
                    in_flight = asyncio.create_task(_run_turn(text_val, b"", sample_rate))
            elif mtype == "interrupt":
                audio_buf.clear()
                audio_chunks = 0
                await _cancel_turn()
                await websocket.send_json({"type": "interrupted"})
                await websocket.send_json({"type": "state", "state": "listening", "level": 0.0})
    except WebSocketDisconnect:
        await _cancel_turn()
