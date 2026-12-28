from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..config import settings
from ..database import ProviderConfig, get_session
from ..services.auth import AuthUser, record_audit_log
from ..services.crypto import decrypt_secret, encrypt_secret, mask_secret
from ..services.providers import (
    PROVIDER_CATALOG,
    test_provider_connection,
    validate_provider_base_url,
)
from ..services.rate_limit import limit_read_requests

router = APIRouter(prefix="/api/v1/providers", tags=["providers"])


class ProviderCreateRequest(BaseModel):
    provider: str = Field(min_length=2, max_length=40)
    display_name: str | None = Field(default=None, max_length=120)
    base_url: str | None = Field(default=None, max_length=300)
    api_key: str | None = Field(default=None, max_length=500)
    default_model: str | None = Field(default=None, max_length=140)
    enabled: bool = True
    is_default: bool = False


class ProviderConfigOut(BaseModel):
    id: str
    provider: str
    display_name: str
    base_url: str
    masked_key: str | None = None
    default_model: str
    enabled: bool
    is_default: bool
    last_status: str | None = None
    last_latency_ms: int | None = None
    last_error: str | None = None
    last_checked_at: datetime | None = None


def _to_out(item: ProviderConfig) -> ProviderConfigOut:
    return ProviderConfigOut(
        id=item.id,
        provider=item.provider,
        display_name=item.display_name,
        base_url=item.base_url,
        masked_key=item.masked_key,
        default_model=item.default_model,
        enabled=bool(item.enabled),
        is_default=bool(item.is_default),
        last_status=item.last_status,
        last_latency_ms=item.last_latency_ms,
        last_error=item.last_error,
        last_checked_at=item.last_checked_at,
    )


@router.get("/catalog")
async def get_provider_catalog(_user: AuthUser = Depends(limit_read_requests)):
    return [
        {
            "id": spec.id,
            "name": spec.name,
            "protocol": spec.protocol,
            "default_base_url": spec.default_base_url,
            "default_model": spec.default_model,
            "requires_api_key": spec.requires_api_key,
            "local_only": spec.local_only,
            "sample_models": list(spec.sample_models),
        }
        for spec in PROVIDER_CATALOG.values()
    ]


@router.get("/status")
async def get_environment_model_status(_user: AuthUser = Depends(limit_read_requests)):
    """Environment-aware status for Gemini (cloud) and Qwen/Ollama (local dev only)."""
    gemini_status = {
        "provider": "gemini",
        "model": settings.openai_model or "gemini-2.5-flash",
        "configured": settings.openai_configured,
        "available": settings.openai_configured,
        "environment": "cloud",
    }
    if settings.is_production:
        qwen_status = {
            "provider": "ollama",
            "model": "qwen3.5:4b",
            "configured": False,
            "available": False,
            "environment": "local_only",
            "note": "Local Mac Ollama is not exposed to production Render backend.",
        }
    else:
        ok, latency_ms, found_models, err = await test_provider_connection(
            "ollama", settings.ollama_base_url, None, timeout=2.5
        )
        qwen_available = ok and any("qwen" in m.lower() for m in found_models)
        qwen_status = {
            "provider": "ollama",
            "model": settings.model,
            "configured": True,
            "available": qwen_available,
            "latency_ms": latency_ms if ok else None,
            "environment": "local",
            "note": None if qwen_available else (err or "Qwen model not found in local Ollama."),
        }
    return {"gemini": gemini_status, "qwen": qwen_status}


@router.get("", response_model=list[ProviderConfigOut])
async def list_providers(
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    rows = await session.scalars(
        select(ProviderConfig)
        .where(ProviderConfig.user_id == user.id)
        .order_by(ProviderConfig.created_at.desc())
    )
    return [_to_out(item) for item in rows]


@router.post("", response_model=ProviderConfigOut, status_code=201)
async def create_provider_config(
    payload: ProviderCreateRequest,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    provider_id = payload.provider.strip().lower()
    spec = PROVIDER_CATALOG.get(provider_id)
    if not spec:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported provider '{provider_id}'. Supported: {', '.join(PROVIDER_CATALOG.keys())}.",
        )
    if spec.requires_api_key and not (payload.api_key and payload.api_key.strip()):
        raise HTTPException(status_code=400, detail=f"API key is required for {spec.name}.")

    raw_base = (payload.base_url or spec.default_base_url).strip()
    try:
        safe_url = validate_provider_base_url(raw_base, allow_local=(provider_id == "ollama" and not settings.is_production))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    existing_provider = await session.scalar(
        select(ProviderConfig.id).where(
            ProviderConfig.user_id == user.id,
            ProviderConfig.provider == provider_id,
        )
    )
    if existing_provider is not None:
        raise HTTPException(
            status_code=409,
            detail=f"A configuration for provider '{provider_id}' already exists. Delete it first to replace.",
        )

    encrypted_key = encrypt_secret(payload.api_key.strip()) if payload.api_key and payload.api_key.strip() else None
    masked = mask_secret(payload.api_key.strip()) if payload.api_key and payload.api_key.strip() else None

    if payload.is_default:
        existing_defaults = await session.scalars(
            select(ProviderConfig).where(ProviderConfig.user_id == user.id, ProviderConfig.is_default == 1)
        )
        for row in existing_defaults:
            row.is_default = 0

    record = ProviderConfig(
        user_id=user.id,
        provider=provider_id,
        display_name=(payload.display_name or spec.name).strip(),
        base_url=safe_url,
        api_key_encrypted=encrypted_key,
        masked_key=masked,
        default_model=(payload.default_model or spec.default_model).strip() or "default",
        enabled=1 if payload.enabled else 0,
        is_default=1 if payload.is_default else 0,
    )
    session.add(record)
    await session.flush()
    await record_audit_log(
        session,
        action="provider.create",
        resource_type="provider_config",
        user_id=user.id,
        resource_id=record.id,
        metadata={"provider": provider_id, "masked_key": masked},
    )
    await session.commit()
    await session.refresh(record)
    return _to_out(record)


@router.post("/{config_id}/test")
async def test_saved_provider(
    config_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    record = await session.get(ProviderConfig, config_id)
    if not record or record.user_id != user.id:
        raise HTTPException(status_code=404, detail="Provider configuration not found.")

    plain_key = decrypt_secret(record.api_key_encrypted) if record.api_key_encrypted else None
    ok, latency_ms, discovered, err = await test_provider_connection(record.provider, record.base_url, plain_key)
    record.last_status = "online" if ok else "error"
    record.last_latency_ms = latency_ms
    record.last_error = err
    record.last_checked_at = datetime.now(timezone.utc)
    await session.commit()
    return {
        "ok": ok,
        "provider": record.provider,
        "latency_ms": latency_ms,
        "models": discovered,
        "error": err,
    }


@router.delete("/{config_id}")
async def delete_provider_config(
    config_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    record = await session.get(ProviderConfig, config_id)
    if not record or record.user_id != user.id:
        raise HTTPException(status_code=404, detail="Provider configuration not found.")
    await record_audit_log(
        session,
        action="provider.delete",
        resource_type="provider_config",
        user_id=user.id,
        resource_id=record.id,
        metadata={"provider": record.provider},
    )
    await session.delete(record)
    await session.commit()
    return {"deleted": True, "id": config_id}
