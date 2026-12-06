from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy import select

from nexus.common.errors import Forbidden, Unauthorized
from nexus.config.settings import get_settings
from nexus.db.models.api_key import ApiKey
from nexus.db.session import session_scope
from nexus.security.audit import audit
from nexus.security.keys import split_api_key, verify_key


@dataclass(frozen=True)
class Principal:
    key_id: str
    key_name: str
    scopes: frozenset[str]
    allowed_models: frozenset[str] | None = None  # None = all models

    def has_scope(self, scope: str) -> bool:
        return "admin" in self.scopes or scope in self.scopes

    def can_access_model(self, model_id: str) -> bool:
        if self.allowed_models is None:
            return True
        return model_id in self.allowed_models


async def get_principal(request: Request) -> Principal:
    header = request.headers.get("authorization", "")
    client_ip = request.client.host if request.client else None

    if not header.lower().startswith("bearer "):
        await audit(actor=None, action="auth.attempt", target=request.url.path,
                    result="missing_token", ip=client_ip)
        raise Unauthorized("missing bearer token")

    token = header[7:].strip()
    try:
        prefix, _ = split_api_key(token)
    except ValueError:
        await audit(actor=None, action="auth.attempt", target=request.url.path,
                    result="malformed_token", ip=client_ip)
        raise Unauthorized("malformed api key")

    async with session_scope() as s:
        row = (await s.execute(
            select(ApiKey).where(ApiKey.key_prefix == prefix)
        )).scalar_one_or_none()

    if row is None or row.revoked_at is not None:
        await audit(actor=None, action="auth.attempt", target=request.url.path,
                    result="unknown_or_revoked", ip=client_ip)
        raise Unauthorized("invalid or revoked api key")

    if not verify_key(token, row.key_hash, get_settings().secret_pepper):
        await audit(actor=None, action="auth.attempt", target=request.url.path,
                    result="bad_secret", ip=client_ip)
        raise Unauthorized("invalid or revoked api key")

    allowed = None
    if row.allowed_models_json is not None:
        allowed = frozenset(row.allowed_models_json)

    return Principal(
        key_id=row.id, key_name=row.name,
        scopes=frozenset(row.scopes_json or []),
        allowed_models=allowed,
    )


def require_scope(scope: str):
    async def _check(principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.has_scope(scope):
            raise Forbidden(f"missing required scope '{scope}'")
        return principal
    return _check
