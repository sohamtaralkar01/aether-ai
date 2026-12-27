import asyncio
import time
from dataclasses import dataclass
import httpx
from ..config import settings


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
    except Exception:
        pass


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
) -> ModelResult:
    if not settings.openai_configured:
        raise ModelUnavailable("Hosted OpenAI-compatible provider is not configured.")

    payload: dict = {
        "model": model_name,
        "messages": messages,
        "temperature": temperature,
    }
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens

    headers = {
        "Authorization": f"Bearer {settings.openai_api_key}",
        "Content-Type": "application/json",
    }
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            response = await client.post(
                f"{settings.openai_base_url.rstrip('/')}/chat/completions",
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
        detail = detail.strip().replace(settings.openai_api_key, "[redacted]")[:220] if detail else ""
        raise ModelUnavailable(
            f"Hosted provider returned HTTP {exc.response.status_code} for model '{model_name}'"
            + (f": {detail}" if detail else ".")
        ) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise ModelUnavailable("Hosted model provider could not be reached or returned invalid data.") from exc

    choices = data.get("choices") or []
    content = (choices[0].get("message", {}).get("content", "") if choices else "").strip()
    if not content:
        raise ModelUnavailable(f"Hosted model '{model_name}' returned an empty response.")

    usage = data.get("usage") or {}
    latency_ms = int((time.perf_counter() - started) * 1000)
    return ModelResult(
        content=content,
        model=model_name,
        provider="openai_compatible",
        prompt_tokens=usage.get("prompt_tokens"),
        completion_tokens=usage.get("completion_tokens"),
        latency_ms=latency_ms,
        estimated_cost_usd=estimate_cost_usd(model_name, usage.get("prompt_tokens"), usage.get("completion_tokens")),
    )


def _resolve_provider(model_name: str) -> tuple[str, str]:
    if model_name.startswith("openai:"):
        return "openai_compatible", model_name.removeprefix("openai:")
    if model_name.startswith("ollama:"):
        return "ollama", model_name.removeprefix("ollama:")
    if settings.openai_configured and model_name == settings.openai_model:
        return "openai_compatible", model_name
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
) -> ModelResult:
    candidates: list[str] = [model or settings.model]
    if settings.fallback_model and settings.fallback_model not in candidates:
        candidates.append(settings.fallback_model)

    effective_ctx = num_ctx or settings.num_ctx
    last_error: Exception | None = None

    for candidate in candidates:
        provider, resolved_name = _resolve_provider(candidate)
        for attempt in range(settings.max_retries + 1):
            try:
                if provider == "openai_compatible":
                    result = await _call_openai_compatible(messages, resolved_name, temperature, max_tokens)
                else:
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


async def generate(messages: list[dict[str, str]], model: str | None = None) -> tuple[str, str]:
    result = await generate_with_metadata(messages, model)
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
