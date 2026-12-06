"""Model Registry — DB-backed CRUD for model records."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select, update

from nexus.contracts.model_contract import ModelContract
from nexus.db.models.model import Model
from nexus.db.session import session_scope


class ModelRegistry:
    async def create(self, contract: ModelContract, artifact_path: Path) -> Model:
        async with session_scope() as s:
            existing = (await s.execute(
                select(func.count()).select_from(Model).where(Model.name == contract.name)
            )).scalar() or 0
            row = Model(
                name=contract.name, version=contract.version, runtime=contract.runtime,
                contract_json=contract.model_dump(),
                artifact_path=str(artifact_path), status="registered",
                is_default=(existing == 0),
            )
            s.add(row)
            await s.flush()
            await s.refresh(row)
            return row

    async def get_by_id(self, model_id: str) -> Model | None:
        async with session_scope() as s:
            return await s.get(Model, model_id)

    async def get_by_name(self, name: str) -> Model | None:
        """Return the default version for a given name, or None."""
        async with session_scope() as s:
            return (await s.execute(
                select(Model).where(Model.name == name, Model.is_default.is_(True))
            )).scalar_one_or_none()

    async def get_by_name_version(self, name: str, version: str) -> Model | None:
        async with session_scope() as s:
            return (await s.execute(
                select(Model).where(Model.name == name, Model.version == version)
            )).scalar_one_or_none()

    async def get_default_version(self, name: str) -> Model | None:
        return await self.get_by_name(name)

    async def list_versions(self, name: str) -> list[Model]:
        async with session_scope() as s:
            return list((await s.execute(
                select(Model).where(Model.name == name).order_by(Model.created_at.desc())
            )).scalars().all())

    async def list_all(self) -> list[Model]:
        async with session_scope() as s:
            return list((await s.execute(
                select(Model).order_by(Model.created_at)
            )).scalars().all())

    async def set_default(self, model_id: str) -> bool:
        async with session_scope() as s:
            row = await s.get(Model, model_id)
            if row is None:
                return False
            await s.execute(
                update(Model).where(Model.name == row.name, Model.id != model_id).values(is_default=False)
            )
            row.is_default = True
            return True

    async def update_status(self, model_id: str, status: str) -> None:
        async with session_scope() as s:
            row = await s.get(Model, model_id)
            if row is None:
                return
            row.status = status
            if status == "running":
                row.loaded_at = datetime.now(timezone.utc)
            elif status in ("stopped", "error"):
                row.loaded_at = None

    async def delete(self, model_id: str) -> bool:
        async with session_scope() as s:
            row = await s.get(Model, model_id)
            if row is None:
                return False
            await s.delete(row)
            return True

    @staticmethod
    def to_contract(row: Model) -> ModelContract:
        return ModelContract.model_validate(row.contract_json)
