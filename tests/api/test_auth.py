import pytest
from fastapi.testclient import TestClient

from nexus.api.app import create_app
from tests.conftest import TEST_ADMIN_KEY


@pytest.fixture
def anon_client():
    with TestClient(create_app()) as c:
        yield c


@pytest.fixture
def admin_client(anon_client):
    anon_client.headers["Authorization"] = f"Bearer {TEST_ADMIN_KEY}"
    return anon_client


def test_health_is_public(anon_client):
    assert anon_client.get("/api/v1/health").status_code == 200


def test_models_require_auth(anon_client):
    r = anon_client.get("/api/v1/models")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"


def test_bootstrap_key_works(admin_client):
    assert admin_client.get("/api/v1/models").status_code == 200


def test_invalid_key_rejected(anon_client):
    anon_client.headers["Authorization"] = "Bearer nxk_aaaaaaaaaaaaaaaa_" + "bb" * 32
    assert anon_client.get("/api/v1/models").status_code == 401


def test_malformed_key_rejected(anon_client):
    anon_client.headers["Authorization"] = "Bearer not-a-key"
    assert anon_client.get("/api/v1/models").status_code == 401


def test_create_list_revoke(admin_client):
    r = admin_client.post(
        "/api/v1/admin/keys",
        json={"name": "test-key", "scopes": ["models:read", "predict"]},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["plaintext_key"].startswith("nxk_")
    key_id = body["id"]

    r = admin_client.get("/api/v1/admin/keys")
    assert r.status_code == 200
    assert key_id in [k["id"] for k in r.json()]
    assert all("plaintext_key" not in k for k in r.json())

    r = admin_client.delete(f"/api/v1/admin/keys/{key_id}")
    assert r.status_code == 200

    new = TestClient(admin_client.app)
    new.headers["Authorization"] = f"Bearer {body['plaintext_key']}"
    assert new.get("/api/v1/models").status_code == 401


def test_invalid_scope(admin_client):
    r = admin_client.post(
        "/api/v1/admin/keys",
        json={"name": "bad", "scopes": ["superuser"]},
    )
    assert r.status_code == 422


def test_readonly_cannot_write(admin_client):
    r = admin_client.post(
        "/api/v1/admin/keys",
        json={"name": "readonly", "scopes": ["models:read"]},
    )
    plaintext = r.json()["plaintext_key"]

    ro = TestClient(admin_client.app)
    ro.headers["Authorization"] = f"Bearer {plaintext}"
    assert ro.get("/api/v1/models").status_code == 200

    r = ro.post(
        "/api/v1/models",
        json={"name": "nope", "artifact": "/tmp/x.onnx", "runtime": "onnx"},
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "forbidden"
