from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from nexus.api.errors import install_error_handlers
from nexus.api.middleware import RateLimitMiddleware, RequestSizeLimitMiddleware
from nexus.api.v1 import health, keys, models
from nexus.config.settings import get_settings
from nexus.core.engine import lifespan


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="NEXUS Engine", version="0.1.0", lifespan=lifespan)

    install_error_handlers(app)

    # CORS (outermost so it applies to 4xx/5xx too)
    if settings.cors_enabled:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    # Request size limit (before anything else reads body)
    app.add_middleware(
        RequestSizeLimitMiddleware,
        max_bytes=settings.max_request_size_mb * 1024 * 1024,
    )

    # Rate limit
    if settings.rate_limit_enabled:
        app.add_middleware(
            RateLimitMiddleware,
            per_minute=settings.rate_limit_per_minute,
            burst=settings.rate_limit_burst,
        )

    app.include_router(health.router, prefix="/api/v1")
    app.include_router(keys.router, prefix="/api/v1")
    app.include_router(models.router, prefix="/api/v1")
    return app


app = create_app()
