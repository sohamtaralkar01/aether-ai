from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from app.config import settings
from app.main import app


def test_agent_cancel_retry_approve_and_custom_agents(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-test-secret-for-phase-8-agents")

    with TestClient(app) as client:
        alice = client.post(
            "/api/v1/auth/register",
            json={"email": "alice-p8@example.com", "password": "password123", "display_name": "Alice"},
        ).json()
        bob = client.post(
            "/api/v1/auth/register",
            json={"email": "bob-p8@example.com", "password": "password123", "display_name": "Bob"},
        ).json()
        alice_h = {"Authorization": f"Bearer {alice['access_token']}"}
        bob_h = {"Authorization": f"Bearer {bob['access_token']}"}

        # Create a queued task with mocked runner
        with patch("app.routers.agents.run_agent_task", new=AsyncMock(return_value=None)):
            created = client.post(
                "/api/v1/agents/tasks",
                json={"goal": "Test cancel, retry, approve lifecycle", "max_iterations": 4},
                headers=alice_h,
            )
        assert created.status_code == 202
        task_id = created.json()["id"]

        # Bob cannot cancel, retry, or approve Alice's task
        assert client.post(f"/api/v1/agents/tasks/{task_id}/cancel", headers=bob_h).status_code == 404
        assert client.post(f"/api/v1/agents/tasks/{task_id}/retry", headers=bob_h).status_code == 404
        assert client.post(f"/api/v1/agents/tasks/{task_id}/approve", headers=bob_h).status_code == 404

        # Approve records human event while task is active
        approved = client.post(f"/api/v1/agents/tasks/{task_id}/approve", headers=alice_h)
        assert approved.status_code == 200
        events = client.get(f"/api/v1/agents/tasks/{task_id}/events", headers=alice_h).json()
        assert any(e["agent_name"] == "human" and e["event_type"] == "approval" for e in events)

        # Cancel Alice's task
        cancelled = client.post(f"/api/v1/agents/tasks/{task_id}/cancel", headers=alice_h)
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"

        # Approving a cancelled task is rejected
        assert client.post(f"/api/v1/agents/tasks/{task_id}/approve", headers=alice_h).status_code == 400

        # Retry creates a new task with same goal
        with patch("app.routers.agents.run_agent_task", new=AsyncMock(return_value=None)):
            retried = client.post(f"/api/v1/agents/tasks/{task_id}/retry", headers=alice_h)
        assert retried.status_code == 202
        assert retried.json()["id"] != task_id
        assert retried.json()["goal"] == "Test cancel, retry, approve lifecycle"

        # Custom agent CRUD + isolation
        ca = client.post(
            "/api/v1/agents/custom",
            json={
                "name": "Security Auditor",
                "role": "AppSec Reviewer",
                "system_prompt": "Review code strictly for OWASP Top 10 risks.",
                "model_override": "openai:gemini-2.5-flash",
            },
            headers=alice_h,
        )
        assert ca.status_code == 201
        ca_id = ca.json()["id"]
        assert client.get("/api/v1/agents/custom", headers=bob_h).json() == []
        assert client.delete(f"/api/v1/agents/custom/{ca_id}", headers=bob_h).status_code == 404
        assert client.delete(f"/api/v1/agents/custom/{ca_id}", headers=alice_h).status_code == 200
