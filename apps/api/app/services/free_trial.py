"""Server-enforced daily free trial for gemini-3.5-flash.

Rules:
- Applies to feature in {"chat", "agent", "research", "graph"} and model "gemini-3.5-flash" (provider="gemini").
- Per-user daily limit (default 50 messages/UTC day) + global daily cap across all users.
- Users with their own active Gemini BYOK key never consume free trial quota.
- Never exposes the server Gemini key.
"""

from datetime import datetime, timezone
from sqlalchemy import func, select
from ..config import settings
from .. import database

GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
FREE_TRIAL_FEATURES = frozenset({"chat", "agent", "research", "graph"})


class FreeTrialExceeded(RuntimeError):
    pass


def utc_today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def is_free_trial_eligible(provider: str, model_name: str, feature: str) -> bool:
    if not settings.free_trial_enabled:
        return False
    if feature not in FREE_TRIAL_FEATURES:
        return False
    if provider != "gemini":
        return False
    if model_name.strip().lower() != settings.free_trial_model.strip().lower():
        return False
    return bool(settings.effective_gemini_api_key)


async def user_has_gemini_byok_key(user_id: str) -> bool:
    async with database.SessionLocal() as session:
        row = await session.scalar(
            select(database.ProviderConfig.id).where(
                database.ProviderConfig.user_id == user_id,
                database.ProviderConfig.provider == "gemini",
                database.ProviderConfig.enabled == 1,
                database.ProviderConfig.api_key_encrypted.isnot(None),
            )
        )
    return row is not None


async def get_free_trial_status(user_id: str) -> dict:
    day = utc_today()
    has_key = await user_has_gemini_byok_key(user_id)
    async with database.SessionLocal() as session:
        user_row = await session.scalar(
            select(database.FreeTrialUsage).where(
                database.FreeTrialUsage.user_id == user_id,
                database.FreeTrialUsage.day_utc == day,
            )
        )
        global_used = int(
            (
                await session.scalar(
                    select(func.coalesce(func.sum(database.FreeTrialUsage.count), 0)).where(
                        database.FreeTrialUsage.day_utc == day
                    )
                )
            )
            or 0
        )
    used_today = int(user_row.count) if user_row else 0
    remaining_today = max(0, settings.free_trial_per_user_daily - used_today)
    global_remaining = max(0, settings.free_trial_global_daily - global_used)
    return {
        "enabled": bool(settings.free_trial_enabled and settings.effective_gemini_api_key),
        "model": f"gemini:{settings.free_trial_model}",
        "daily_limit": settings.free_trial_per_user_daily,
        "used_today": used_today,
        "remaining_today": remaining_today,
        "global_daily_limit": settings.free_trial_global_daily,
        "global_remaining_today": global_remaining,
        "has_own_gemini_key": has_key,
    }


async def reserve_free_trial_message(
    user_id: str,
    *,
    session=None,
) -> tuple[str, str, int]:
    """Check & increment free trial quota. Returns (api_key, base_url, remaining_today).

    When `session` is provided, uses the caller's DB session/transaction (avoids SQLite write locks).
    """
    api_key = settings.effective_gemini_api_key
    if not api_key:
        raise FreeTrialExceeded(
            "Free trial is not configured on this server. Add your own Gemini API key in Model Hub."
        )
    day = utc_today()

    async def _run(s) -> int:
        global_used = int(
            (
                await s.scalar(
                    select(func.coalesce(func.sum(database.FreeTrialUsage.count), 0)).where(
                        database.FreeTrialUsage.day_utc == day
                    )
                )
            )
            or 0
        )
        if global_used >= settings.free_trial_global_daily:
            raise FreeTrialExceeded(
                "Today's free trial capacity across all users has been reached. "
                "Add your own Gemini API key in Model Hub to continue."
            )

        user_row = await s.scalar(
            select(database.FreeTrialUsage).where(
                database.FreeTrialUsage.user_id == user_id,
                database.FreeTrialUsage.day_utc == day,
            )
        )
        current_count = int(user_row.count) if user_row else 0
        if current_count >= settings.free_trial_per_user_daily:
            raise FreeTrialExceeded(
                f"Daily free trial limit reached ({settings.free_trial_per_user_daily}/"
                f"{settings.free_trial_per_user_daily} messages used today for {settings.free_trial_model}). "
                "Add your own Gemini API key in Model Hub to continue."
            )

        if user_row is None:
            user_row = database.FreeTrialUsage(user_id=user_id, day_utc=day, count=1)
            s.add(user_row)
            await s.flush()
            return settings.free_trial_per_user_daily - 1
        user_row.count = current_count + 1
        user_row.updated_at = datetime.now(timezone.utc)
        await s.flush()
        return settings.free_trial_per_user_daily - int(user_row.count)

    if session is not None:
        remaining = await _run(session)
    else:
        async with database.SessionLocal() as own_session:
            remaining = await _run(own_session)
            await own_session.commit()

    return api_key, GEMINI_OPENAI_BASE_URL, max(0, remaining)
