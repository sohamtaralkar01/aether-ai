"""Release readiness tests for memory editing, resource quotas, and real quota reporting."""

from fastapi.testclient import TestClient
from app.config import settings
from app.main import app


def test_memory_crud_edit_and_cross_user_isolation(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-memory-edit-test-123")

    with TestClient(app) as client:
        alice = client.post(
            "/api/v1/auth/register",
            json={"email": "alice-mem@example.com", "password": "strongpassword1", "display_name": "Alice"},
        ).json()
        bob = client.post(
            "/api/v1/auth/register",
            json={"email": "bob-mem@example.com", "password": "strongpassword1", "display_name": "Bob"},
        ).json()
        ah = {"Authorization": f"Bearer {alice['access_token']}"}
        bh = {"Authorization": f"Bearer {bob['access_token']}"}

        created = client.post(
            "/api/v1/memory",
            json={"topic": "Stack", "content": "AETHER uses FastAPI and Next.js."},
            headers=ah,
        )
        assert created.status_code == 201
        note_id = created.json()["id"]

        # Bob cannot edit or delete Alice's memory note
        assert client.patch(
            f"/api/v1/memory/{note_id}",
            json={"topic": "Hacked", "content": "Overwrite attempt"},
            headers=bh,
        ).status_code == 404
        assert client.delete(f"/api/v1/memory/{note_id}", headers=bh).status_code == 404

        # Alice edits and persists
        updated = client.patch(
            f"/api/v1/memory/{note_id}",
            json={"topic": "Stack v2", "content": "AETHER uses FastAPI, LangGraph, and Next.js 15."},
            headers=ah,
        )
        assert updated.status_code == 200
        assert updated.json()["topic"] == "Stack v2"
        assert "LangGraph" in updated.json()["content"]

        # Verify persisted via GET
        listed = client.get("/api/v1/memory", headers=ah).json()
        assert len(listed) == 1
        assert listed[0]["topic"] == "Stack v2"

        # Delete cleanly
        assert client.delete(f"/api/v1/memory/{note_id}", headers=ah).status_code == 200
        assert client.get("/api/v1/memory", headers=ah).json() == []


def test_resource_quotas_enforced_and_reported(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-secret-for-quotas-test-123456")
    monkeypatch.setattr(settings, "quota_max_memory_notes_per_user", 2)
    monkeypatch.setattr(settings, "quota_max_custom_agents_per_user", 1)

    with TestClient(app) as client:
        user = client.post(
            "/api/v1/auth/register",
            json={"email": "quota-user@example.com", "password": "strongpassword1", "display_name": "Quota"},
        ).json()
        headers = {"Authorization": f"Bearer {user['access_token']}"}

        # Initial quota summary reflects real DB state
        q0 = client.get("/api/v1/quotas", headers=headers).json()
        assert q0["memory_notes"]["used"] == 0
        assert q0["memory_notes"]["limit"] == 2
        assert q0["custom_agents"]["used"] == 0
        assert q0["custom_agents"]["limit"] == 1
        assert q0["projects"]["used"] == 1  # auto-created default workspace

        # Memory quota: 2 allowed, 3rd returns 429
        assert client.post("/api/v1/memory", json={"topic": "T1", "content": "Note one"}, headers=headers).status_code == 201
        assert client.post("/api/v1/memory", json={"topic": "T2", "content": "Note two"}, headers=headers).status_code == 201
        assert client.post("/api/v1/memory", json={"topic": "T3", "content": "Note three"}, headers=headers).status_code == 429

        # Custom agent quota: 1 allowed, 2nd returns 429
        assert client.post(
            "/api/v1/agents/custom",
            json={"name": "Helper 1", "role": "Researcher", "system_prompt": "Be concise and accurate."},
            headers=headers,
        ).status_code == 201
        assert client.post(
            "/api/v1/agents/custom",
            json={"name": "Helper 2", "role": "Coder", "system_prompt": "Write clean code."},
            headers=headers,
        ).status_code == 429

        q1 = client.get("/api/v1/quotas", headers=headers).json()
        assert q1["memory_notes"]["used"] == 2
        assert q1["custom_agents"]["used"] == 1
