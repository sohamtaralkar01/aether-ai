from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..database import User, get_session
from ..schemas import AuthResponse, LoginRequest, RegisterRequest, UserOut
from ..services.auth import AuthUser, create_access_token, get_current_user, hash_password, verify_password
from ..services.rate_limit import _check_bucket

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _auth_rate_key(request: Request, action: str) -> str:
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    ip = forwarded or (request.client.host if request.client else "unknown")
    return f"auth:{action}:{ip}"


@router.post("/register", response_model=AuthResponse, status_code=201)
async def register(
    payload: RegisterRequest,
    request: Request,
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
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)

    token = create_access_token(user)
    return AuthResponse(
        access_token=token,
        user=UserOut(id=user.id, email=user.email, display_name=user.display_name, is_authenticated=True),
    )


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    _check_bucket(_auth_rate_key(request, "login"), limit=15, window_seconds=60)
    email = payload.email.strip().lower()
    user = await session.scalar(select(User).where(User.email == email))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    token = create_access_token(user)
    return AuthResponse(
        access_token=token,
        user=UserOut(id=user.id, email=user.email, display_name=user.display_name, is_authenticated=True),
    )


@router.get("/me", response_model=UserOut)
async def me(user: AuthUser = Depends(get_current_user)):
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_authenticated=user.is_authenticated,
    )
