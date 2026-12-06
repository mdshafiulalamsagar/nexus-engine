from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError

from nexus.contracts.model_contract import ModelContract
from nexus.registry.model_registry import ModelRegistry


@pytest.fixture
def registry() -> ModelRegistry:
    return ModelRegistry()





async def test_create_and_get(registry: ModelRegistry):
    row = await registry.create(_contract(), Path("/tmp/x.onnx"))
    assert row.id.startswith("mdl_")
    assert row.name == "m1"
    assert row.status == "registered"

    got = await registry.get_by_id(row.id)
    assert got is not None
    assert got.name == "m1"

    by_name = await registry.get_by_name("m1")
    assert by_name is not None
    assert by_name.id == row.id


async def test_get_missing_returns_none(registry: ModelRegistry):
    assert await registry.get_by_id("mdl_nope") is None
    assert await registry.get_by_name("nope") is None


async def test_list_all(registry: ModelRegistry):
    await registry.create(_contract("a"), Path("/tmp/a.onnx"))
    await registry.create(_contract("b"), Path("/tmp/b.onnx"))
    rows = await registry.list_all()
    assert len(rows) == 2
    assert {r.name for r in rows} == {"a", "b"}


async def test_update_status(registry: ModelRegistry):
    row = await registry.create(_contract(), Path("/tmp/x.onnx"))
    await registry.update_status(row.id, "running")
    got = await registry.get_by_id(row.id)
    assert got.status == "running"
    assert got.loaded_at is not None

    await registry.update_status(row.id, "stopped")
    got = await registry.get_by_id(row.id)
    assert got.status == "stopped"
    assert got.loaded_at is None


async def test_delete(registry: ModelRegistry):
    row = await registry.create(_contract(), Path("/tmp/x.onnx"))
    assert await registry.delete(row.id)
    assert await registry.get_by_id(row.id) is None
    assert not await registry.delete(row.id)


async def test_duplicate_name_version_fails(registry: ModelRegistry):
    # Same name, SAME version -> IntegrityError (composite unique)
    await registry.create(_contract("dup"), Path("/tmp/a.onnx"))
    with pytest.raises(IntegrityError):
        await registry.create(_contract("dup"), Path("/tmp/b.onnx"))


async def test_same_name_different_version_ok(registry: ModelRegistry):
    # Same name, DIFFERENT version -> allowed (versioning)
    await registry.create(_contract("multi"), Path("/tmp/a.onnx"))
    v2 = await registry.create(_contract("multi", version="2.0.0"), Path("/tmp/b.onnx"))
    assert v2.is_default is False  # first one is default


def _contract(name: str = "m1", version: str = "1.0.0"):
    return ModelContract(name=name, version=version, runtime="onnx", artifact="/tmp/x.onnx")


async def test_to_contract_roundtrip(registry: ModelRegistry):
    original = _contract("roundtrip")
    row = await registry.create(original, Path("/tmp/x.onnx"))
    restored = registry.to_contract(row)
    assert restored.name == original.name
    assert restored.runtime == original.runtime