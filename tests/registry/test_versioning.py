import pytest
from sqlalchemy.exc import IntegrityError

from nexus.contracts.model_contract import ModelContract
from nexus.registry.model_registry import ModelRegistry


def _c(name: str, version: str) -> ModelContract:
    return ModelContract(name=name, version=version, runtime="onnx", artifact="/tmp/x.onnx")


@pytest.fixture
def registry() -> ModelRegistry:
    return ModelRegistry()


async def test_first_version_is_default(registry):
    row = await registry.create(_c("m", "1.0.0"), __import__("pathlib").Path("/tmp/x.onnx"))
    assert row.is_default is True


async def test_second_version_not_default(registry):
    import pathlib
    p = pathlib.Path("/tmp/x.onnx")
    v1 = await registry.create(_c("m2", "1.0.0"), p)
    v2 = await registry.create(_c("m2", "2.0.0"), p)
    assert v1.is_default is True
    assert v2.is_default is False


async def test_list_versions(registry):
    import pathlib
    p = pathlib.Path("/tmp/x.onnx")
    await registry.create(_c("m3", "1.0.0"), p)
    await registry.create(_c("m3", "2.0.0"), p)
    await registry.create(_c("m3", "3.0.0"), p)
    versions = await registry.list_versions("m3")
    assert len(versions) == 3
    assert {v.version for v in versions} == {"1.0.0", "2.0.0", "3.0.0"}


async def test_get_default_version(registry):
    import pathlib
    p = pathlib.Path("/tmp/x.onnx")
    await registry.create(_c("m4", "1.0.0"), p)
    await registry.create(_c("m4", "2.0.0"), p)
    default = await registry.get_default_version("m4")
    assert default is not None
    assert default.version == "1.0.0"


async def test_promote_changes_default(registry):
    import pathlib
    p = pathlib.Path("/tmp/x.onnx")
    await registry.create(_c("m5", "1.0.0"), p)
    v2 = await registry.create(_c("m5", "2.0.0"), p)
    ok = await registry.set_default(v2.id)
    assert ok is True
    default = await registry.get_default_version("m5")
    assert default.version == "2.0.0"
    # Only one default
    versions = await registry.list_versions("m5")
    assert sum(1 for v in versions if v.is_default) == 1


async def test_duplicate_name_version_rejected(registry):
    import pathlib
    p = pathlib.Path("/tmp/x.onnx")
    await registry.create(_c("m6", "1.0.0"), p)
    with pytest.raises(IntegrityError):
        await registry.create(_c("m6", "1.0.0"), p)


async def test_get_by_name_version(registry):
    import pathlib
    p = pathlib.Path("/tmp/x.onnx")
    await registry.create(_c("m7", "1.0.0"), p)
    await registry.create(_c("m7", "2.0.0"), p)
    row = await registry.get_by_name_version("m7", "2.0.0")
    assert row is not None
    assert row.version == "2.0.0"
    assert await registry.get_by_name_version("m7", "9.9.9") is None
