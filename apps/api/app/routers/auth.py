from datetime import datetime, timezone
from urllib.parse import urlparse
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from ..config import settings
from ..database import PasswordResetToken, User, get_session
from ..schemas import (
    AuthResponse,
    LoginRequest,
    PasswordResetConfirm,
    PasswordResetRequest,
    RegisterRequest,
    UserOut,
)
from ..services.auth import (
    AuthUser,
    create_password_reset_token,
    create_session_tokens,
    ensure_default_workspace,
    get_current_user,
    hash_password,
    hash_token,
    record_audit_log,
    revoke_all_user_sessions,
    revoke_refresh_token,
    rotate_refresh_token,
    verify_password,
)
from ..services.rate_limit import _check_bucket, get_client_ip

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

REFRESH_COOKIE_NAME = "aether_refresh"


def _auth_rate_key(request: Request, action: str) -> str:
    return f"auth:{action}:{get_client_ip(request)}"


def _verify_cookie_csrf(request: Request) -> None:
    """Block cross-site CSRF on cookie-authenticated POST endpoints (/refresh, /logout)."""
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if not origin:
        referer = (request.headers.get("referer") or "").strip()
        if referer:
            parsed = urlparse(referer)
            if parsed.scheme and parsed.netloc:
                origin = f"{parsed.scheme}://{parsed.netloc}"

    allowed = {o.lower().rstrip("/") for o in settings.allowed_origins}
    if settings.is_production:
        if not origin or origin.lower() not in allowed:
            raise HTTPException(status_code=403, detail="Cross-site request rejected.")
    elif origin and allowed and origin.lower() not in allowed:
        raise HTTPException(status_code=403, detail="Cross-site request rejected.")


def _set_refresh_cookie(response: Response, raw_refresh: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh,
        httponly=True,
        secure=settings.cookie_secure or settings.is_production,
        samesite="none" if settings.is_production else "lax",
        max_age=settings.refresh_expire_days * 86400,
        path="/api/v1/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path="/api/v1/auth",
        samesite="none" if settings.is_production else "lax",
        secure=settings.cookie_secure or settings.is_production,
    )


@router.post("/register", response_model=AuthResponse, status_code=201)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
):
    _check_bucket(_auth_rate_key(request, "register"), limit=10, window_seconds=60)
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Please provide a valid email address.")

    existing = await session.scalar(select(User).where(User.email == email))
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    user = User(
        email=email,
        display_name=payload.display_name.strip(),
        password_hash=hash_password(payload.password),
        is_active=1,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from exc

    ws = await ensure_default_workspace(session, user)
    access_token, refresh_token = await create_session_tokens(
        session, user, user_agent=request.headers.get("user-agent")
    )
    await record_audit_log(
        session,
        action="auth.register",
        resource_type="user",
        user_id=user.id,
        workspace_id=ws.id,
        resource_id=user.id,
    )
    await session.commit()
    await session.refresh(user)

    _set_refresh_cookie(response, refresh_token)
    return AuthResponse(
        access_token=access_token,
        user=UserOut(id=user.id, email=user.email, display_name=user.display_name, is_authenticated=True),
    )


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
):
    _check_bucket(_auth_rate_key(request, "login"), limit=15, window_seconds=60)
    email = payload.email.strip().lower()
    _check_bucket(f"auth:login_email:{email}", limit=10, window_seconds=60)
    user = await session.scalar(select(User).where(User.email == email))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    ws = await ensure_default_workspace(session, user)
    access_token, refresh_token = await create_session_tokens(
        session, user, user_agent=request.headers.get("user-agent")
    )
    await record_audit_log(
        session,
        action="auth.login",
        resource_type="user",
        user_id=user.id,
        workspace_id=ws.id,
        resource_id=user.id,
    )
    await session.commit()

    _set_refresh_cookie(response, refresh_token)
    return AuthResponse(
        access_token=access_token,
        user=UserOut(id=user.id, email=user.email, display_name=user.display_name, is_authenticated=True),
    )


@router.post("/refresh", response_model=AuthResponse)
async def refresh(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    aether_refresh: str | None = Cookie(default=None),
):
    _check_bucket(_auth_rate_key(request, "refresh"), limit=30, window_seconds=60)
    _verify_cookie_csrf(request)
    raw_refresh = (aether_refresh or "").strip()
    if not raw_refresh:
        raise HTTPException(status_code=401, detail="Refresh token cookie required.")

    user, new_access, new_refresh = await rotate_refresh_token(
        session, raw_refresh, user_agent=request.headers.get("user-agent")
    )
    await session.commit()

    _set_refresh_cookie(response, new_refresh)
    return AuthResponse(
        access_token=new_access,
        user=UserOut(id=user.id, email=user.email, display_name=user.display_name, is_authenticated=True),
    )


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    aether_refresh: str | None = Cookie(default=None),
):
    _verify_cookie_csrf(request)
    raw_refresh = (aether_refresh or "").strip()
    revoked = False
    if raw_refresh:
        revoked = await revoke_refresh_token(session, raw_refresh)
        await session.commit()
    _clear_refresh_cookie(response)
    return {"logged_out": True, "session_revoked": revoked}


@router.post("/password-reset/request")
async def request_password_reset(
    payload: PasswordResetRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    _check_bucket(_auth_rate_key(request, "pwreset"), limit=5, window_seconds=60)
    email = payload.email.strip().lower()
    user = await session.scalar(select(User).where(User.email == email))
    if user and user.is_active:
        await create_password_reset_token(session, user)
        await record_audit_log(
            session,
            action="auth.password_reset_requested",
            resource_type="user",
            user_id=user.id,
            resource_id=user.id,
        )
        await session.commit()
    # Always return generic message to prevent email enumeration
    return {
        "accepted": True,
        "message": "If an account exists for this email, password reset instructions have been prepared.",
    }


@router.post("/password-reset/confirm")
async def confirm_password_reset(
    payload: PasswordResetConfirm,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    _check_bucket(_auth_rate_key(request, "pwconfirm"), limit=10, window_seconds=60)
    token_h = hash_token(payload.token.strip())
    record = await session.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == token_h))
    now = datetime.now(timezone.utc)
    if not record or record.used_at is not None:
        raise HTTPException(status_code=400, detail="Invalid or already-used reset token.")
    exp = record.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp <= now:
        raise HTTPException(status_code=400, detail="Reset token has expired.")

    user = await session.scalar(select(User).where(User.id == record.user_id))
    if not user:
        raise HTTPException(status_code=400, detail="Invalid reset token.")

    user.password_hash = hash_password(payload.new_password)
    record.used_at = now
    await revoke_all_user_sessions(session, user.id)
    await record_audit_log(
        session,
        action="auth.password_reset_completed",
        resource_type="user",
        user_id=user.id,
        resource_id=user.id,
    )
    await session.commit()
    return {"reset": True}


@router.get("/me", response_model=UserOut)
async def me(user: AuthUser = Depends(get_current_user)):
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_authenticated=user.is_authenticated,
    )
