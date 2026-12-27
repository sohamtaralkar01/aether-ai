import time
from collections import defaultdict, deque
from fastapi import Depends, HTTPException, Request
from ..config import settings
from .auth import AuthUser, get_current_user

_buckets: dict[str, deque[float]] = defaultdict(deque)


def reset_rate_limits() -> None:
    _buckets.clear()


def _check_bucket(key: str, limit: int, window_seconds: int = 60) -> None:
    if not settings.rate_limit_enabled:
        return
    now = time.monotonic()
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
        forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        ip = forwarded or (request.client.host if request.client else "unknown")
        identity = f"ip:{ip}"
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
