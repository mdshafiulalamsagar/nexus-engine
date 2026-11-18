import logging
from contextlib import asynccontextmanager
from enum import Enum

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
        self._state = EngineState.READY
        logger.info("engine.ready")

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

    # Wire services onto app.state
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
        # Best-effort unload of all models on shutdown
        for mid in list(manager.list_active()):
            try:
                await manager.unload(mid)
            except Exception:
                logger.exception("unload_on_shutdown_failed", extra={"model_id": mid})
        await engine.stop()
