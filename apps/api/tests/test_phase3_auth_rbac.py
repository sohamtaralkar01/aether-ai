import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app import database
from app.config import settings
from app.main import app
from app.services.auth import create_password_reset_token


def test_refresh_rotation_and_logout_revocation(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-test-secret-for-phase-3-jwt")

    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "rotate@example.com", "password": "strongpassword1", "display_name": "Rotator"},
        )
        assert reg.status_code == 201
        assert "refresh_token" not in reg.json()
        refresh_1 = reg.cookies.get("aether_refresh")
        assert refresh_1

        # Rotate refresh token via HttpOnly cookie
        ref = client.post("/api/v1/auth/refresh")
        assert ref.status_code == 200
        assert "refresh_token" not in ref.json()
        refresh_2 = ref.cookies.get("aether_refresh")
        assert refresh_2 and refresh_2 != refresh_1

        # Logout revokes current refresh token cookie
        out = client.post("/api/v1/auth/logout")
        assert out.status_code == 200
        assert out.json()["session_revoked"] is True

        # Old and logged-out refresh tokens must both fail
        client.cookies.clear()
        client.cookies.set("aether_refresh", refresh_1)
        assert client.post("/api/v1/auth/refresh").status_code == 401
        client.cookies.clear()
        client.cookies.set("aether_refresh", refresh_2)
        assert client.post("/api/v1/auth/refresh").status_code == 401


@pytest.mark.anyio
async def test_password_reset_flow(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-test-secret-for-phase-3-jwt")

    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "reset@example.com", "password": "oldpassword1", "display_name": "Resetter"},
        )
        assert reg.status_code == 201

        async with database.SessionLocal() as session:
            user = await session.scalar(select(database.User).where(database.User.email == "reset@example.com"))
            token = await create_password_reset_token(session, user)
            await session.commit()

        # Confirm reset
        ok = client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": token, "new_password": "newpassword2"},
        )
        assert ok.status_code == 200

        # Old password fails, new password succeeds, token cannot be reused
        assert client.post("/api/v1/auth/login", json={"email": "reset@example.com", "password": "oldpassword1"}).status_code == 401
        assert client.post("/api/v1/auth/login", json={"email": "reset@example.com", "password": "newpassword2"}).status_code == 200
        assert client.post("/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": "anotherpassword3"}).status_code == 400


def test_workspace_rbac_and_audit_logs(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-test-secret-for-phase-3-jwt")

    with TestClient(app) as client:
        owner = client.post(
            "/api/v1/auth/register",
            json={"email": "owner@example.com", "password": "password123", "display_name": "Owner"},
        ).json()
        member = client.post(
            "/api/v1/auth/register",
            json={"email": "member@example.com", "password": "password123", "display_name": "Member"},
        ).json()
        owner_h = {"Authorization": f"Bearer {owner['access_token']}"}
        member_h = {"Authorization": f"Bearer {member['access_token']}"}

        # Owner gets default workspace automatically
        ws_list = client.get("/api/v1/workspaces", headers=owner_h)
        assert ws_list.status_code == 200
        ws_id = ws_list.json()[0]["id"]
        assert ws_list.json()[0]["role"] == "owner"

        # Outsider cannot view workspace members
        assert client.get(f"/api/v1/workspaces/{ws_id}/members", headers=member_h).status_code == 404

        # Owner adds member as viewer
        add = client.post(
            f"/api/v1/workspaces/{ws_id}/members",
            json={"email": "member@example.com", "role": "viewer"},
            headers=owner_h,
        )
        assert add.status_code == 201

        # Viewer can list members, CANNOT invite others or read audit logs (403)
        assert client.get(f"/api/v1/workspaces/{ws_id}/members", headers=member_h).status_code == 200
        assert (
            client.post(
                f"/api/v1/workspaces/{ws_id}/members",
                json={"email": "owner@example.com", "role": "member"},
                headers=member_h,
            ).status_code
            == 403
        )
        assert client.get(f"/api/v1/workspaces/{ws_id}/audit-logs", headers=member_h).status_code == 403

        # Owner can read audit logs
        logs = client.get(f"/api/v1/workspaces/{ws_id}/audit-logs", headers=owner_h)
        assert logs.status_code == 200
        assert any(l["action"] == "workspace.member_set" for l in logs.json())


def test_security_headers_and_prod_secret_check(monkeypatch):
    with TestClient(app) as client:
        res = client.get("/health")
        assert res.status_code == 200
        assert res.headers["x-content-type-options"] == "nosniff"
        assert res.headers["x-frame-options"] == "DENY"

    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "jwt_secret", "dev-only-change-me-in-production")
    monkeypatch.setattr(settings, "auth_required", True)
    with pytest.raises(RuntimeError):
        settings.validate_production_security()
