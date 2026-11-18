"""Model Registry — DB-backed CRUD for model records."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from nexus.contracts.model_contract import ModelContract
from nexus.db.models.model import Model
from nexus.db.session import session_scope


class ModelRegistry:
    async def create(
        self, contract: ModelContract, artifact_path: Path
    ) -> Model:
        async with session_scope() as s:
            row = Model(
                name=contract.name,
                version=contract.version,
                runtime=contract.runtime,
                contract_json=contract.model_dump(),
                artifact_path=str(artifact_path),
                status="registered",
            )
            s.add(row)
            await s.flush()
            await s.refresh(row)
            return row

    async def get_by_id(self, model_id: str) -> Model | None:
        async with session_scope() as s:
            return await s.get(Model, model_id)

    async def get_by_name(self, name: str) -> Model | None:
        async with session_scope() as s:
            return (
                await s.execute(select(Model).where(Model.name == name))
            ).scalar_one_or_none()

    async def list_all(self) -> list[Model]:
        async with session_scope() as s:
            rows = (
                await s.execute(select(Model).order_by(Model.created_at))
            ).scalars().all()
            return list(rows)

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