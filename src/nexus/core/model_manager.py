"""Model Manager — load/unload/predict lifecycle for deployed models."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import numpy as np

from nexus.adapters.base import SessionHandle
from nexus.adapters.registry import AdapterRegistry
from nexus.common.errors import NexusError, NotFoundError, ValidationFailed
from nexus.registry.model_registry import ModelRegistry

logger = logging.getLogger(__name__)


class ModelNotRunning(NexusError):
    code = "model_not_running"
    http_status = 409


class ModelManager:
    def __init__(
        self, registry: ModelRegistry, adapters: AdapterRegistry
    ) -> None:
        self._registry = registry
        self._adapters = adapters
        self._active: dict[str, SessionHandle] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def _lock(self, model_id: str) -> asyncio.Lock:
        if model_id not in self._locks:
            self._locks[model_id] = asyncio.Lock()
        return self._locks[model_id]

    async def load(self, model_id: str) -> None:
        async with self._lock(model_id):
            if model_id in self._active:
                return
            row = await self._registry.get_by_id(model_id)
            if row is None:
                raise NotFoundError(f"model {model_id} not found")

            contract = self._registry.to_contract(row)
            adapter = self._adapters.get(contract.runtime)
            if adapter is None:
                raise ValidationFailed(
                    f"no adapter registered for runtime '{contract.runtime}'"
                )

            await self._registry.update_status(model_id, "loading")
            try:
                handle = await adapter.load(Path(row.artifact_path), contract)
            except Exception:
                await self._registry.update_status(model_id, "error")
                raise

            self._active[model_id] = handle
            await self._registry.update_status(model_id, "running")
            logger.info(
                "model.loaded",
                extra={"model_id": model_id, "runtime": contract.runtime},
            )

    async def unload(self, model_id: str) -> None:
        async with self._lock(model_id):
            handle = self._active.pop(model_id, None)
            if handle is None:
                return
            adapter = self._adapters.get(handle.runtime)
            if adapter is not None:
                await adapter.unload(handle)
            await self._registry.update_status(model_id, "stopped")
            logger.info("model.unloaded", extra={"model_id": model_id})

    async def reload(self, model_id: str) -> None:
        await self.unload(model_id)
        await self.load(model_id)

    async def predict(
        self, model_id: str, inputs: dict[str, np.ndarray]
    ) -> dict[str, np.ndarray]:
        handle = self._active.get(model_id)
        if handle is None:
            raise ModelNotRunning(f"model {model_id} is not running")
        adapter = self._adapters.get(handle.runtime)
        if adapter is None:
            raise ValidationFailed(f"no adapter for runtime '{handle.runtime}'")
        return await adapter.predict(handle, inputs)

    def is_loaded(self, model_id: str) -> bool:
        return model_id in self._active

    def loaded_info(self, model_id: str) -> dict[str, Any] | None:
        handle = self._active.get(model_id)
        if handle is None:
            return None
        return {
            "runtime": handle.runtime,
            "input_names": list(handle.input_names),
            "output_names": list(handle.output_names),
        }

    def list_active(self) -> list[str]:
        return list(self._active.keys())