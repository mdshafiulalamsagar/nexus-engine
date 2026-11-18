"""Adapter registry — maps a runtime format string to a RuntimeAdapter instance."""

from __future__ import annotations

from nexus.adapters.base import RuntimeAdapter


class AdapterRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, RuntimeAdapter] = {}

    def register(self, adapter: RuntimeAdapter) -> None:
        for fmt in adapter.supported_formats:
            self._adapters[fmt.lower()] = adapter

    def get(self, fmt: str) -> RuntimeAdapter | None:
        return self._adapters.get(fmt.lower())

    def list_formats(self) -> list[str]:
        return sorted(self._adapters.keys())


def build_default_registry() -> AdapterRegistry:
    """Register all adapters that are installed. Missing optional deps are skipped."""
    reg = AdapterRegistry()
    try:
        from nexus.adapters.onnx_adapter import OnnxAdapter
        reg.register(OnnxAdapter())
    except ImportError:
        pass
    return reg