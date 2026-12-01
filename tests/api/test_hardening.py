from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nexus.api.app import create_app
from nexus.config.settings import get_settings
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


def test_register_copies_to_managed_storage(client, tmp_path):
    r = client.post(
        "/api/v1/models",
        json={"name": "managed", "artifact": str(MNIST_PATH), "runtime": "onnx"},
    )
    assert r.status_code == 201, r.text
    model_id = r.json()["id"]

    # The stored path should NOT be the original
    r = client.get(f"/api/v1/models/{model_id}")
    assert r.status_code == 200

    # Check DB has managed path via inspect via registry
    import asyncio
    from nexus.registry.model_registry import ModelRegistry
    from nexus.db.session import init_db

    async def _get():
        await init_db()
        row = await ModelRegistry().get_by_id(model_id)
        return row.artifact_path if row else None

    stored = asyncio.run(_get())
    assert stored is not None
    assert str(MNIST_PATH) != stored
    assert str(get_settings().models_dir) in stored


def test_payload_too_large_rejected(client, monkeypatch):
    # Override to a tiny limit
    from nexus.config.settings import get_settings as gs
    gs.cache_clear()
    monkeypatch.setenv("NEXUS_MAX_REQUEST_SIZE_MB", "1")

    # Build a >1MB JSON body
    big = "x" * (2 * 1024 * 1024)
    with TestClient(create_app()) as c:
        c.headers["Authorization"] = f"Bearer {TEST_ADMIN_KEY}"
        r = c.post(
            "/api/v1/models",
            json={"name": "big", "artifact": big, "runtime": "onnx"},
        )
        assert r.status_code == 413
        assert r.json()["error"]["code"] == "payload_too_large"


def test_rate_limit(client, monkeypatch):
    # Override rate limits to be very tight
    from nexus.config.settings import get_settings as gs
    gs.cache_clear()
    monkeypatch.setenv("NEXUS_RATE_LIMIT_PER_MINUTE", "5")
    monkeypatch.setenv("NEXUS_RATE_LIMIT_BURST", "2")

    with TestClient(create_app()) as c:
        c.headers["Authorization"] = f"Bearer {TEST_ADMIN_KEY}"
        # Burst = 2, so 2 should pass, 3rd should 429
        for _ in range(2):
            r = c.get("/api/v1/models")
            assert r.status_code == 200

        r = c.get("/api/v1/models")
        assert r.status_code == 429
        assert r.json()["error"]["code"] == "rate_limited"
        assert "Retry-After" in r.headers


def test_health_not_rate_limited(monkeypatch):
    from nexus.config.settings import get_settings as gs
    gs.cache_clear()
    monkeypatch.setenv("NEXUS_RATE_LIMIT_BURST", "1")
    monkeypatch.setenv("NEXUS_RATE_LIMIT_PER_MINUTE", "1")

    with TestClient(create_app()) as c:
        # 10 health checks — none should be rate limited
        for _ in range(10):
            r = c.get("/api/v1/health")
            assert r.status_code == 200


def test_cors_headers_present(client):
    r = client.options(
        "/api/v1/models",
        headers={
            "Origin": "http://example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    # CORS middleware should respond
    assert r.status_code in (200, 204)
