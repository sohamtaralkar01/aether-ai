import asyncio
import logging
import time
from dataclasses import dataclass
import httpx
from sqlalchemy import select
from ..config import settings
from .crypto import decrypt_secret
from .free_trial import FreeTrialExceeded, is_free_trial_eligible, reserve_free_trial_message
from .providers import PROVIDER_CATALOG, validate_provider_base_url

logger = logging.getLogger("aether.model_gateway")


class ModelUnavailable(RuntimeError):
    pass


@dataclass(slots=True)
class ModelResult:
    content: str
    model: str
    provider: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: int = 0
    estimated_cost_usd: float | None = None
    trial_remaining: int | None = None


@dataclass(slots=True)
class _ByokCredentials:
    provider: str
    protocol: str
    base_url: str
    api_key: str


# Conservative reference USD pricing per 1M tokens (input, output). Local/unknown models return None.
_MODEL_PRICE_PER_M: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-3.5-flash": (0.15, 0.60),
    "gemini-3.5-flash-lite": (0.075, 0.30),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "claude-3-5-haiku-latest": (0.80, 4.00),
    "claude-3-7-sonnet-latest": (3.00, 15.00),
    "deepseek-chat": (0.27, 1.10),
}

_HOSTED_PROVIDER_PREFIXES = {
    pid for pid, spec in PROVIDER_CATALOG.items() if not spec.local_only
}


def estimate_cost_usd(model: str, prompt_tokens: int | None, completion_tokens: int | None) -> float | None:
    if prompt_tokens is None and completion_tokens is None:
        return None
    base = model.split(":")[-1].strip().lower()
    pricing = _MODEL_PRICE_PER_M.get(base)
    if not pricing:
        return None
    in_price, out_price = pricing
    cost = ((prompt_tokens or 0) * in_price + (completion_tokens or 0) * out_price) / 1_000_000.0
    return round(cost, 8)


async def record_model_usage(
    *,
    user_id: str,
    provider: str,
    model: str,
    feature: str,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    latency_ms: int,
    status: str = "ok",
) -> None:
    from .. import database
    try:
        async with database.SessionLocal() as session:
            session.add(
                database.ModelUsageLog(
                    user_id=user_id,
                    provider=provider,
                    model=model,
                    feature=feature,
                    prompt_tokens=prompt_tokens or 0,
                    completion_tokens=completion_tokens or 0,
                    latency_ms=latency_ms,
                    status=status,
                )
            )
            await session.commit()
    except Exception as exc:
        logger.warning("Failed to persist model usage log (%s): %s", feature, type(exc).__name__)


async def _resolve_user_byok_credentials(user_id: str, provider_id: str) -> _ByokCredentials:
    """Resolve and decrypt ONLY the signed-in user's BYOK key for `provider_id`.

    Never falls back to the global server key and never logs the decrypted secret.
    """
    from .. import database

    spec = PROVIDER_CATALOG.get(provider_id)
    if not spec or spec.local_only:
        raise ModelUnavailable(f"Provider '{provider_id}' does not support BYOK hosted calls.")

    async with database.SessionLocal() as session:
        row = await session.scalar(
            select(database.ProviderConfig)
            .where(
                database.ProviderConfig.user_id == user_id,
                database.ProviderConfig.provider == provider_id,
                database.ProviderConfig.enabled == 1,
            )
            .order_by(database.ProviderConfig.created_at.desc())
        )

    if row is None or not row.api_key_encrypted:
        raise ModelUnavailable(
            f"No active BYOK API key configured for provider '{provider_id}'. "
            "Add your own API key in Model Hub to use this model."
        )

    try:
        api_key = decrypt_secret(row.api_key_encrypted).strip()
    except Exception as exc:
        raise ModelUnavailable(
            f"Stored BYOK API key for provider '{provider_id}' could not be decrypted. "
            "Please re-save your API key in Model Hub."
        ) from exc

    if not api_key:
        raise ModelUnavailable(
            f"Stored BYOK API key for provider '{provider_id}' is empty. "
            "Update your API key in Model Hub."
        )

    base_url = (row.base_url or spec.default_base_url).strip().rstrip("/")
    if not base_url:
        raise ModelUnavailable(
            f"No base URL configured for provider '{provider_id}'. Update it in Model Hub."
        )
    try:
        base_url = validate_provider_base_url(base_url, allow_local=False)
    except ValueError as exc:
        raise ModelUnavailable(f"Provider base URL blocked for security: {exc}") from exc

    return _ByokCredentials(
        provider=provider_id,
        protocol=spec.protocol,
        base_url=base_url,
        api_key=api_key,
    )


async def _call_ollama(
    messages: list[dict[str, str]],
    model_name: str,
    temperature: float,
    num_ctx: int,
    max_tokens: int | None = None,
) -> ModelResult:
    options: dict[str, int | float] = {"temperature": temperature, "num_ctx": num_ctx}
    if max_tokens is not None:
        options["num_predict"] = max_tokens

    payload = {
        "model": model_name,
        "messages": messages,
        "stream": False,
        "think": settings.enable_thinking,
        "options": options,
    }
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            response = await client.post(
                f"{settings.ollama_base_url.rstrip('/')}/api/chat",
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException as exc:
        raise ModelUnavailable(
            f"The local model '{model_name}' timed out after {int(settings.request_timeout_seconds)}s."
        ) from exc
    except httpx.ConnectError as exc:
        raise ModelUnavailable(
            "The local model service could not be reached. Start Ollama and verify it is listening on "
            f"{settings.ollama_base_url}."
        ) from exc
    except httpx.HTTPStatusError as exc:
        detail = ""
        try:
            detail = exc.response.json().get("error", "")
        except ValueError:
            detail = exc.response.text[:200]
        raise ModelUnavailable(
            f"Ollama returned HTTP {exc.response.status_code} for model '{model_name}'"
            + (f": {detail}" if detail else ".")
        ) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise ModelUnavailable(
            "The local model service returned an invalid response. Verify the model name with `ollama list`."
        ) from exc

    content = data.get("message", {}).get("content", "").strip()
    if not content:
        raise ModelUnavailable(f"The model '{model_name}' returned an empty response.")

    latency_ms = int((time.perf_counter() - started) * 1000)
    return ModelResult(
        content=content,
        model=model_name,
        provider="ollama",
        prompt_tokens=data.get("prompt_eval_count"),
        completion_tokens=data.get("eval_count"),
        latency_ms=latency_ms,
    )


async def _call_openai_compatible(
    messages: list[dict[str, str]],
    model_name: str,
    temperature: float,
    max_tokens: int | None = None,
    *,
    api_key: str,
    base_url: str,
    provider_label: str = "openai_compatible",
) -> ModelResult:
    if not api_key or not base_url:
        raise ModelUnavailable(f"Hosted provider '{provider_label}' is not configured.")

    payload: dict = {
        "model": model_name,
        "messages": messages,
        "temperature": temperature,
    }
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds, follow_redirects=False) as client:
            response = await client.post(
                f"{base_url.rstrip('/')}/chat/completions",
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException as exc:
        raise ModelUnavailable(
            f"Hosted model '{model_name}' timed out after {int(settings.request_timeout_seconds)}s."
        ) from exc
    except httpx.HTTPStatusError as exc:
        detail = ""
        try:
            err_json = exc.response.json()
            if isinstance(err_json, list) and err_json:
                err_json = err_json[0]
            if isinstance(err_json, dict):
                err_obj = err_json.get("error", err_json)
                detail = err_obj.get("message", "") if isinstance(err_obj, dict) else str(err_obj)
        except ValueError:
            detail = exc.response.text
        detail = detail.strip().replace(api_key, "[redacted]")[:220] if detail else ""
        raise ModelUnavailable(
            f"Hosted provider '{provider_label}' returned HTTP {exc.response.status_code} for model '{model_name}'"
            + (f": {detail}" if detail else ".")
        ) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise ModelUnavailable(
            f"Hosted provider '{provider_label}' could not be reached or returned invalid data."
        ) from exc

    choices = data.get("choices") or []
    content = (choices[0].get("message", {}).get("content", "") if choices else "").strip()
    if not content:
        raise ModelUnavailable(f"Hosted model '{model_name}' returned an empty response.")

    usage = data.get("usage") or {}
    latency_ms = int((time.perf_counter() - started) * 1000)
    return ModelResult(
        content=content,
        model=model_name,
        provider=provider_label,
        prompt_tokens=usage.get("prompt_tokens"),
        completion_tokens=usage.get("completion_tokens"),
        latency_ms=latency_ms,
        estimated_cost_usd=estimate_cost_usd(model_name, usage.get("prompt_tokens"), usage.get("completion_tokens")),
    )


async def _call_anthropic(
    messages: list[dict[str, str]],
    model_name: str,
    temperature: float,
    max_tokens: int | None = None,
    *,
    api_key: str,
    base_url: str,
) -> ModelResult:
    system_parts = [m["content"] for m in messages if m.get("role") == "system" and m.get("content")]
    chat_messages = [
        {"role": m["role"], "content": m["content"]}
        for m in messages
        if m.get("role") in {"user", "assistant"}
    ]
    payload: dict = {
        "model": model_name,
        "messages": chat_messages,
        "temperature": temperature,
        "max_tokens": max_tokens or 1024,
    }
    if system_parts:
        payload["system"] = "\n\n".join(system_parts)

    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds, follow_redirects=False) as client:
            response = await client.post(
                f"{base_url.rstrip('/')}/v1/messages",
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException as exc:
        raise ModelUnavailable(
            f"Hosted model '{model_name}' timed out after {int(settings.request_timeout_seconds)}s."
        ) from exc
    except httpx.HTTPStatusError as exc:
        detail = ""
        try:
            err_json = exc.response.json()
            err_obj = err_json.get("error", err_json) if isinstance(err_json, dict) else err_json
            detail = err_obj.get("message", "") if isinstance(err_obj, dict) else str(err_obj)
        except ValueError:
            detail = exc.response.text
        detail = detail.strip().replace(api_key, "[redacted]")[:220] if detail else ""
        raise ModelUnavailable(
            f"Hosted provider 'anthropic' returned HTTP {exc.response.status_code} for model '{model_name}'"
            + (f": {detail}" if detail else ".")
        ) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise ModelUnavailable("Hosted provider 'anthropic' could not be reached or returned invalid data.") from exc

    blocks = data.get("content") or []
    content = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip()
    if not content:
        raise ModelUnavailable(f"Hosted model '{model_name}' returned an empty response.")

    usage = data.get("usage") or {}
    latency_ms = int((time.perf_counter() - started) * 1000)
    return ModelResult(
        content=content,
        model=model_name,
        provider="anthropic",
        prompt_tokens=usage.get("input_tokens"),
        completion_tokens=usage.get("output_tokens"),
        latency_ms=latency_ms,
        estimated_cost_usd=estimate_cost_usd(model_name, usage.get("input_tokens"), usage.get("output_tokens")),
    )


def _resolve_provider(model_name: str) -> tuple[str, str]:
    if ":" in model_name:
        prefix, rest = model_name.split(":", 1)
        prefix_lower = prefix.strip().lower()
        if prefix_lower == "ollama":
            return "ollama", rest
        if prefix_lower == "openai" and rest.strip().lower().startswith("gemini"):
            return "gemini", rest
        if prefix_lower in _HOSTED_PROVIDER_PREFIXES:
            return prefix_lower, rest
    if settings.openai_configured and model_name == settings.openai_model:
        if "generativelanguage.googleapis.com" in settings.openai_base_url.lower():
            return "gemini", model_name
        return "openai", model_name
    return "ollama", model_name


async def generate_with_metadata(
    messages: list[dict[str, str]],
    model: str | None = None,
    *,
    temperature: float = 0.3,
    num_ctx: int | None = None,
    max_tokens: int | None = None,
    user_id: str | None = None,
    feature: str = "chat",
    db_session=None,
) -> ModelResult:
    candidates: list[str] = [model or settings.model]
    if settings.fallback_model and settings.fallback_model not in candidates:
        candidates.append(settings.fallback_model)

    effective_ctx = num_ctx or settings.num_ctx
    last_error: Exception | None = None

    for candidate in candidates:
        provider, resolved_name = _resolve_provider(candidate)

        if provider != "ollama":
            trial_remaining: int | None = None
            # Signed-in user calls MUST use ONLY that user's decrypted BYOK key,
            # except the limited daily free trial strictly for gemini-3.5-flash chat.
            if user_id is not None:
                try:
                    creds = await _resolve_user_byok_credentials(user_id, provider)
                except ModelUnavailable as exc:
                    can_try_trial = (
                        "no active byok api key" in str(exc).lower()
                        and is_free_trial_eligible(provider, resolved_name, feature)
                    )
                    if not can_try_trial:
                        await record_model_usage(
                            user_id=user_id,
                            provider=provider,
                            model=resolved_name,
                            feature=feature,
                            prompt_tokens=0,
                            completion_tokens=0,
                            latency_ms=0,
                            status="error",
                        )
                        raise exc
                    trial_key, trial_base_url, trial_remaining = await reserve_free_trial_message(
                        user_id,
                        session=db_session,
                    )
                    creds = _ByokCredentials(
                        provider="gemini_trial",
                        protocol="openai_compatible",
                        base_url=trial_base_url,
                        api_key=trial_key,
                    )
            else:
                if not settings.openai_configured:
                    raise ModelUnavailable("Hosted OpenAI-compatible provider is not configured.")
                creds = _ByokCredentials(
                    provider="openai_compatible",
                    protocol="openai_compatible",
                    base_url=settings.openai_base_url,
                    api_key=settings.openai_api_key,
                )

            for attempt in range(settings.max_retries + 1):
                try:
                    if creds.protocol == "anthropic":
                        result = await _call_anthropic(
                            messages,
                            resolved_name,
                            temperature,
                            max_tokens,
                            api_key=creds.api_key,
                            base_url=creds.base_url,
                        )
                    else:
                        result = await _call_openai_compatible(
                            messages,
                            resolved_name,
                            temperature,
                            max_tokens,
                            api_key=creds.api_key,
                            base_url=creds.base_url,
                            provider_label=creds.provider,
                        )
                    if user_id:
                        await record_model_usage(
                            user_id=user_id,
                            provider=result.provider,
                            model=result.model,
                            feature=feature,
                            prompt_tokens=result.prompt_tokens,
                            completion_tokens=result.completion_tokens,
                            latency_ms=result.latency_ms,
                            status="ok",
                        )
                    result.trial_remaining = trial_remaining
                    return result
                except ModelUnavailable as exc:
                    last_error = exc
                    if attempt < settings.max_retries:
                        await asyncio.sleep(0.5 * (2 ** attempt))

            if user_id:
                await record_model_usage(
                    user_id=user_id,
                    provider=provider,
                    model=resolved_name,
                    feature=feature,
                    prompt_tokens=0,
                    completion_tokens=0,
                    latency_ms=0,
                    status="error",
                )
            # Fail clearly for BYOK hosted calls — never silently fall back to global key or another model.
            raise ModelUnavailable(str(last_error) if last_error else "Hosted BYOK call failed.")

        for attempt in range(settings.max_retries + 1):
            try:
                result = await _call_ollama(messages, resolved_name, temperature, effective_ctx, max_tokens)
                if user_id:
                    await record_model_usage(
                        user_id=user_id,
                        provider=result.provider,
                        model=result.model,
                        feature=feature,
                        prompt_tokens=result.prompt_tokens,
                        completion_tokens=result.completion_tokens,
                        latency_ms=result.latency_ms,
                        status="ok",
                    )
                return result
            except ModelUnavailable as exc:
                last_error = exc
                if attempt < settings.max_retries:
                    await asyncio.sleep(0.5 * (2 ** attempt))

    if user_id:
        await record_model_usage(
            user_id=user_id,
            provider=_resolve_provider(candidates[0])[0],
            model=candidates[0],
            feature=feature,
            prompt_tokens=0,
            completion_tokens=0,
            latency_ms=0,
            status="error",
        )
    raise ModelUnavailable(str(last_error) if last_error else "No configured model could be reached.")


async def generate(
    messages: list[dict[str, str]],
    model: str | None = None,
    *,
    user_id: str | None = None,
    feature: str = "chat",
) -> tuple[str, str]:
    result = await generate_with_metadata(messages, model, user_id=user_id, feature=feature)
    return result.content, result.model


async def list_available_models() -> list[dict]:
    models: list[dict] = []
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags")
            response.raise_for_status()
            data = response.json()
            for item in data.get("models", []):
                name = item.get("name", "")
                if not name:
                    continue
                size_bytes = item.get("size", 0)
                size_gb = round(size_bytes / (1024 ** 3), 2) if size_bytes else None
                models.append(
                    {
                        "id": name,
                        "name": name,
                        "provider": "ollama",
                        "local": True,
                        "size_gb": size_gb,
                        "is_default": name == settings.model,
                        "context_limit": settings.num_ctx,
                    }
                )
    except (httpx.HTTPError, ValueError):
        pass

    if settings.openai_configured:
        models.append(
            {
                "id": f"openai:{settings.openai_model}",
                "name": settings.openai_model,
                "provider": "openai_compatible",
                "local": False,
                "size_gb": None,
                "is_default": False,
                "context_limit": None,
            }
        )
    return models
