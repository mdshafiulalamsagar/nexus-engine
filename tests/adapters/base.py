"""Adapter interface — every runtime must implement this contract.

Adapters are the bridge between the engine and a specific ML runtime
(ONNX Runtime, PyTorch, TensorFlow, ...). They must be independent
and must not modify the core engine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import numpy as np

from nexus.contracts.model_contract import ModelContract


@dataclass
class ValidationReport:
    """Result of adapter.validate(). Explains what was detected and what's missing."""

    ok: bool
    detected_format: str
    detected_inputs: list[dict[str, Any]] = field(default_factory=list)
    detected_outputs: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass
class SessionHandle:
    """Opaque handle wrapping a loaded model session. Adapter-specific internals."""

    runtime: str
    session: Any
    contract: ModelContract
    input_names: list[str] = field(default_factory=list)
    output_names: list[str] = field(default_factory=list)


@dataclass
class AdapterHealth:
    healthy: bool
    detail: str = ""


@runtime_checkable
class RuntimeAdapter(Protocol):
    """Common contract every runtime adapter must satisfy."""

    name: str
    supported_formats: set[str]

    async def validate(self, artifact: Path, contract: ModelContract) -> ValidationReport: ...

    async def load(self, artifact: Path, contract: ModelContract) -> SessionHandle: ...

    async def predict(
        self,
        handle: SessionHandle,
        inputs: dict[str, np.ndarray],
    ) -> dict[str, np.ndarray]: ...

    async def unload(self, handle: SessionHandle) -> None: ...

    def health(self) -> AdapterHealth: ...