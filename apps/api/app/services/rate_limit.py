import time
from collections import defaultdict, deque
from fastapi import Depends, HTTPException, Request
from ..config import settings
from .auth import AuthUser, get_current_user

_buckets: dict[str, deque[float]] = defaultdict(deque)
_MAX_BUCKETS = 4096


def reset_rate_limits() -> None:
    _buckets.clear()


def _prune_stale_buckets(now: float, window_seconds: int) -> None:
    if len(_buckets) < _MAX_BUCKETS:
        return
    cutoff = now - window_seconds
    stale_keys = [k for k, q in _buckets.items() if not q or q[-1] <= cutoff]
    for k in stale_keys:
        _buckets.pop(k, None)


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for") or ""
    if forwarded:
        # Rightmost entry appended by the trusted reverse proxy is harder to spoof than leftmost.
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if parts:
            return parts[-1]
    return request.client.host if request.client else "unknown"


def _check_bucket(key: str, limit: int, window_seconds: int = 60) -> None:
    if not settings.rate_limit_enabled:
        return
    now = time.monotonic()
    _prune_stale_buckets(now, window_seconds)
    q = _buckets[key]
    cutoff = now - window_seconds
    while q and q[0] <= cutoff:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded. Please wait a moment before sending more requests.",
            headers={"Retry-After": str(window_seconds)},
        )
    q.append(now)


def _client_key(request: Request, user: AuthUser, scope: str) -> str:
    if user.is_authenticated:
        identity = f"user:{user.id}"
    else:
        identity = f"ip:{get_client_ip(request)}"
    return f"{scope}:{identity}"


async def limit_llm_requests(
    request: Request,
    user: AuthUser = Depends(get_current_user),
) -> AuthUser:
    _check_bucket(_client_key(request, user, "llm"), settings.rate_limit_llm_per_minute)
    return user


async def limit_read_requests(
    request: Request,
    user: AuthUser = Depends(get_current_user),
) -> AuthUser:
    _check_bucket(_client_key(request, user, "read"), settings.rate_limit_read_per_minute)
    return user
