"""Per-directory test setup for tests/core/ — creates DB tables.

Only tests in tests/core/ will run this fixture. Tests elsewhere
(like test_health, test_doctor) handle their own DB init via app
lifespan or asyncio.run().
"""

import pytest_asyncio


@pytest_asyncio.fixture(autouse=True)
async def _db_schema_core(isolated_env):
    from nexus.db.session import init_db
    await init_db()
