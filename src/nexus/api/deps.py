"""FastAPI dependencies — pull services off app.state."""

from fastapi import Request

from nexus.adapters.registry import AdapterRegistry
from nexus.core.model_manager import ModelManager
from nexus.registry.model_registry import ModelRegistry


def get_adapters(request: Request) -> AdapterRegistry:
    return request.app.state.adapters


def get_registry(request: Request) -> ModelRegistry:
    return request.app.state.registry


def get_manager(request: Request) -> ModelManager:
    return request.app.state.manager
