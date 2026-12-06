import logging
import sys
from contextlib import asynccontextmanager
from enum import Enum

from sqlalchemy import select

from nexus.common.logging import configure_logging
from nexus.config.settings import get_settings
from nexus.db.session import init_db

logger = logging.getLogger(__name__)


class EngineState(str, Enum):
    INIT = "init"
    STARTING = "starting"
    READY = "ready"
    STOPPING = "stopping"
    STOPPED = "stopped"


class NexusEngine:
    def __init__(self) -> None:
        self._state = EngineState.INIT
        self._settings = get_settings()

    @property
    def state(self) -> EngineState:
        return self._state

    async def start(self) -> None:
        self._state = EngineState.STARTING
        configure_logging(self._settings.log_level)
        self._settings.ensure_dirs()
        logger.info("engine.starting", extra={"profile": self._settings.profile})
        await init_db()
        await self._check_schema_status()
        await self._bootstrap_admin_key()
        self._state = EngineState.READY
        logger.info("engine.ready")

    async def _check_schema_status(self) -> None:
        """Warn if DB is out of sync with alembic migrations. Best-effort."""
        try:
            from nexus.db.migrations import check_db_status
            status = await check_db_status()
        except Exception:
            logger.debug("schema_status_check_failed")
            return

        head = status.get("head")
        current = status.get("alembic_version")
        has_tables = status.get("has_tables")

        if current is None and has_tables:
            logger.warning(
                "schema.not_stamped",
                extra={"head": head, "hint": "run 'nexus db stamp head'"},
            )
        elif current is None and not has_tables:
            # Fresh DB — no warning; create_all just made tables
            pass
        elif head and current != head:
            logger.warning(
                "schema.out_of_date",
                extra={"current": current, "head": head, "hint": "run 'nexus db upgrade'"},
            )

    async def _bootstrap_admin_key(self) -> None:
        from nexus.db.models.api_key import ApiKey
        from nexus.db.session import session_scope
        from nexus.security.keys import generate_api_key, hash_secret, split_api_key

        async with session_scope() as s:
            existing = (
                await s.execute(select(ApiKey).limit(1))
            ).scalar_one_or_none()
            if existing is not None:
                return

        plaintext = self._settings.bootstrap_admin_key
        source = "env"
        key_file = self._settings.data_dir / "admin.key"

        if not plaintext:
            plaintext = generate_api_key()
            key_file.write_text(plaintext + "\n", encoding="utf-8")
            key_file.chmod(0o600)
            source = "file"

        prefix, secret = split_api_key(plaintext)
        async with session_scope() as s:
            s.add(
                ApiKey(
                    name="bootstrap-admin",
                    key_prefix=prefix,
                    key_hash=hash_secret(secret, self._settings.secret_pepper),
                    scopes_json=["admin"],
                )
            )

        logger.warning("security.bootstrap_admin_created", extra={"source": source})
        if source == "file":
            print(
                "\n" + "=" * 60 + "\n"
                "NEXUS bootstrap admin key created!\n"
                f"Saved to: {key_file}\n"
                "Store this securely. It cannot be recovered.\n"
                + "=" * 60 + "\n",
                file=sys.stderr,
            )

    async def stop(self) -> None:
        self._state = EngineState.STOPPING
        logger.info("engine.stopping")
        from nexus.db.session import get_engine
        await get_engine().dispose()
        self._state = EngineState.STOPPED
        logger.info("engine.stopped")


_engine: NexusEngine | None = None


def get_engine_instance() -> NexusEngine:
    global _engine
    if _engine is None:
        _engine = NexusEngine()
    return _engine


@asynccontextmanager
async def lifespan(app):
    engine = get_engine_instance()
    await engine.start()

    from nexus.adapters.registry import build_default_registry
    from nexus.core.model_manager import ModelManager
    from nexus.registry.model_registry import ModelRegistry

    adapters = build_default_registry()
    registry = ModelRegistry()
    manager = ModelManager(registry, adapters)
    app.state.adapters = adapters
    app.state.registry = registry
    app.state.manager = manager
    logger.info(
        "engine.services_ready",
        extra={"formats": adapters.list_formats()},
    )

    try:
        yield
    finally:
        for mid in list(manager.list_active()):
            try:
                await manager.unload(mid)
            except Exception:
                logger.exception("unload_on_shutdown_failed", extra={"model_id": mid})
        await engine.stop()
