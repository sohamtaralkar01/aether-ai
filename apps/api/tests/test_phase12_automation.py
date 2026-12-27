from fastapi.testclient import TestClient
from app.config import settings
from app.main import app


def test_workflows_approval_isolation_and_integrations(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "jwt_secret", "strong-test-secret-for-phase-12-auto")

    with TestClient(app) as client:
        alice = client.post(
            "/api/v1/auth/register",
            json={"email": "alice-wf@example.com", "password": "password123", "display_name": "Alice"},
        ).json()
        bob = client.post(
            "/api/v1/auth/register",
            json={"email": "bob-wf@example.com", "password": "password123", "display_name": "Bob"},
        ).json()
        alice_h = {"Authorization": f"Bearer {alice['access_token']}"}
        bob_h = {"Authorization": f"Bearer {bob['access_token']}"}

        # Create approval-gated workflow
        wf = client.post(
            "/api/v1/workflows",
            json={
                "name": "Weekly Research Brief",
                "description": "Gather docs and summarize findings.",
                "trigger_type": "manual",
                "steps": ["Search Knowledge Base", "Draft summary"],
                "requires_approval": True,
            },
            headers=alice_h,
        )
        assert wf.status_code == 201
        wf_id = wf.json()["id"]

        # Bob cannot view, run, or delete Alice's workflow
        assert client.get("/api/v1/workflows", headers=bob_h).json() == []
        assert client.post(f"/api/v1/workflows/{wf_id}/run", headers=bob_h).status_code == 404
        assert client.delete(f"/api/v1/workflows/{wf_id}", headers=bob_h).status_code == 404

        # Trigger starts in awaiting_approval
        run = client.post(f"/api/v1/workflows/{wf_id}/run", headers=alice_h)
        assert run.status_code == 201
        assert run.json()["status"] == "awaiting_approval"
        run_id = run.json()["id"]

        # Bob cannot approve Alice's run
        assert client.post(f"/api/v1/workflows/runs/{run_id}/approve", headers=bob_h).status_code == 404

        # Alice approves -> completed
        approved = client.post(f"/api/v1/workflows/runs/{run_id}/approve", headers=alice_h)
        assert approved.status_code == 200
        assert approved.json()["status"] == "completed"

        # Integrations registry lists real modules
        reg = client.get("/api/v1/integrations/registry", headers=alice_h)
        assert reg.status_code == 200
        assert len(reg.json()) >= 5

        # Delete workflow
        assert client.delete(f"/api/v1/workflows/{wf_id}", headers=alice_h).status_code == 200
