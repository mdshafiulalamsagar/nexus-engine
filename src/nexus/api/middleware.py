"""ASGI middlewares — request size limit and rate limiting."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class RequestSizeLimitMiddleware:
    """Reject requests whose Content-Length exceeds max_bytes.

    Also enforces a hard cap on streamed body size even if Content-Length
    is missing/lying (defense against chunked transfer DoS).
    """

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Check declared Content-Length first
        headers = dict(scope.get("headers", []))
        cl = headers.get(b"content-length")
        if cl is not None:
            try:
                if int(cl) > self.max_bytes:
                    await self._reject(scope, receive, send)
                    return
            except ValueError:
                pass

        # Enforce on streamed chunks too
        received = 0
        exceeded = False

        async def limited_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    exceeded = True
                    raise _BodyTooLarge
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _BodyTooLarge:
            if not exceeded:
                raise
            await self._reject(scope, receive, send)

    async def _reject(self, scope, receive, send) -> None:
        body = (
            b'{"error":{"code":"payload_too_large",'
            b'"message":"request body exceeds configured limit"}}'
        )
        await JSONResponse(
            status_code=413,
            content={"error": {
                "code": "payload_too_large",
                "message": "request body exceeds configured limit",
            }},
        )(scope, receive, send)


class _BodyTooLarge(Exception):
    pass


@dataclass
class _Bucket:
    tokens: float
    last_refill: float


@dataclass
class _RateLimiter:
    """Token-bucket per client key. Memory-only; resets on restart."""

    per_minute: int
    burst: int
    _buckets: dict[str, _Bucket] = field(default_factory=dict)
    _refill_rate: float = 0.0

    def __post_init__(self) -> None:
        self._refill_rate = self.per_minute / 60.0  # tokens per second

    def allow(self, key: str) -> tuple[bool, float]:
        now = time.monotonic()
        b = self._buckets.get(key)
        if b is None:
            b = _Bucket(tokens=float(self.burst), last_refill=now)
            self._buckets[key] = b

        # Refill
        elapsed = now - b.last_refill
        b.tokens = min(self.burst, b.tokens + elapsed * self._refill_rate)
        b.last_refill = now

        if b.tokens >= 1.0:
            b.tokens -= 1.0
            return True, 0.0

        # Time until next token
        wait = (1.0 - b.tokens) / self._refill_rate
        return False, wait


class RateLimitMiddleware:
    """Rate-limit by API key (or client IP if unauthenticated)."""

    def __init__(
        self,
        app: ASGIApp,
        per_minute: int,
        burst: int,
        excluded_paths: tuple[str, ...] = ("/api/v1/health", "/api/v1/ready"),
    ) -> None:
        self.app = app
        self._limiter = _RateLimiter(per_minute=per_minute, burst=burst)
        self._excluded = excluded_paths

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if any(path.startswith(p) for p in self._excluded):
            await self.app(scope, receive, send)
            return

        key = self._client_key(scope)
        allowed, wait = self._limiter.allow(key)
        if not allowed:
            await JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": "rate_limited",
                        "message": "too many requests, slow down",
                        "retry_after_s": round(wait, 1),
                    }
                },
                headers={"Retry-After": str(int(wait) + 1)},
            )(scope, receive, send)
            return

        await self.app(scope, receive, send)

    @staticmethod
    def _client_key(scope: Scope) -> str:
        headers = dict(scope.get("headers", []))
        auth = headers.get(b"authorization", b"")
        if auth.lower().startswith(b"bearer "):
            # Use first 24 chars of the token — enough entropy for bucketing
            return "k:" + auth[7:31].decode("latin1", "replace")
        client = scope.get("client")
        if client:
            return f"ip:{client[0]}"
        return "ip:unknown"
