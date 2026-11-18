"""Centralized error handlers — never leak stack traces to clients."""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from nexus.common.errors import NexusError

logger = logging.getLogger(__name__)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(NexusError)
    async def _nexus_error(request: Request, exc: NexusError) -> JSONResponse:
        logger.warning(
            "request.failed",
            extra={
                "code": exc.code,
                "status": exc.http_status,
                "path": request.url.path,
            },
        )
        return JSONResponse(
            status_code=exc.http_status,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("request.unhandled", extra={"path": request.url.path})
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "internal_error", "message": "internal server error"}},
        )
