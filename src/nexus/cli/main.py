'PYEOF'
import asyncio
import os
import platform
import sys
from pathlib import Path

import httpx
import typer

from nexus import __version__
from nexus.config.settings import get_settings

app = typer.Typer(help="NEXUS Engine CLI", no_args_is_help=True)
model_app = typer.Typer(help="Model management", no_args_is_help=True)
app.add_typer(model_app, name="model")

db_app = typer.Typer(help="Database migrations", no_args_is_help=True)
app.add_typer(db_app, name="db")


# ── helpers ────────────────────────────────────────────

def _server_url() -> str:
    s = get_settings()
    return f"http://{s.host}:{s.port}"


def _admin_key() -> str | None:
    key = os.environ.get("NEXUS_ADMIN_KEY")
    if key:
        return key.strip()
    s = get_settings()
    key_file = s.data_dir / "admin.key"
    if key_file.exists():
        return key_file.read_text(encoding="utf-8").strip()
    return None


def _auth_headers() -> dict[str, str]:
    key = _admin_key()
    if key is None:
        typer.secho(
            "No admin key found. Set NEXUS_ADMIN_KEY or ensure "
            f"{get_settings().data_dir / 'admin.key'} exists.",
            fg=typer.colors.RED,
        )
        raise typer.Exit(1)
    return {"Authorization": f"Bearer {key}"}


def _run_async(coro):
    from nexus.db import session as _s
    _s._engine = None
    _s._session_factory = None
    try:
        return asyncio.run(coro)
    finally:
        _s._engine = None
        _s._session_factory = None


def _redact_dsn(dsn: str) -> str:
    if "://" in dsn and "@" in dsn:
        scheme, rest = dsn.split("://", 1)
        if "@" in rest:
            _, host = rest.split("@", 1)
            return f"{scheme}://***@{host}"
    return dsn


# ── top-level commands ─────────────────────────────────

@app.command()
def version() -> None:
    typer.echo(__version__)


@app.command("system-info")
def system_info() -> None:
    s = get_settings()
    typer.echo(f"nexus version : {__version__}")
    typer.echo(f"python        : {sys.version.split()[0]}")
    typer.echo(f"platform      : {platform.platform()}")
    typer.echo(f"arch          : {platform.machine()}")
    typer.echo(f"profile       : {s.profile}")
    typer.echo(f"environment   : {s.environment}")
    typer.echo(f"data dir      : {s.data_dir}")
    typer.echo(f"database url  : {_redact_dsn(s.resolved_database_url)}")


@app.command()
def doctor() -> None:
    ok = True
    s = get_settings()
    try:
        s.ensure_dirs()
        probe = s.data_dir / ".probe"
        probe.write_text("ok")
        probe.unlink()
        typer.secho("[OK] data dir writable", fg=typer.colors.GREEN)
    except Exception as e:
        typer.secho(f"[FAIL] data dir: {e}", fg=typer.colors.RED)
        ok = False

    try:
        from nexus.db.session import init_db
        asyncio.run(init_db())
        typer.secho("[OK] database initialized", fg=typer.colors.GREEN)
    except Exception as e:
        typer.secho(f"[FAIL] database: {e}", fg=typer.colors.RED)
        ok = False

    key_file = s.data_dir / "admin.key"
    if key_file.exists() or os.environ.get("NEXUS_ADMIN_KEY"):
        typer.secho("[OK] admin key available", fg=typer.colors.GREEN)
    else:
        typer.secho(
            "[--] admin key not found (will be created on first server start)",
            fg=typer.colors.YELLOW,
        )

    for mod, label in [
        ("onnxruntime", "ONNX Runtime"),
        ("torch", "PyTorch"),
        ("tensorflow", "TensorFlow"),
    ]:
        try:
            __import__(mod)
            typer.secho(f"[OK] {label} available", fg=typer.colors.GREEN)
        except ImportError:
            typer.secho(f"[--] {label} not installed (optional)", fg=typer.colors.YELLOW)

    if not ok:
        raise typer.Exit(code=1)


# ── nexus model ... ────────────────────────────────────

@model_app.command("register")
def model_register(
    artifact: str = typer.Argument(...),
    name: str = typer.Option(..., "--name", "-n"),
    runtime: str = typer.Option("onnx", "--runtime", "-r"),
    version: str = typer.Option("1.0.0", "--version", "-v"),
) -> None:
    p = Path(artifact).expanduser().resolve()
    if not p.exists():
        typer.secho(f"Artifact not found: {p}", fg=typer.colors.RED)
        raise typer.Exit(1)
    if not p.is_file():
        typer.secho(f"Not a file: {p}", fg=typer.colors.RED)
        raise typer.Exit(1)

    async def _do():
        from nexus.contracts.model_contract import ModelContract
        from nexus.db.session import init_db
        from nexus.registry.model_registry import ModelRegistry
        await init_db()
        contract = ModelContract(
            name=name, version=version, runtime=runtime, artifact=str(p),
        )
        return await ModelRegistry().create(contract, p)

    try:
        row = _run_async(_do())
    except Exception as e:
        typer.secho(f"Register failed: {e}", fg=typer.colors.RED)
        raise typer.Exit(1)

    typer.secho(f"Registered: {row.id}", fg=typer.colors.GREEN)
    typer.echo(f"  name    : {row.name}")
    typer.echo(f"  version : {row.version}")
    typer.echo(f"  runtime : {row.runtime}")


@model_app.command("list")
def model_list() -> None:
    async def _do():
        from nexus.db.session import init_db
        from nexus.registry.model_registry import ModelRegistry
        await init_db()
        return await ModelRegistry().list_all()

    rows = _run_async(_do())
    if not rows:
        typer.echo("No models registered.")
        return
    typer.echo(f"{'ID':<24} {'NAME':<24} {'VERSION':<10} {'RUNTIME':<8} {'STATUS':<12}")
    for r in rows:
        typer.echo(f"{r.id:<24} {r.name:<24} {r.version:<10} {r.runtime:<8} {r.status:<12}")


@model_app.command("inspect")
def model_inspect(model_id: str = typer.Argument(...)) -> None:
    async def _do():
        from nexus.db.session import init_db
        from nexus.registry.model_registry import ModelRegistry
        await init_db()
        return await ModelRegistry().get_by_id(model_id)

    row = _run_async(_do())
    if row is None:
        typer.secho(f"Model not found: {model_id}", fg=typer.colors.RED)
        raise typer.Exit(1)
    typer.echo(f"ID        : {row.id}")
    typer.echo(f"Name      : {row.name}")
    typer.echo(f"Version   : {row.version}")
    typer.echo(f"Runtime   : {row.runtime}")
    typer.echo(f"Status    : {row.status}")
    typer.echo(f"Artifact  : {row.artifact_path}")
    typer.echo(f"Created   : {row.created_at}")
    typer.echo(f"Loaded at : {row.loaded_at}")


@model_app.command("remove")
def model_remove(model_id: str = typer.Argument(...)) -> None:
    async def _do():
        from nexus.db.session import init_db
        from nexus.registry.model_registry import ModelRegistry
        await init_db()
        return await ModelRegistry().delete(model_id)

    ok = _run_async(_do())
    if not ok:
        typer.secho(f"Model not found: {model_id}", fg=typer.colors.RED)
        raise typer.Exit(1)
    typer.secho(f"Removed: {model_id}", fg=typer.colors.GREEN)


@model_app.command("stop")
def model_stop(model_id: str = typer.Argument(...)) -> None:
    _server_call(model_id, "stop")


@model_app.command("restart")
def model_restart(model_id: str = typer.Argument(...)) -> None:
    _server_call(model_id, "restart")


@model_app.command("versions")
def model_versions(name: str = typer.Argument(...)) -> None:
    """List all versions of a model name (newest first)."""
    async def _do():
        from nexus.db.session import init_db
        from nexus.registry.model_registry import ModelRegistry
        await init_db()
        return await ModelRegistry().list_versions(name)

    rows = _run_async(_do())
    if not rows:
        typer.echo(f"No versions found for '{name}'.")
        return
    typer.echo(f"{'ID':<24} {'VERSION':<10} {'STATUS':<12} {'DEFAULT':<8}")
    for r in rows:
        marker = "yes" if r.is_default else ""
        typer.echo(f"{r.id:<24} {r.version:<10} {r.status:<12} {marker:<8}")


@model_app.command("promote")
def model_promote(model_id: str = typer.Argument(...)) -> None:
    """Set this model version as the default for its name (HTTP)."""
    url = f"{_server_url()}/api/v1/models/{model_id}/promote"
    try:
        resp = httpx.post(url, headers=_auth_headers(), timeout=30.0)
    except httpx.RequestError as e:
        typer.secho(f"Cannot reach server at {_server_url()}: {e}", fg=typer.colors.RED)
        raise typer.Exit(1)
    if resp.status_code == 200:
        typer.secho(f"Promoted to default: {model_id}", fg=typer.colors.GREEN)
    else:
        typer.secho(f"Promote failed ({resp.status_code}): {resp.text}", fg=typer.colors.RED)
        raise typer.Exit(1)


# ── nexus deploy ───────────────────────────────────────

@app.command()
def deploy(model_id: str = typer.Argument(...)) -> None:
    url = f"{_server_url()}/api/v1/models/{model_id}/deploy"
    try:
        resp = httpx.post(url, headers=_auth_headers(), timeout=30.0)
    except httpx.RequestError as e:
        typer.secho(f"Cannot reach server at {_server_url()}: {e}", fg=typer.colors.RED)
        typer.echo("Start the server first: uvicorn nexus.api.app:app")
        raise typer.Exit(1)
    if resp.status_code == 200:
        typer.secho(f"Deployed: {model_id}", fg=typer.colors.GREEN)
        typer.echo(f"Endpoint: {_server_url()}/api/v1/models/{model_id}/predict")
    else:
        typer.secho(f"Deploy failed ({resp.status_code}): {resp.text}", fg=typer.colors.RED)
        raise typer.Exit(1)


def _server_call(model_id: str, action: str) -> None:
    url = f"{_server_url()}/api/v1/models/{model_id}/{action}"
    try:
        resp = httpx.post(url, headers=_auth_headers(), timeout=30.0)
    except httpx.RequestError as e:
        typer.secho(f"Cannot reach server at {_server_url()}: {e}", fg=typer.colors.RED)
        raise typer.Exit(1)
    if resp.status_code == 200:
        typer.secho(f"{action.capitalize()}ed: {model_id}", fg=typer.colors.GREEN)
    else:
        typer.secho(f"{action} failed ({resp.status_code}): {resp.text}", fg=typer.colors.RED)
        raise typer.Exit(1)

# ── nexus db ... ───────────────────────────────────────

@db_app.command("upgrade")
def db_upgrade(
    revision: str = typer.Argument("head", help="Target revision"),
) -> None:
    """Apply pending migrations up to <revision> (default: head)."""
    from nexus.db.migrations import upgrade_sync
    try:
        upgrade_sync(revision)
        typer.secho(f"DB upgraded to {revision}", fg=typer.colors.GREEN)
    except Exception as e:
        typer.secho(f"Upgrade failed: {e}", fg=typer.colors.RED)
        raise typer.Exit(1)


@db_app.command("revision")
def db_revision(
    message: str = typer.Option(..., "--message", "-m"),
) -> None:
    """Autogenerate a new migration from current model definitions."""
    from nexus.db.migrations import revision_sync
    try:
        revision_sync(message)
        typer.secho("Migration created — inspect alembic/versions/", fg=typer.colors.GREEN)
    except Exception as e:
        typer.secho(f"Revision failed: {e}", fg=typer.colors.RED)
        raise typer.Exit(1)


@db_app.command("stamp")
def db_stamp(
    revision: str = typer.Argument("head"),
) -> None:
    """Mark DB as at <revision> without running migrations (for existing DBs)."""
    from nexus.db.migrations import stamp_sync
    try:
        stamp_sync(revision)
        typer.secho(f"DB stamped at {revision}", fg=typer.colors.GREEN)
    except Exception as e:
        typer.secho(f"Stamp failed: {e}", fg=typer.colors.RED)
        raise typer.Exit(1)


@db_app.command("current")
def db_current() -> None:
    """Show current DB revision."""
    from nexus.db.migrations import current_sync
    current_sync()


@db_app.command("history")
def db_history() -> None:
    """Show migration history."""
    from nexus.db.migrations import history_sync
    history_sync()
