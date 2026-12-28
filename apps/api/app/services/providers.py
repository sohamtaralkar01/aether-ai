import asyncio
import ipaddress
import socket
import time
from dataclasses import dataclass
from urllib.parse import urlparse, urlunparse
import httpx
from ..config import settings

_BLOCKED_HOSTNAMES = frozenset({
    "localhost",
    "127.0.0.1",
    "::1",
    "0.0.0.0",
    "metadata.google.internal",
    "metadata.goog",
})
_BLOCKED_NETWORKS = (
    ipaddress.ip_network("100.64.0.0/10"),     # CGNAT / Alibaba metadata
    ipaddress.ip_network("169.254.0.0/16"),    # IPv4 link-local / AWS/Azure/GCP metadata
    ipaddress.ip_network("fd00:ec2::254/128"), # AWS IPv6 IMDS
)


def is_blocked_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True if an IP address is private, loopback, link-local, reserved, multicast, unspecified, or metadata."""
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_reserved
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
    ):
        return True
    return any(ip_obj in net for net in _BLOCKED_NETWORKS)


def resolve_and_validate_public_host(hostname: str, port: int | None = None) -> list[str]:
    """Resolve hostname and verify EVERY returned IPv4/IPv6 address is publicly routable."""
    host = hostname.strip().lower().rstrip(".")
    if not host:
        raise ValueError("Hostname is required.")
    if host in _BLOCKED_HOSTNAMES or host.endswith(".local") or host.endswith(".internal"):
        raise ValueError(f"Host '{host}' is blocked for security.")

    # Handle IP literal directly (strip IPv6 brackets if present).
    ip_candidate = host.strip("[]")
    try:
        ip_obj = ipaddress.ip_address(ip_candidate)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        if is_blocked_ip(ip_obj):
            raise ValueError(f"IP address '{ip_obj}' is blocked for security.")
        return [str(ip_obj)]

    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve host '{host}'.") from exc

    validated_ips: list[str] = []
    for info in infos:
        ip_str = info[4][0]
        try:
            resolved = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if is_blocked_ip(resolved):
            raise ValueError(f"Resolved IP address '{resolved}' for host '{host}' is blocked for security.")
        if ip_str not in validated_ips:
            validated_ips.append(ip_str)

    if not validated_ips:
        raise ValueError(f"No valid public IP addresses resolved for host '{host}'.")
    return validated_ips


async def resolve_and_validate_public_host_async(hostname: str, port: int | None = None) -> list[str]:
    """Run DNS validation off the event loop so slow/stalled lookups cannot block FastAPI."""
    return await asyncio.to_thread(resolve_and_validate_public_host, hostname, port)


def build_pinned_request(url: str, validated_ips: list[str]) -> tuple[str, dict[str, str], dict]:
    """Rewrite a validated URL to pin the socket connection to `validated_ips[0]`.

    Returns (pinned_url, extra_headers, httpx_extensions) preserving Host and TLS SNI
    so DNS rebinding cannot redirect the actual connection to a private/metadata IP.
    """
    parsed = urlparse(url)
    host = parsed.hostname or ""
    pinned_ip = validated_ips[0]
    ip_host = f"[{pinned_ip}]" if ":" in pinned_ip else pinned_ip

    default_port = 443 if parsed.scheme == "https" else 80
    if parsed.port and parsed.port != default_port:
        netloc = f"{ip_host}:{parsed.port}"
        host_header = f"{host}:{parsed.port}"
    else:
        netloc = ip_host
        host_header = host

    pinned_url = urlunparse(parsed._replace(netloc=netloc))
    headers = {"Host": host_header}
    extensions = {"sni_hostname": host} if parsed.scheme == "https" else {}
    return pinned_url, headers, extensions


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


def validate_provider_base_url(
    raw_url: str,
    *,
    allow_local: bool = False,
    resolve_dns: bool = True,
) -> str:
    url = raw_url.strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Base URL must be a valid http:// or https:// URL.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Base URL must not include embedded credentials.")
    if not allow_local and settings.is_production:
        if parsed.scheme != "https":
            raise ValueError("Production provider endpoints must use HTTPS.")
        host = parsed.hostname.lower().rstrip(".")
        if host in _BLOCKED_HOSTNAMES or host.endswith(".local") or host.endswith(".internal"):
            raise ValueError("Localhost/loopback or metadata URLs are blocked in production.")
        if resolve_dns:
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
            resolve_and_validate_public_host(host, port)
        else:
            try:
                ip_obj = ipaddress.ip_address(host.strip("[]"))
            except ValueError:
                ip_obj = None
            if ip_obj is not None and is_blocked_ip(ip_obj):
                raise ValueError("Private, loopback, link-local, or reserved IP addresses are blocked in production.")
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

    allow_local = provider_id == "ollama" and not settings.is_production
    try:
        # Re-validate off the event loop right before connecting to prevent stale/rebound DNS.
        safe_url = validate_provider_base_url(base_url, allow_local=allow_local, resolve_dns=False)
        parsed = urlparse(safe_url)
        pinned_ips: list[str] | None = None
        if not allow_local and settings.is_production:
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
            pinned_ips = await resolve_and_validate_public_host_async(parsed.hostname or "", port)
    except ValueError as exc:
        return False, 0, [], str(exc)

    def _target(path: str, headers: dict[str, str] | None = None) -> tuple[str, dict[str, str], dict]:
        full = f"{safe_url}{path}"
        if pinned_ips:
            pinned_url, pin_headers, extensions = build_pinned_request(full, pinned_ips)
            merged = {**(headers or {}), **pin_headers}
            return pinned_url, merged, extensions
        return full, dict(headers or {}), {}

    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            if spec.protocol == "ollama":
                req_url, req_headers, req_ext = _target("/api/tags")
                res = await client.get(req_url, headers=req_headers or None, extensions=req_ext or None)
                res.raise_for_status()
                models = [m.get("name", "") for m in res.json().get("models", []) if m.get("name")]
            elif spec.protocol == "anthropic":
                req_url, req_headers, req_ext = _target(
                    "/v1/models",
                    {
                        "x-api-key": api_key or "",
                        "anthropic-version": "2023-06-01",
                    },
                )
                res = await client.get(req_url, headers=req_headers, extensions=req_ext or None)
                res.raise_for_status()
                models = [m.get("id", "") for m in res.json().get("data", []) if m.get("id")]
            elif spec.protocol == "sarvam":
                # Validate Sarvam key shape cleanly without sending audio bytes on connection check.
                if not (api_key or "").strip():
                    return False, 0, [], "Sarvam API key is required."
                latency_ms = int((time.perf_counter() - started) * 1000)
                return True, latency_ms, list(spec.sample_models), None
            else:
                req_url, req_headers, req_ext = _target(
                    "/models",
                    {"Authorization": f"Bearer {api_key or ''}"},
                )
                res = await client.get(req_url, headers=req_headers, extensions=req_ext or None)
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
