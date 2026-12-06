"""Model management + inference endpoints (auth required)."""

from __future__ import annotations

import hashlib
import logging
import time
import uuid
from pathlib import Path
from typing import Any, Literal

import numpy as np
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import BaseModel, Field

from nexus.adapters.registry import AdapterRegistry
from nexus.api.deps import get_adapters, get_manager, get_registry
from sqlalchemy.exc import IntegrityError

from nexus.common.errors import Conflict, Forbidden, NotFoundError, ValidationFailed
from nexus.config.settings import get_settings
from nexus.contracts.model_contract import ModelContract
from nexus.core.model_manager import ModelManager
from nexus.registry.model_registry import ModelRegistry
from nexus.security.audit import audit
from nexus.security.deps import Principal, require_scope

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/models", tags=["models"])

_DTYPE_MAP = {
    "float32": np.float32, "float64": np.float64,
    "int64": np.int64, "int32": np.int32, "uint8": np.uint8,
}


class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    artifact: str = Field(min_length=1)
    runtime: Literal["onnx", "pytorch", "tensorflow"] = "onnx"
    version: str = "1.0.0"


class ModelSummary(BaseModel):
    id: str
    name: str
    version: str
    runtime: str
    status: str
    is_default: bool = False
    loaded_at: str | None = None
    created_at: str | None = None


class PredictRequest(BaseModel):
    inputs: dict[str, Any]


def _to_summary(row: Any) -> ModelSummary:
    return ModelSummary(
        id=row.id, name=row.name, version=row.version, runtime=row.runtime,
        status=row.status,
        is_default=bool(row.is_default) if hasattr(row, "is_default") else False,
        loaded_at=row.loaded_at.isoformat() if row.loaded_at else None,
        created_at=row.created_at.isoformat() if row.created_at else None,
    )


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _store_to_managed(name: str, ext: str, content: bytes) -> Path:
    """Hash-named copy into managed storage with path-escape protection."""
    s = get_settings()
    s.ensure_dirs()
    dest_dir = s.models_dir.resolve()
    content_hash = hashlib.sha256(content).hexdigest()[:16]
    dest = (dest_dir / f"{name}_{content_hash}.{ext}").resolve()
    if not str(dest).startswith(str(dest_dir)):
        raise ValidationFailed("resolved path escapes managed storage")
    if not dest.exists():
        dest.write_bytes(content)
    return dest


def _check_model_acl(principal: Principal, model_id: str) -> None:
    if not principal.can_access_model(model_id):
        raise Forbidden(f"access to model {model_id} denied")


# ── Register (path-based, copies into managed storage)
@router.post("", status_code=201, response_model=ModelSummary)
async def register_model(
    body: RegisterRequest,
    request: Request,
    registry: ModelRegistry = Depends(get_registry),
    principal: Principal = Depends(require_scope("models:write")),
):
    source = Path(body.artifact).expanduser().resolve()
    if not source.exists():
        raise ValidationFailed(f"artifact not found: {body.artifact}")
    if not source.is_file():
        raise ValidationFailed(f"artifact is not a file: {body.artifact}")
    ext = source.suffix.lower().lstrip(".")
    if ext != body.runtime:
        raise ValidationFailed(
            f"artifact extension '{ext}' does not match runtime '{body.runtime}'"
        )

    dest = _store_to_managed(body.name, ext, source.read_bytes())

    contract = ModelContract(
        name=body.name, version=body.version, runtime=body.runtime,
        artifact=str(dest),
    )
    try:
        row = await registry.create(contract, dest)
    except IntegrityError:
        raise Conflict(f"model '{body.name}' version '{body.version}' already exists")
    logger.info("model.registered", extra={"model_id": row.id, "model_name": row.name})
    await audit(actor=principal.key_id, action="model.register",
                target=row.id, result="ok", ip=_ip(request))
    return _to_summary(row)


# ── Upload (multipart file)
@router.post("/upload", status_code=201, response_model=ModelSummary)
async def upload_model(
    request: Request,
    file: UploadFile = File(...),
    name: str = Form(...),
    runtime: Literal["onnx", "pytorch", "tensorflow"] = Form("onnx"),
    version: str = Form("1.0.0"),
    registry: ModelRegistry = Depends(get_registry),
    principal: Principal = Depends(require_scope("models:write")),
):
    filename = file.filename or ""
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext != runtime:
        raise ValidationFailed(
            f"uploaded file extension '{ext}' doesn't match runtime '{runtime}'"
        )

    content = await file.read()
    if not content:
        raise ValidationFailed("uploaded file is empty")

    dest = _store_to_managed(name, ext, content)
    contract = ModelContract(
        name=name, version=version, runtime=runtime, artifact=str(dest),
    )
    try:
        row = await registry.create(contract, dest)
    except IntegrityError:
        raise Conflict(f"model '{name}' version '{version}' already exists")
    logger.info("model.uploaded", extra={"model_id": row.id, "model_name": row.name})
    await audit(actor=principal.key_id, action="model.upload",
                target=row.id, result="ok", ip=_ip(request))
    return _to_summary(row)


# ── List (filtered by ACL)
@router.get("", response_model=list[ModelSummary])
async def list_models(
    registry: ModelRegistry = Depends(get_registry),
    principal: Principal = Depends(require_scope("models:read")),
):
    rows = await registry.list_all()
    if principal.allowed_models is not None:
        rows = [r for r in rows if r.id in principal.allowed_models]
    return [_to_summary(r) for r in rows]


# ── Version-aware lookups (before /{model_id} for route precedence)
@router.get("/by-name/{name}", response_model=list[ModelSummary])
async def list_by_name(
    name: str,
    registry: ModelRegistry = Depends(get_registry),
    principal: Principal = Depends(require_scope("models:read")),
):
    """All versions for a given model name, newest first."""
    rows = await registry.list_versions(name)
    if principal.allowed_models is not None:
        rows = [r for r in rows if r.id in principal.allowed_models]
    return [_to_summary(r) for r in rows]


@router.get("/by-name/{name}/default", response_model=ModelSummary)
async def get_default_by_name(
    name: str,
    registry: ModelRegistry = Depends(get_registry),
    principal: Principal = Depends(require_scope("models:read")),
):
    """Return the default version for a name (the version used by name-based lookups)."""
    row = await registry.get_default_version(name)
    if row is None:
        raise NotFoundError(f"no model named '{name}'")
    _check_model_acl(principal, row.id)
    return _to_summary(row)


@router.post("/{model_id}/promote")
async def promote_model(
    model_id: str,
    request: Request,
    registry: ModelRegistry = Depends(get_registry),
    principal: Principal = Depends(require_scope("models:write")),
):
    """Promote this model version to be the default for its name."""
    row = await registry.get_by_id(model_id)
    if row is None:
        raise NotFoundError(f"model {model_id} not found")
    _check_model_acl(principal, model_id)
    ok = await registry.set_default(model_id)
    if not ok:
        raise NotFoundError(f"model {model_id} not found")
    await audit(actor=principal.key_id, action="model.promote",
                target=model_id, result="ok", ip=_ip(request))
    return {"promoted": True, "model_id": model_id, "is_default": True}


# ── Single-model lookups
@router.get("/{model_id}", response_model=ModelSummary)
async def get_model(
    model_id: str,
    registry: ModelRegistry = Depends(get_registry),
    principal: Principal = Depends(require_scope("models:read")),
):
    row = await registry.get_by_id(model_id)
    if row is None:
        raise NotFoundError(f"model {model_id} not found")
    _check_model_acl(principal, model_id)
    return _to_summary(row)


@router.post("/{model_id}/validate")
async def validate_model(
    model_id: str,
    registry: ModelRegistry = Depends(get_registry),
    adapters: AdapterRegistry = Depends(get_adapters),
    principal: Principal = Depends(require_scope("models:read")),
):
    row = await registry.get_by_id(model_id)
    if row is None:
        raise NotFoundError(f"model {model_id} not found")
    _check_model_acl(principal, model_id)
    contract = registry.to_contract(row)
    adapter = adapters.get(contract.runtime)
    if adapter is None:
        raise ValidationFailed(f"no adapter for runtime '{contract.runtime}'")
    report = await adapter.validate(Path(row.artifact_path), contract)
    return {
        "ok": report.ok, "format": report.detected_format,
        "inputs": report.detected_inputs, "outputs": report.detected_outputs,
        "warnings": report.warnings, "errors": report.errors,
    }


@router.post("/{model_id}/deploy")
async def deploy_model(
    model_id: str, request: Request,
    manager: ModelManager = Depends(get_manager),
    principal: Principal = Depends(require_scope("models:write")),
):
    _check_model_acl(principal, model_id)
    await manager.load(model_id)
    await audit(actor=principal.key_id, action="model.deploy",
                target=model_id, result="ok", ip=_ip(request))
    return {"status": "running", "model_id": model_id}


@router.post("/{model_id}/stop")
async def stop_model(
    model_id: str, request: Request,
    manager: ModelManager = Depends(get_manager),
    principal: Principal = Depends(require_scope("models:write")),
):
    _check_model_acl(principal, model_id)
    await manager.unload(model_id)
    await audit(actor=principal.key_id, action="model.stop",
                target=model_id, result="ok", ip=_ip(request))
    return {"status": "stopped", "model_id": model_id}


@router.post("/{model_id}/restart")
async def restart_model(
    model_id: str, request: Request,
    manager: ModelManager = Depends(get_manager),
    principal: Principal = Depends(require_scope("models:write")),
):
    _check_model_acl(principal, model_id)
    await manager.reload(model_id)
    await audit(actor=principal.key_id, action="model.restart",
                target=model_id, result="ok", ip=_ip(request))
    return {"status": "running", "model_id": model_id}


@router.post("/{model_id}/predict")
async def predict(
    model_id: str, body: PredictRequest, request: Request,
    registry: ModelRegistry = Depends(get_registry),
    manager: ModelManager = Depends(get_manager),
    principal: Principal = Depends(require_scope("predict")),
):
    row = await registry.get_by_id(model_id)
    if row is None:
        raise NotFoundError(f"model {model_id} not found")
    _check_model_acl(principal, model_id)
    contract = registry.to_contract(row)

    np_inputs: dict[str, np.ndarray] = {}
    for iname, data in body.inputs.items():
        spec = next((s for s in contract.inputs if s.name == iname), None)
        dtype_str = spec.dtype if spec else "float32"
        try:
            np_inputs[iname] = np.asarray(data, dtype=_DTYPE_MAP[dtype_str])
        except Exception as e:
            raise ValidationFailed(f"invalid input '{iname}': {e}") from e

    t0 = time.perf_counter()
    outputs = await manager.predict(model_id, np_inputs)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    await audit(actor=principal.key_id, action="model.predict",
                target=model_id, result="ok", ip=_ip(request))
    return {
        "request_id": f"req_{uuid.uuid4().hex[:16]}",
        "model_id": model_id, "status": "success",
        "output": {k: v.tolist() for k, v in outputs.items()},
        "metadata": {
            "inference_time_ms": round(elapsed_ms, 2),
            "model_version": row.version,
        },
    }


@router.delete("/{model_id}")
async def delete_model(
    model_id: str, request: Request,
    registry: ModelRegistry = Depends(get_registry),
    manager: ModelManager = Depends(get_manager),
    principal: Principal = Depends(require_scope("models:write")),
):
    row = await registry.get_by_id(model_id)
    if row is None:
        raise NotFoundError(f"model {model_id} not found")
    _check_model_acl(principal, model_id)
    await manager.unload(model_id)
    ok = await registry.delete(model_id)
    if not ok:
        raise NotFoundError(f"model {model_id} not found")
    await audit(actor=principal.key_id, action="model.delete",
                target=model_id, result="ok", ip=_ip(request))
    return {"deleted": True, "model_id": model_id}
