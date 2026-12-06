"""Smoke test: alembic upgrade creates the schema and stamps the version."""

import asyncio
from pathlib import Path

from sqlalchemy import text

from nexus.db.migrations import (
    _find_alembic_ini,
    current_sync,
    upgrade_sync,
)


def test_alembic_ini_found():
    ini = _find_alembic_ini()
    assert ini.exists()
    assert (ini.parent / "alembic" / "env.py").exists()
    assert (ini.parent / "alembic" / "versions" / "0001_initial.py").exists()


async def test_upgrade_creates_tables_and_version():
    """Run alembic upgrade on a clean DB (isolated_env gives us that)."""
    # init_db() in other fixtures may have already created tables.
    # Fresh DB, we go straight to alembic.
    from nexus.db.session import get_engine

    # Drop everything that might exist from create_all
    async with get_engine().begin() as conn:
        await conn.execute(text("DROP TABLE IF EXISTS api_keys"))
        await conn.execute(text("DROP TABLE IF EXISTS audit_logs"))
        await conn.execute(text("DROP TABLE IF EXISTS models"))
        await conn.execute(text("DROP TABLE IF EXISTS alembic_version"))

    # Run alembic upgrade
    await asyncio.to_thread(upgrade_sync, "head")

    # Verify tables + alembic_version
    async with get_engine().connect() as conn:
        v = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar()
        from alembic.script import ScriptDirectory
        from nexus.db.migrations import _alembic_config
        expected_head = ScriptDirectory.from_config(_alembic_config()).get_current_head()
        assert v == expected_head

        for table in ("models", "audit_logs", "api_keys"):
            await conn.execute(text(f"SELECT 1 FROM {table} LIMIT 1"))
