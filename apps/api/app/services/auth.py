import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..config import settings
from ..database import AuditLog, AuthSession, PasswordResetToken, User, Workspace, WorkspaceMember, get_session

ROLE_RANK = {
    "viewer": 1,
    "member": 2,
    "admin": 3,
    "owner": 4,
}


@dataclass(slots=True)
class AuthUser:
    id: str
    email: str
    display_name: str
    is_authenticated: bool


LOCAL_DEV_USER = AuthUser(
    id="local-dev-user",
    email="local@aether.dev",
    display_name="Local Workspace",
    is_authenticated=False,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1)
    return f"{salt}${base64.b64encode(derived).decode('ascii')}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, encoded = stored_hash.split("$", 1)
        expected = base64.b64decode(encoded.encode("ascii"))
        derived = hashlib.scrypt(password.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1)
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_access_token(user: User, jti: str | None = None) -> tuple[str, str]:
    now = int(time.time())
    token_jti = jti or uuid4().hex
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    payload = _b64url_encode(
        json.dumps(
            {
                "sub": user.id,
                "email": user.email,
                "name": user.display_name,
                "jti": token_jti,
                "iat": now,
                "exp": now + settings.jwt_expire_minutes * 60,
            },
            separators=(",", ":"),
        ).encode("utf-8")
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = hmac.new(settings.jwt_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(sig)}", token_jti


def decode_access_token(token: str) -> dict | None:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        header_b64, payload_b64, sig_b64 = parts
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        if header.get("alg") != "HS256":
            return None
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(settings.jwt_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


async def create_session_tokens(
    session: AsyncSession,
    user: User,
    user_agent: str | None = None,
) -> tuple[str, str]:
    access_token, jti = create_access_token(user)
    raw_refresh = secrets.token_urlsafe(48)
    auth_session = AuthSession(
        user_id=user.id,
        refresh_token_hash=hash_token(raw_refresh),
        jti=jti,
        user_agent=(user_agent or "")[:300] or None,
        expires_at=_utcnow() + timedelta(days=settings.refresh_expire_days),
    )
    session.add(auth_session)
    await session.flush()
    return access_token, raw_refresh


async def revoke_all_user_sessions(session: AsyncSession, user_id: str) -> int:
    rows = list(
        await session.scalars(
            select(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        )
    )
    now = _utcnow()
    for row in rows:
        row.revoked_at = now
    return len(rows)


async def rotate_refresh_token(
    session: AsyncSession,
    raw_refresh: str,
    user_agent: str | None = None,
) -> tuple[User, str, str]:
    token_h = hash_token(raw_refresh)
    record = await session.scalar(select(AuthSession).where(AuthSession.refresh_token_hash == token_h))
    now = _utcnow()
    if not record:
        raise HTTPException(status_code=401, detail="Invalid or revoked refresh token.")
    if record.revoked_at is not None:
        # Refresh token reuse detected: revoke all active sessions for this user.
        await revoke_all_user_sessions(session, record.user_id)
        await session.commit()
        raise HTTPException(status_code=401, detail="Refresh token reuse detected. Please sign in again.")

    exp = record.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp <= now:
        raise HTTPException(status_code=401, detail="Refresh token has expired. Please sign in again.")

    user = await session.scalar(select(User).where(User.id == record.user_id))
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User account is unavailable.")

    # Revoke old session token and issue a fresh pair
    record.revoked_at = now
    new_access, new_refresh = await create_session_tokens(session, user, user_agent=user_agent)
    return user, new_access, new_refresh


async def revoke_refresh_token(session: AsyncSession, raw_refresh: str) -> bool:
    token_h = hash_token(raw_refresh)
    record = await session.scalar(select(AuthSession).where(AuthSession.refresh_token_hash == token_h))
    if not record or record.revoked_at is not None:
        return False
    record.revoked_at = _utcnow()
    return True


async def create_password_reset_token(session: AsyncSession, user: User) -> str:
    raw = secrets.token_urlsafe(32)
    record = PasswordResetToken(
        user_id=user.id,
        token_hash=hash_token(raw),
        expires_at=_utcnow() + timedelta(minutes=30),
    )
    session.add(record)
    await session.flush()
    return raw


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48] or "workspace"
    return f"{base}-{uuid4().hex[:8]}"


async def ensure_default_workspace(session: AsyncSession, user: User) -> Workspace:
    existing = await session.scalar(
        select(Workspace)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id)
        .order_by(Workspace.created_at)
    )
    if existing:
        return existing

    ws = Workspace(
        name=f"{user.display_name}'s Workspace",
        slug=_slugify(user.display_name),
        owner_id=user.id,
    )
    session.add(ws)
    await session.flush()
    session.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="owner"))
    await session.flush()
    return ws


async def require_workspace_role(
    session: AsyncSession,
    workspace_id: str,
    user_id: str,
    min_role: str = "viewer",
) -> WorkspaceMember:
    membership = await session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found")
    if ROLE_RANK.get(membership.role, 0) < ROLE_RANK.get(min_role, 99):
        raise HTTPException(status_code=403, detail=f"Requires '{min_role}' role or higher.")
    return membership


async def record_audit_log(
    session: AsyncSession,
    *,
    action: str,
    resource_type: str,
    user_id: str | None = None,
    workspace_id: str | None = None,
    resource_id: str | None = None,
    metadata: dict | None = None,
) -> None:
    session.add(
        AuditLog(
            user_id=user_id,
            workspace_id=workspace_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata_json=json.dumps(metadata) if metadata is not None else None,
        )
    )


async def get_current_user(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
) -> AuthUser:
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        payload = decode_access_token(token)
        if not payload or not payload.get("sub"):
            raise HTTPException(status_code=401, detail="Invalid or expired access token.")
        user = await session.scalar(select(User).where(User.id == str(payload["sub"])))
        if not user or not user.is_active:
            raise HTTPException(status_code=401, detail="User account no longer exists.")
        return AuthUser(id=user.id, email=user.email, display_name=user.display_name, is_authenticated=True)

    if settings.auth_required:
        raise HTTPException(status_code=401, detail="Authentication required. Please sign in.")

    return LOCAL_DEV_USER
