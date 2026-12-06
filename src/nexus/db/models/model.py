import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from nexus.db.base import Base


def _new_id() -> str:
    return f"mdl_{uuid.uuid4().hex[:16]}"


class Model(Base):
    __tablename__ = "models"
    __table_args__ = (
        UniqueConstraint("name", "version", name="ix_models_name_version"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    name: Mapped[str] = mapped_column(String(255), index=True)
    version: Mapped[str] = mapped_column(String(32), default="1.0.0")
    runtime: Mapped[str] = mapped_column(String(32))
    contract_json: Mapped[dict] = mapped_column(JSON)
    artifact_path: Mapped[str] = mapped_column(String(1024))
    status: Mapped[str] = mapped_column(String(32), default="registered", index=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    loaded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
