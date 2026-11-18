from pathlib import Path

import numpy as np
import pytest

from nexus.adapters.onnx_adapter import OnnxAdapter
from nexus.adapters.registry import AdapterRegistry
from nexus.common.errors import NotFoundError
from nexus.contracts.model_contract import ModelContract
from nexus.core.model_manager import ModelManager, ModelNotRunning
from nexus.registry.model_registry import ModelRegistry

MNIST_PATH = Path.home() / "nexus-models" / "mnist.onnx"

pytestmark = pytest.mark.skipif(
    not MNIST_PATH.exists(), reason=f"MNIST ONNX model not at {MNIST_PATH}"
)


@pytest.fixture
def adapters() -> AdapterRegistry:
    ar = AdapterRegistry()
    ar.register(OnnxAdapter())
    return ar


@pytest.fixture
def registry() -> ModelRegistry:
    return ModelRegistry()


@pytest.fixture
def manager(registry: ModelRegistry, adapters: AdapterRegistry) -> ModelManager:
    return ModelManager(registry, adapters)


@pytest.fixture
async def registered_model(registry: ModelRegistry) -> str:
    contract = ModelContract(
        name="mnist-test",
        runtime="onnx",
        artifact=str(MNIST_PATH),
    )
    row = await registry.create(contract, MNIST_PATH)
    return row.id


async def test_load_and_predict(manager, registry, registered_model):
    await manager.load(registered_model)
    assert manager.is_loaded(registered_model)

    row = await registry.get_by_id(registered_model)
    assert row.status == "running"
    assert row.loaded_at is not None

    info = manager.loaded_info(registered_model)
    assert info is not None
    assert info["runtime"] == "onnx"
    assert len(info["input_names"]) == 1

    x = np.random.rand(1, 1, 28, 28).astype(np.float32)
    out = await manager.predict(registered_model, {info["input_names"][0]: x})
    assert len(out) == 1


async def test_predict_when_not_loaded_raises(manager, registered_model):
    with pytest.raises(ModelNotRunning):
        await manager.predict(registered_model, {})


async def test_load_is_idempotent(manager, registered_model):
    await manager.load(registered_model)
    await manager.load(registered_model)
    assert manager.is_loaded(registered_model)


async def test_unload(manager, registry, registered_model):
    await manager.load(registered_model)
    await manager.unload(registered_model)
    assert not manager.is_loaded(registered_model)

    row = await registry.get_by_id(registered_model)
    assert row.status == "stopped"
    assert row.loaded_at is None


async def test_unload_when_not_loaded_is_noop(manager, registered_model):
    await manager.unload(registered_model)
    assert not manager.is_loaded(registered_model)


async def test_reload(manager, registered_model):
    await manager.load(registered_model)
    await manager.reload(registered_model)
    assert manager.is_loaded(registered_model)


async def test_load_missing_model_raises(manager):
    with pytest.raises(NotFoundError):
        await manager.load("mdl_does_not_exist")


async def test_list_active(manager, registered_model):
    assert manager.list_active() == []
    await manager.load(registered_model)
    assert manager.list_active() == [registered_model]
    await manager.unload(registered_model)
    assert manager.list_active() == []