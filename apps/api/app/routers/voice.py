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
        "languages": ["en", "hi", "hinglish"],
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
    if requested_provider not in SUPPORTED_VOICE_PROVIDERS:
        await websocket.send_json(
            {
                "type": "error",
                "message": (
                    f"Voice provider '{requested_provider}' is coming soon and is not implemented yet. "
                    "Only 'gemini_live' is currently supported."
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

    upstream_url = build_gemini_live_ws_url(api_key)
    await websocket.send_json({"type": "state", "state": "idle", "level": 0.0})

    try:
        async with websockets.connect(upstream_url, max_size=4 * 1024 * 1024) as upstream:
            await upstream.send(json.dumps(build_setup_payload()))
            # Wait briefly for setupComplete acknowledgement
            setup_ack = await asyncio.wait_for(upstream.recv(), timeout=15.0)
            ack_data = json.loads(setup_ack) if isinstance(setup_ack, str) else {}
            if "error" in ack_data:
                msg = ack_data["error"].get("message", "Gemini Live setup rejected.")
                await websocket.send_json({"type": "error", "message": msg.replace(api_key, "[redacted]")})
                return

            await websocket.send_json({"type": "ready", "model": settings.gemini_live_model})
            logger.info("voice_session_ready model=%s", settings.gemini_live_model)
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
