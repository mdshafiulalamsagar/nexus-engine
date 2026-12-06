"""Alembic integration helpers for the engine and CLI."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def _find_alembic_ini() -> Path:
    # alembic.ini lives at project root; walk up from src/nexus/db/
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "alembic.ini"
        if candidate.exists():
            return candidate
    raise FileNotFoundError("alembic.ini not found in any parent directory")


def _alembic_config():
    from alembic.config import Config
    cfg = Config(str(_find_alembic_ini()))
    cfg.set_main_option("script_location", str(_find_alembic_ini().parent / "alembic"))
    return cfg


def upgrade_sync(revision: str = "head") -> None:
    """Run `alembic upgrade <revision>` synchronously."""
    from alembic import command
    command.upgrade(_alembic_config(), revision)


def revision_sync(message: str) -> None:
    """Autogenerate a new migration."""
    from alembic import command
    command.revision(_alembic_config(), message=message, autogenerate=True)


def stamp_sync(revision: str = "head") -> None:
    """Mark DB as at <revision> without running migrations."""
    from alembic import command
    command.stamp(_alembic_config(), revision)


def current_sync() -> None:
    from alembic import command
    command.current(_alembic_config())


def history_sync() -> None:
    from alembic import command
    command.history(_alembic_config())


async def upgrade_async(revision: str = "head") -> None:
    await asyncio.to_thread(upgrade_sync, revision)


async def check_db_status() -> dict:
    """Compare DB's alembic version with head. Returns dict with status."""
    from sqlalchemy import text

    from nexus.db.session import get_engine

    result = {"alembic_version": None, "has_tables": False, "head": None}

    # Get head from migration files (fast, no DB needed)
    try:
        from alembic.script import ScriptDirectory
        script = ScriptDirectory.from_config(_alembic_config())
        result["head"] = script.get_current_head()
    except Exception:
        result["head"] = None

    # Check DB state
    try:
        engine = get_engine()
        async with engine.connect() as conn:
            try:
                v = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar()
                result["alembic_version"] = v
            except Exception:
                result["alembic_version"] = None

            try:
                await conn.execute(text("SELECT 1 FROM models LIMIT 1"))
                result["has_tables"] = True
            except Exception:
                result["has_tables"] = False
    except Exception:
        pass

    return result
