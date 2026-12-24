from unittest.mock import Mock

import pytest
from alembic.util import CommandError
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_endpoint_without_external_services():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "api-contract-copilot"}


def test_unimplemented_routes_are_not_reported_as_success():
    assert client.post("/analyses", json={}).status_code == 404


@pytest.mark.parametrize("failure", [None, CommandError("private"), OSError("private")])
def test_unavailable_migrations_keep_liveness_but_block_readiness(monkeypatch, failure):
    engine = Mock()
    monkeypatch.setattr("app.main.get_engine", lambda: engine)
    scripts = Mock()
    scripts.get_heads.return_value = []
    monkeypatch.setattr(
        "app.db.readiness.ScriptDirectory.from_config",
        Mock(return_value=scripts, side_effect=failure),
    )
    response = client.get("/api/ready")
    assert response.status_code == 503
    assert response.json() == {"detail": "Database is not ready"}
    assert client.get("/api/health").status_code == 200
    engine.connect.assert_not_called()
