from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import create_app


def test_health_endpoint_returns_ok() -> None:
    client = TestClient(create_app())
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "service" in body
    assert "environment" in body


def test_ready_endpoint_returns_200_when_database_reachable() -> None:
    client = TestClient(create_app())
    with patch("app.api.health.check_database_connection", return_value=(True, None)):
        response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok", "error_type": None}


def test_ready_endpoint_returns_503_when_database_unavailable() -> None:
    client = TestClient(create_app())
    with patch(
        "app.api.health.check_database_connection", return_value=(False, "OperationalError")
    ):
        response = client.get("/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["database"] == "unavailable"
    assert body["error_type"] == "OperationalError"
