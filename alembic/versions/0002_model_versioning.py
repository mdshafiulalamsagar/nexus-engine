"""model versioning — same name multiple versions + is_default

Revision ID: 0002_model_versioning
Revises: 0001_initial
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_model_versioning"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add is_default (default True for existing rows — each is only version of its name)
    op.add_column(
        "models",
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    # Replace single unique on name with composite unique (name, version)
    op.drop_index("ix_models_name", table_name="models")
    op.create_index("ix_models_name", "models", ["name"])
    op.create_index("ix_models_name_version", "models", ["name", "version"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_models_name_version", table_name="models")
    op.drop_index("ix_models_name", table_name="models")
    op.create_index("ix_models_name", "models", ["name"], unique=True)
    op.drop_column("models", "is_default")
