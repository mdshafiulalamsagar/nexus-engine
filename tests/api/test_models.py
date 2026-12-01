from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from nexus.api.app import create_app

MNIST_PATH = Path.home() / "nexus-models" / "mnist.onnx"

pytestmark = pytest.mark.skipif(
    not MNIST_PATH.exists(), reason=f"MNIST ONNX model not at {MNIST_PATH}"
)


@pytest.fixture
def client():
    from tests.conftest import TEST_ADMIN_KEY
    with TestClient(create_app()) as c:
        c.headers["Authorization"] = f"Bearer {TEST_ADMIN_KEY}"
        yield c


@pytest.fixture
def registered(client) -> str:
    r = client.post(
        "/api/v1/models",
        json={"name": "mnist-test", "artifact": str(MNIST_PATH), "runtime": "onnx"},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_register_and_list(client):
    r = client.post(
        "/api/v1/models",
        json={"name": "m1", "artifact": str(MNIST_PATH), "runtime": "onnx"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "m1"
    assert body["status"] == "registered"
    assert body["id"].startswith("mdl_")

    r = client.get("/api/v1/models")
    assert r.status_code == 200
    assert len(r.json()) == 1


def test_register_missing_artifact(client):
    r = client.post(
        "/api/v1/models",
        json={"name": "x", "artifact": "/tmp/does-not-exist.onnx", "runtime": "onnx"},
    )
    assert r.status_code == 422
    body = r.json()
    assert body["error"]["code"] == "validation_failed"


def test_register_wrong_extension(client):
    # .txt file but runtime=onnx
    tmp = Path("/tmp/fake.txt")
    tmp.write_text("nope")
    r = client.post(
        "/api/v1/models",
        json={"name": "x", "artifact": str(tmp), "runtime": "onnx"},
    )
    assert r.status_code == 422


def test_get_model(client, registered):
    r = client.get(f"/api/v1/models/{registered}")
    assert r.status_code == 200
    assert r.json()["id"] == registered


def test_get_missing(client):
    r = client.get("/api/v1/models/mdl_nope")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_validate(client, registered):
    r = client.post(f"/api/v1/models/{registered}/validate")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["format"] == "onnx"
    assert len(body["inputs"]) == 1
    assert len(body["outputs"]) == 1


def test_deploy_predict_stop(client, registered):
    # Deploy
    r = client.post(f"/api/v1/models/{registered}/deploy")
    assert r.status_code == 200
    assert r.json()["status"] == "running"

    # Get input name from validate
    r = client.post(f"/api/v1/models/{registered}/validate")
    input_name = r.json()["inputs"][0]["name"]

    # Predict
    x = np.random.rand(1, 1, 28, 28).astype(np.float32).tolist()
    r = client.post(
        f"/api/v1/models/{registered}/predict", json={"inputs": {input_name: x}}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "success"
    assert body["model_id"] == registered
    assert body["request_id"].startswith("req_")
    assert body["metadata"]["model_version"] == "1.0.0"
    assert body["metadata"]["inference_time_ms"] > 0

    out = next(iter(body["output"].values()))
    assert len(out) == 1
    assert len(out[0]) == 10

    # Stop
    r = client.post(f"/api/v1/models/{registered}/stop")
    assert r.status_code == 200


def test_predict_when_not_deployed(client, registered):
    r = client.post(f"/api/v1/models/{registered}/validate")
    input_name = r.json()["inputs"][0]["name"]
    x = np.random.rand(1, 1, 28, 28).astype(np.float32).tolist()
    r = client.post(
        f"/api/v1/models/{registered}/predict", json={"inputs": {input_name: x}}
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "model_not_running"


def test_restart(client, registered):
    client.post(f"/api/v1/models/{registered}/deploy")
    r = client.post(f"/api/v1/models/{registered}/restart")
    assert r.status_code == 200
    assert r.json()["status"] == "running"


def test_delete(client, registered):
    r = client.delete(f"/api/v1/models/{registered}")
    assert r.status_code == 200
    assert r.json()["deleted"] is True

    r = client.get(f"/api/v1/models/{registered}")
    assert r.status_code == 404
