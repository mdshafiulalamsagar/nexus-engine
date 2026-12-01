from fastapi import FastAPI

from nexus.api.errors import install_error_handlers
from nexus.api.v1 import health, keys, models
from nexus.core.engine import lifespan


def create_app() -> FastAPI:
    app = FastAPI(title="NEXUS Engine", version="0.1.0", lifespan=lifespan)
    install_error_handlers(app)
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(keys.router, prefix="/api/v1")
    app.include_router(models.router, prefix="/api/v1")
    return app


app = create_app()
