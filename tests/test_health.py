import pytest
from fastapi.testclient import TestClient

from nexus.api.app import create_app


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


def test_health(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["state"] == "ready"


def test_ready(client):
    r = client.get("/api/v1/ready")
    assert r.status_code == 200
    assert r.json() == {"ready": True, "db": True}