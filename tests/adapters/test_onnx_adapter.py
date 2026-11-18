from pathlib import Path

import numpy as np
import pytest

from tests.adapters.onnx_adapter import OnnxAdapter
from nexus.contracts.model_contract import ModelContract, TensorSpec

MNIST_PATH = Path.home() / "nexus-models" / "mnist.onnx"

pytestmark = pytest.mark.skipif(
    not MNIST_PATH.exists(), reason=f"MNIST ONNX model not at {MNIST_PATH}"
)


def _make_contract(artifact: Path) -> ModelContract:
    return ModelContract(
        name="mnist-test",
        version="1.0.0",
        runtime="onnx",
        artifact=str(artifact),
    )


@pytest.fixture
def adapter() -> OnnxAdapter:
    return OnnxAdapter()


@pytest.fixture
def contract() -> ModelContract:
    return _make_contract(MNIST_PATH)


async def test_validate_ok(adapter: OnnxAdapter, contract: ModelContract):
    report = await adapter.validate(MNIST_PATH, contract)
    assert report.ok, report.errors
    assert report.detected_format == "onnx"
    assert len(report.detected_inputs) == 1
    assert len(report.detected_outputs) == 1
    # MNIST model expects [N,1,28,28] float32 and outputs [N,10] float32
    assert report.detected_inputs[0]["dtype"] == "float32"
    assert report.detected_outputs[0]["dtype"] == "float32"


async def test_validate_missing_file(adapter: OnnxAdapter, contract: ModelContract):
    report = await adapter.validate(Path("/tmp/does-not-exist.onnx"), contract)
    assert not report.ok
    assert any("not found" in e for e in report.errors)


async def test_load_and_predict(adapter: OnnxAdapter, contract: ModelContract):
    handle = await adapter.load(MNIST_PATH, contract)
    assert handle.runtime == "onnx"
    assert len(handle.input_names) == 1
    assert len(handle.output_names) == 1

    # Random 28x28 image, batch of 1
    x = np.random.rand(1, 1, 28, 28).astype(np.float32)
    out = await adapter.predict(handle, {handle.input_names[0]: x})
    assert handle.output_names[0] in out
    arr = out[handle.output_names[0]]
    assert arr.shape == (1, 10)  # 10 digit classes
    await adapter.unload(handle)


async def test_predict_dtype_coercion(adapter: OnnxAdapter, contract: ModelContract):
    handle = await adapter.load(MNIST_PATH, contract)
    # Send float64, adapter must coerce to float32
    x = np.random.rand(1, 1, 28, 28).astype(np.float64)
    out = await adapter.predict(handle, {handle.input_names[0]: x})
    assert out[handle.output_names[0]].dtype == np.float32
    await adapter.unload(handle)


async def test_contract_with_explicit_names(adapter: OnnxAdapter):
    # Give contract a fake name; adapter should still work because we also
    # accept the actual model name in the input dict
    contract = ModelContract(
        name="mnist-explicit",
        runtime="onnx",
        artifact=str(MNIST_PATH),
        inputs=[TensorSpec(name="my_image", dtype="float32", shape=[-1, 1, 28, 28])],
        outputs=[TensorSpec(name="logits", dtype="float32")],
    )
    handle = await adapter.load(MNIST_PATH, contract)
    # Provide input under contract's name
    x = np.random.rand(1, 1, 28, 28).astype(np.float32)
    out = await adapter.predict(handle, {"my_image": x})
    assert len(out) == 1
    await adapter.unload(handle)