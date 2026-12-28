"""Tests for Alembic migrations and unique (user_id, provider) enforcement."""

import sqlite3
from pathlib import Path
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from app.config import settings
from app.main import app


def _make_alembic_cfg(db_path: Path) -> Config:
    api_dir = Path(__file__).resolve().parent.parent
    cfg = Config(str(api_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(api_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    return cfg


def test_alembic_upgrade_downgrade_and_dedupe(tmp_path):
    db_path = tmp_path / "alembic_test.db"
    cfg = _make_alembic_cfg(db_path)

    # 1. Upgrade from empty DB to head
    command.upgrade(cfg, "head")

    conn = sqlite3.connect(str(db_path))
    try:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"users", "provider_configs", "web_search_usage", "alembic_version"}.issubset(tables)

        indexes = conn.execute("PRAGMA index_list('provider_configs')").fetchall()
        idx_map = {row[1]: row[2] for row in indexes}
        assert idx_map.get("ix_provider_configs_user_provider") == 1  # unique
    finally:
        conn.close()

    # 2. Downgrade -1 -> non-unique, insert duplicate rows, upgrade head -> deduplicates keeping newest
    command.downgrade(cfg, "-1")
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "INSERT INTO users (id, email, display_name, password_hash, is_active, created_at) "
            "VALUES ('u1', 'u1@example.com', 'U1', 'hash', 1, '2026-01-01 00:00:00')"
        )
        conn.execute(
            "INSERT INTO provider_configs "
            "(id, user_id, provider, display_name, base_url, api_key_encrypted, masked_key, default_model, enabled, is_default, created_at) "
            "VALUES "
            "('old-id', 'u1', 'openai', 'Old', 'https://api.openai.com/v1', 'enc1', '•••1', 'gpt-4o-mini', 1, 0, '2026-01-01 00:00:00'),"
            "('new-id', 'u1', 'openai', 'New', 'https://api.openai.com/v1', 'enc2', '•••2', 'gpt-4o-mini', 1, 1, '2026-01-02 00:00:00')"
        )
        conn.commit()
    finally:
        conn.close()

    command.upgrade(cfg, "head")

    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute("SELECT id FROM provider_configs WHERE user_id='u1' AND provider='openai'").fetchall()
        assert [r[0] for r in rows] == ["new-id"]
    finally:
        conn.close()


def test_duplicate_provider_config_returns_409(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-test-secret-for-unique-provider")

    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "dup-prov@example.com", "password": "strongpassword1", "display_name": "Dup"},
        ).json()
        headers = {"Authorization": f"Bearer {reg['access_token']}"}

        first = client.post(
            "/api/v1/providers",
            json={"provider": "openai", "api_key": "sk-first-key-1111"},
            headers=headers,
        )
        assert first.status_code == 201

        second = client.post(
            "/api/v1/providers",
            json={"provider": "openai", "api_key": "sk-second-key-2222"},
            headers=headers,
        )
        assert second.status_code == 409
