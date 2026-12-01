"""CLI model command tests."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from nexus.cli.main import app

MNIST_PATH = Path.home() / "nexus-models" / "mnist.onnx"

pytestmark = pytest.mark.skipif(
    not MNIST_PATH.exists(), reason=f"MNIST ONNX model not at {MNIST_PATH}"
)


def _extract_model_id(output: str) -> str:
    for line in output.splitlines():
        if line.startswith("Registered:"):
            return line.split(":", 1)[1].strip()
    raise AssertionError(f"no Registered line in output:\n{output}")


def test_register_and_list():
    runner = CliRunner()
    r = runner.invoke(
        app, ["model", "register", str(MNIST_PATH), "--name", "mnist-cli"]
    )
    assert r.exit_code == 0, r.output
    assert "Registered" in r.output

    r = runner.invoke(app, ["model", "list"])
    assert r.exit_code == 0
    assert "mnist-cli" in r.output


def test_inspect():
    runner = CliRunner()
    r = runner.invoke(
        app, ["model", "register", str(MNIST_PATH), "--name", "mnist-inspect"]
    )
    model_id = _extract_model_id(r.output)

    r = runner.invoke(app, ["model", "inspect", model_id])
    assert r.exit_code == 0
    assert "mnist-inspect" in r.output
    assert "Status" in r.output


def test_remove():
    runner = CliRunner()
    r = runner.invoke(
        app, ["model", "register", str(MNIST_PATH), "--name", "mnist-remove"]
    )
    model_id = _extract_model_id(r.output)

    r = runner.invoke(app, ["model", "remove", model_id])
    assert r.exit_code == 0
    assert "Removed" in r.output

    r = runner.invoke(app, ["model", "inspect", model_id])
    assert r.exit_code == 1


def test_register_missing_file():
    r = CliRunner().invoke(
        app, ["model", "register", "/tmp/does-not-exist.onnx", "--name", "x"]
    )
    assert r.exit_code == 1
    assert "not found" in r.output.lower()


def test_deploy_uses_http(monkeypatch):
    from nexus.cli import main as cli_main

    captured = {}

    def fake_post(url, timeout=None, headers=None):
        captured["url"] = url
        captured["headers"] = headers or {}

        class FakeResp:
            status_code = 200
            text = ""

        return FakeResp()

    monkeypatch.setattr(cli_main.httpx, "post", fake_post)

    r = CliRunner().invoke(app, ["deploy", "mdl_test123"])
    assert r.exit_code == 0, r.output
    assert "Deployed" in r.output
    assert captured["url"].endswith("/api/v1/models/mdl_test123/deploy")
    auth = captured["headers"].get("Authorization", "")
    assert auth.startswith("Bearer nxk_"), f"bad auth header: {auth!r}"


def test_deploy_server_unreachable(monkeypatch):
    from nexus.cli import main as cli_main
    import httpx

    def fake_post(url, timeout=None, headers=None):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(cli_main.httpx, "post", fake_post)

    r = CliRunner().invoke(app, ["deploy", "mdl_x"])
    assert r.exit_code == 1
    assert "Cannot reach server" in r.output
