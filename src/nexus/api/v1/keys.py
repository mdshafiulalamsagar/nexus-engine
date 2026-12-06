"""API key management endpoints (admin scope required)."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from nexus.common.errors import NotFoundError, ValidationFailed
from nexus.config.settings import get_settings
from nexus.db.models.api_key import ApiKey
from nexus.db.session import session_scope
from nexus.security.audit import audit
from nexus.security.deps import Principal, require_scope
from nexus.security.keys import generate_api_key, hash_secret, split_api_key

router = APIRouter(prefix="/admin/keys", tags=["admin"])

_VALID_SCOPES = {"admin", "models:read", "models:write", "predict"}


class CreateKeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    scopes: list[str] = Field(default_factory=lambda: ["models:read", "predict"])
    allowed_models: list[str] | None = None  # None = all models


class KeyInfo(BaseModel):
    id: str
    name: str
    key_prefix: str
    scopes: list[str]
    allowed_models: list[str] | None = None
    created_at: str | None = None
    revoked_at: str | None = None


class CreateKeyResponse(KeyInfo):
    plaintext_key: str


def _to_info(row: ApiKey) -> KeyInfo:
    return KeyInfo(
        id=row.id,
        name=row.name,
        key_prefix=row.key_prefix,
        scopes=list(row.scopes_json or []),
        allowed_models=list(row.allowed_models_json) if row.allowed_models_json is not None else None,
        created_at=row.created_at.isoformat() if row.created_at else None,
        revoked_at=row.revoked_at.isoformat() if row.revoked_at else None,
    )


@router.post("", status_code=201, response_model=CreateKeyResponse)
async def create_key(
    body: CreateKeyRequest,
    principal: Principal = Depends(require_scope("admin")),
):
    bad = set(body.scopes) - _VALID_SCOPES
    if bad:
        raise ValidationFailed(f"invalid scopes: {sorted(bad)}")

    plaintext = generate_api_key()
    prefix, secret = split_api_key(plaintext)
    row = ApiKey(
        name=body.name,
        key_prefix=prefix,
        key_hash=hash_secret(secret, get_settings().secret_pepper),
        scopes_json=body.scopes,
        allowed_models_json=body.allowed_models,
    )
    async with session_scope() as s:
        s.add(row)
        await s.flush()
        await s.refresh(row)
        info = _to_info(row)

    await audit(
        actor=principal.key_id,
        action="key.create",
        target=info.id,
        result="ok",
    )
    return CreateKeyResponse(**info.model_dump(), plaintext_key=plaintext)


@router.get("", response_model=list[KeyInfo])
async def list_keys(principal: Principal = Depends(require_scope("admin"))):
    async with session_scope() as s:
        rows = (
            await s.execute(select(ApiKey).order_by(ApiKey.created_at))
        ).scalars().all()
    return [_to_info(r) for r in rows]


@router.delete("/{key_id}")
async def revoke_key(
    key_id: str,
    principal: Principal = Depends(require_scope("admin")),
):
    async with session_scope() as s:
        row = await s.get(ApiKey, key_id)
        if row is None:
            raise NotFoundError(f"key {key_id} not found")
        if row.revoked_at is None:
            row.revoked_at = datetime.now(timezone.utc)

    await audit(
        actor=principal.key_id,
        action="key.revoke",
        target=key_id,
        result="ok",
    )
    return {"revoked": True, "key_id": key_id}
