from pathlib import Path

import pytest

TEST_ADMIN_KEY = "nxk_aabbccdd00112233_" + "aa" * 32


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NEXUS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("NEXUS_DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("NEXUS_BOOTSTRAP_ADMIN_KEY", TEST_ADMIN_KEY)
    monkeypatch.setenv("NEXUS_ADMIN_KEY", TEST_ADMIN_KEY)

    from nexus.config.settings import get_settings
    get_settings.cache_clear()

    from nexus.db import session
    session._engine = None
    session._session_factory = None

    from nexus.core import engine as engine_mod
    engine_mod._engine = None

    yield

    # Dispose engine to prevent "Event loop is closed" warnings
    import asyncio as _asyncio
    if session._engine is not None:
        try:
            _asyncio.run(session._engine.dispose())
        except Exception:
            pass

    get_settings.cache_clear()
    session._engine = None
    session._session_factory = None
    engine_mod._engine = None
