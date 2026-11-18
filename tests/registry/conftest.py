"""Per-directory test setup for tests/registry/ — creates DB tables."""

import pytest_asyncio


@pytest_asyncio.fixture(autouse=True)
async def _db_schema_registry(isolated_env):
    from nexus.db.session import init_db
    await init_db()
