from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nexus.api.app import create_app
from tests.conftest import TEST_ADMIN_KEY

MNIST_PATH = Path.home() / "nexus-models" / "mnist.onnx"

pytestmark = pytest.mark.skipif(
    not MNIST_PATH.exists(), reason=f"MNIST not at {MNIST_PATH}"
)


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        c.headers["Authorization"] = f"Bearer {TEST_ADMIN_KEY}"
        yield c


def _register(client, name: str) -> str:
    r = client.post(
        "/api/v1/models",
        json={"name": name, "artifact": str(MNIST_PATH), "runtime": "onnx"},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_upload_multipart(client):
    with MNIST_PATH.open("rb") as f:
        r = client.post(
            "/api/v1/models/upload",
            files={"file": ("mnist.onnx", f, "application/octet-stream")},
            data={"name": "uploaded-model", "runtime": "onnx", "version": "2.0.0"},
        )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["name"] == "uploaded-model"
    assert body["version"] == "2.0.0"
    assert body["runtime"] == "onnx"


def test_upload_wrong_extension(client):
    r = client.post(
        "/api/v1/models/upload",
        files={"file": ("model.txt", b"not onnx", "text/plain")},
        data={"name": "bad", "runtime": "onnx"},
    )
    assert r.status_code == 422


def test_upload_empty_file(client):
    r = client.post(
        "/api/v1/models/upload",
        files={"file": ("model.onnx", b"", "application/octet-stream")},
        data={"name": "empty", "runtime": "onnx"},
    )
    assert r.status_code == 422


def test_acl_denies_unlisted_model(client):
    m1 = _register(client, "acl-a")
    m2 = _register(client, "acl-b")

    # Create restricted key
    r = client.post("/api/v1/admin/keys", json={
        "name": "restricted",
        "scopes": ["models:read"],
        "allowed_models": [m1],
    })
    assert r.status_code == 201
    key = r.json()["plaintext_key"]

    rc = TestClient(client.app)
    rc.headers["Authorization"] = f"Bearer {key}"

    # Can read m1
    assert rc.get(f"/api/v1/models/{m1}").status_code == 200
    # Cannot read m2
    r = rc.get(f"/api/v1/models/{m2}")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "forbidden"


def test_acl_list_filters(client):
    m1 = _register(client, "list-a")
    _register(client, "list-b")

    r = client.post("/api/v1/admin/keys", json={
        "name": "list-restricted",
        "scopes": ["models:read"],
        "allowed_models": [m1],
    })
    key = r.json()["plaintext_key"]

    rc = TestClient(client.app)
    rc.headers["Authorization"] = f"Bearer {key}"
    listed = rc.get("/api/v1/models").json()
    assert [m["id"] for m in listed] == [m1]


def test_key_info_includes_allowed_models(client):
    r = client.post("/api/v1/admin/keys", json={
        "name": "scoped",
        "scopes": ["predict"],
        "allowed_models": ["mdl_abc"],
    })
    assert r.status_code == 201
    key_id = r.json()["id"]

    listed = client.get("/api/v1/admin/keys").json()
    k = next(k for k in listed if k["id"] == key_id)
    assert k["allowed_models"] == ["mdl_abc"]


def test_admin_key_no_acl_restriction(client):
    """Bootstrap admin (allowed_models=None) can access all."""
    m = _register(client, "admin-any")
    assert client.get(f"/api/v1/models/{m}").status_code == 200
