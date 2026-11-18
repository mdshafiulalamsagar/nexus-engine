"""ONNX Runtime adapter."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import numpy as np

from nexus.adapters.base import AdapterHealth, SessionHandle, ValidationReport
from nexus.common.errors import ValidationFailed
from nexus.contracts.model_contract import ModelContract, TensorSpec

logger = logging.getLogger(__name__)

_ONNX_TO_NP = {
    "tensor(float)": "float32",
    "tensor(double)": "float64",
    "tensor(int64)": "int64",
    "tensor(int32)": "int32",
    "tensor(uint8)": "uint8",
}

_NP_TO_ONNX_DTYPE = {
    "float32": np.float32,
    "float64": np.float64,
    "int64": np.int64,
    "int32": np.int32,
    "uint8": np.uint8,
}


class OnnxAdapter:
    name = "onnx"
    supported_formats = {"onnx"}

    def __init__(self, providers: list[str] | None = None) -> None:
        import onnxruntime as ort
        self._ort = ort
        self._providers = providers or ["CPUExecutionProvider"]

    async def validate(self, artifact: Path, contract: ModelContract) -> ValidationReport:
        warnings: list[str] = []
        errors: list[str] = []

        if not artifact.exists():
            errors.append(f"artifact not found: {artifact}")
            return ValidationReport(ok=False, detected_format="onnx", errors=errors)
        if artifact.suffix.lower() != ".onnx":
            errors.append(f"expected .onnx, got {artifact.suffix}")
            return ValidationReport(ok=False, detected_format="unknown", errors=errors)

        try:
            session = self._ort.InferenceSession(str(artifact), providers=self._providers)
        except Exception as e:
            errors.append(f"failed to load ONNX session: {e}")
            return ValidationReport(ok=False, detected_format="onnx", errors=errors)

        ins = [
            {"name": i.name, "shape": list(i.shape),
             "dtype": _ONNX_TO_NP.get(i.type, i.type)}
            for i in session.get_inputs()
        ]
        outs = [
            {"name": o.name, "shape": list(o.shape),
             "dtype": _ONNX_TO_NP.get(o.type, o.type)}
            for o in session.get_outputs()
        ]

        if contract.inputs and len(contract.inputs) != len(ins):
            warnings.append(
                f"contract declares {len(contract.inputs)} input(s), model has {len(ins)}"
            )
        if contract.outputs and len(contract.outputs) != len(outs):
            warnings.append(
                f"contract declares {len(contract.outputs)} output(s), model has {len(outs)}"
            )

        return ValidationReport(
            ok=True, detected_format="onnx",
            detected_inputs=ins, detected_outputs=outs,
            warnings=warnings, errors=errors,
        )

    async def load(self, artifact: Path, contract: ModelContract) -> SessionHandle:
        report = await self.validate(artifact, contract)
        if not report.ok:
            raise ValidationFailed(
                f"ONNX validation failed: {'; '.join(report.errors)}",
                details={"warnings": report.warnings},
            )
        session = self._ort.InferenceSession(str(artifact), providers=self._providers)
        return SessionHandle(
            runtime=self.name, session=session, contract=contract,
            input_names=[i.name for i in session.get_inputs()],
            output_names=[o.name for o in session.get_outputs()],
        )

    async def predict(
        self, handle: SessionHandle, inputs: dict[str, np.ndarray]
    ) -> dict[str, np.ndarray]:
        feed = self._build_feed(handle, inputs)
        outputs = await asyncio.to_thread(
            handle.session.run, handle.output_names, feed
        )
        return dict(zip(handle.output_names, outputs, strict=True))

    def _build_feed(
        self, handle: SessionHandle, inputs: dict[str, np.ndarray]
    ) -> dict[str, np.ndarray]:
        feed: dict[str, np.ndarray] = {}
        for spec, actual_name in self._pair_specs_to_names(
            handle.contract.inputs, handle.input_names
        ):
            provided_key = None
            if spec.name and spec.name in inputs:
                provided_key = spec.name
            elif actual_name in inputs:
                provided_key = actual_name
            elif not spec.required:
                continue
            else:
                raise ValidationFailed(
                    f"missing required input '{spec.name or actual_name}'"
                )
            feed[actual_name] = self._coerce(inputs[provided_key], spec)
        return feed

    @staticmethod
    def _pair_specs_to_names(
        specs: list[TensorSpec], names: list[str]
    ) -> list[tuple[TensorSpec, str]]:
        if not specs:
            return [(TensorSpec(), name) for name in names]
        if len(specs) != len(names):
            raise ValidationFailed(
                f"contract has {len(specs)} input(s), model expects {len(names)}"
            )
        return list(zip(specs, names, strict=True))

    @staticmethod
    def _coerce(arr: np.ndarray, spec: TensorSpec) -> np.ndarray:
        np_dtype = _NP_TO_ONNX_DTYPE[spec.dtype]
        if arr.dtype != np_dtype:
            try:
                arr = arr.astype(np_dtype)
            except Exception as e:
                raise ValidationFailed(
                    f"cannot convert input to dtype {spec.dtype}: {e}"
                ) from e
        if spec.shape is not None and arr.ndim == len(spec.shape):
            for expected, actual in zip(spec.shape, arr.shape, strict=True):
                if isinstance(expected, int) and expected >= 0 and expected != actual:
                    raise ValidationFailed(
                        f"shape mismatch: expected {spec.shape}, got {list(arr.shape)}"
                    )
        return arr

    async def unload(self, handle: SessionHandle) -> None:
        handle.session = None

    def health(self) -> AdapterHealth:
        try:
            providers = self._ort.get_available_providers()
            return AdapterHealth(healthy=True, detail=f"providers={providers}")
        except Exception as e:
            return AdapterHealth(healthy=False, detail=str(e))
