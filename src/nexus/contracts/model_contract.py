"""Model Contract — describes what a model expects and produces.

This is the source of truth for input/output shapes, dtypes, and names.
Adapters and API layers use this to validate and prepare tensors.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator


class TensorSpec(BaseModel):
    """Specification for a single tensor input or output."""

    name: str | None = Field(
        default=None,
        description="Tensor name. If None, adapter auto-detects.",
    )
    shape: list[int | str] | None = Field(
        default=None,
        description="Tensor shape. Use -1 or 'batch' for dynamic dims. None = any.",
    )
    dtype: Literal["float32", "float64", "int64", "int32", "uint8"] = "float32"
    required: bool = True

    @field_validator("shape")
    @classmethod
    def _check_shape(cls, v: list[int | str] | None) -> list[int | str] | None:
        if v is None:
            return v
        for dim in v:
            if isinstance(dim, int) and dim < -1:
                raise ValueError(f"Invalid shape dim: {dim} (use -1 for dynamic)")
        return v


class ModelContract(BaseModel):
    """Full contract for a deployable model."""

    contract_version: str = "1.0"
    name: str
    version: str = "1.0.0"
    runtime: Literal["onnx", "pytorch", "tensorflow"] = "onnx"
    artifact: str = Field(description="Path to model file (absolute or relative to contract)")

    inputs: list[TensorSpec] = Field(default_factory=list)
    outputs: list[TensorSpec] = Field(default_factory=list)

    # Free-form extras (metadata, labels, preprocessing later)
    extra: dict[str, Any] = Field(default_factory=dict)

    @field_validator("artifact")
    @classmethod
    def _non_empty_artifact(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("artifact path cannot be empty")
        return v

    def resolve_artifact(self, contract_dir: Path) -> Path:
        """Resolve artifact path relative to the contract file's directory."""
        p = Path(self.artifact)
        if p.is_absolute():
            return p
        return (contract_dir / p).resolve()

    @classmethod
    def from_yaml(cls, path: Path) -> "ModelContract":
        with path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if not isinstance(data, dict):
            raise ValueError(f"Contract YAML must be a mapping, got {type(data).__name__}")
        return cls.model_validate(data)