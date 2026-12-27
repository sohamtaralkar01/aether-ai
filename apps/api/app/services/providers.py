import ipaddress
import time
from dataclasses import dataclass
from urllib.parse import urlparse
import httpx
from ..config import settings


@dataclass(frozen=True, slots=True)
class ProviderSpec:
    id: str
    name: str
    protocol: str  # "openai_compatible" | "anthropic" | "ollama"
    default_base_url: str
    default_model: str
    requires_api_key: bool
    local_only: bool = False
    sample_models: tuple[str, ...] = ()


PROVIDER_CATALOG: dict[str, ProviderSpec] = {
    "gemini": ProviderSpec(
        id="gemini",
        name="Google Gemini",
        protocol="openai_compatible",
        default_base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        default_model="gemini-2.5-flash",
        requires_api_key=True,
        sample_models=("gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"),
    ),
    "openai": ProviderSpec(
        id="openai",
        name="OpenAI",
        protocol="openai_compatible",
        default_base_url="https://api.openai.com/v1",
        default_model="gpt-4o-mini",
        requires_api_key=True,
        sample_models=("gpt-4o-mini", "gpt-4o", "o3-mini"),
    ),
    "anthropic": ProviderSpec(
        id="anthropic",
        name="Anthropic Claude",
        protocol="anthropic",
        default_base_url="https://api.anthropic.com",
        default_model="claude-3-7-sonnet-latest",
        requires_api_key=True,
        sample_models=("claude-3-7-sonnet-latest", "claude-3-5-haiku-latest"),
    ),
    "deepseek": ProviderSpec(
        id="deepseek",
        name="DeepSeek",
        protocol="openai_compatible",
        default_base_url="https://api.deepseek.com/v1",
        default_model="deepseek-chat",
        requires_api_key=True,
        sample_models=("deepseek-chat", "deepseek-reasoner"),
    ),
    "mistral": ProviderSpec(
        id="mistral",
        name="Mistral",
        protocol="openai_compatible",
        default_base_url="https://api.mistral.ai/v1",
        default_model="mistral-small-latest",
        requires_api_key=True,
        sample_models=("mistral-small-latest", "mistral-large-latest"),
    ),
    "groq": ProviderSpec(
        id="groq",
        name="Groq",
        protocol="openai_compatible",
        default_base_url="https://api.groq.com/openai/v1",
        default_model="llama-3.3-70b-versatile",
        requires_api_key=True,
        sample_models=("llama-3.3-70b-versatile", "llama-3.1-8b-instant"),
    ),
    "openrouter": ProviderSpec(
        id="openrouter",
        name="OpenRouter",
        protocol="openai_compatible",
        default_base_url="https://openrouter.ai/api/v1",
        default_model="google/gemini-2.5-flash",
        requires_api_key=True,
        sample_models=("google/gemini-2.5-flash", "anthropic/claude-3.5-sonnet"),
    ),
    "together": ProviderSpec(
        id="together",
        name="Together AI",
        protocol="openai_compatible",
        default_base_url="https://api.together.xyz/v1",
        default_model="meta-llama/Llama-3.3-70B-Instruct-Turbo",
        requires_api_key=True,
        sample_models=("meta-llama/Llama-3.3-70B-Instruct-Turbo",),
    ),
    "ollama": ProviderSpec(
        id="ollama",
        name="Ollama (Local / Remote)",
        protocol="ollama",
        default_base_url="http://localhost:11434",
        default_model="qwen3.5:4b",
        requires_api_key=False,
        local_only=True,
        sample_models=("qwen3.5:4b", "nomic-embed-text"),
    ),
    "sarvam": ProviderSpec(
        id="sarvam",
        name="Sarvam AI (Voice STT/TTS)",
        protocol="sarvam",
        default_base_url="https://api.sarvam.ai",
        default_model="saaras:v4",
        requires_api_key=True,
        sample_models=("saaras:v4", "bulbul:v4-flash"),
    ),
    "custom": ProviderSpec(
        id="custom",
        name="Custom OpenAI-Compatible",
        protocol="openai_compatible",
        default_base_url="",
        default_model="",
        requires_api_key=True,
        sample_models=(),
    ),
}


def validate_provider_base_url(raw_url: str, *, allow_local: bool = False) -> str:
    url = raw_url.strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Base URL must be a valid http:// or https:// URL.")
    if not allow_local and settings.is_production:
        if parsed.scheme != "https":
            raise ValueError("Production provider endpoints must use HTTPS.")
        host = parsed.hostname.lower()
        if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
            raise ValueError("Localhost/loopback URLs are blocked in production.")
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_metadata if hasattr(ip, "is_metadata") else False:
                raise ValueError("Private network IP addresses are blocked in production.")
        except ValueError as exc:
            if "blocked" in str(exc):
                raise
    return url


async def test_provider_connection(
    provider_id: str,
    base_url: str,
    api_key: str | None,
    timeout: float = 8.0,
) -> tuple[bool, int, list[str], str | None]:
    spec = PROVIDER_CATALOG.get(provider_id)
    if not spec:
        return False, 0, [], f"Unknown provider '{provider_id}'."

    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            if spec.protocol == "ollama":
                res = await client.get(f"{base_url.rstrip('/')}/api/tags")
                res.raise_for_status()
                models = [m.get("name", "") for m in res.json().get("models", []) if m.get("name")]
            elif spec.protocol == "anthropic":
                headers = {
                    "x-api-key": api_key or "",
                    "anthropic-version": "2023-06-01",
                }
                res = await client.get(f"{base_url.rstrip('/')}/v1/models", headers=headers)
                res.raise_for_status()
                models = [m.get("id", "") for m in res.json().get("data", []) if m.get("id")]
            elif spec.protocol == "sarvam":
                # Validate Sarvam key shape cleanly without sending audio bytes on connection check.
                if not (api_key or "").strip():
                    return False, 0, [], "Sarvam API key is required."
                latency_ms = int((time.perf_counter() - started) * 1000)
                return True, latency_ms, list(spec.sample_models), None
            else:
                headers = {"Authorization": f"Bearer {api_key or ''}"}
                res = await client.get(f"{base_url.rstrip('/')}/models", headers=headers)
                res.raise_for_status()
                data = res.json()
                models = [m.get("id", "") for m in (data.get("data") or []) if m.get("id")]
        latency_ms = int((time.perf_counter() - started) * 1000)
        return True, latency_ms, models[:30], None
    except httpx.HTTPStatusError as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return False, latency_ms, [], f"HTTP {exc.response.status_code} returned by provider."
    except (httpx.HTTPError, ValueError) as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return False, latency_ms, [], f"Connection failed: {type(exc).__name__}"
