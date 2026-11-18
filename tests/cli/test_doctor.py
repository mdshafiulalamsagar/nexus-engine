from typer.testing import CliRunner

from nexus.cli.main import app


def test_doctor_ok():
    result = CliRunner().invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "data dir writable" in result.output
    assert "database initialized" in result.output


def test_system_info():
    result = CliRunner().invoke(app, ["system-info"])
    assert result.exit_code == 0
    assert "nexus version" in result.output