"""candidate origin and expansion level

Revision ID: d5f8a2c64e31
Revises: c7b3e5a18d24
Create Date: 2026-12-02 20:45:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d5f8a2c64e31"
down_revision: Union[str, Sequence[str], None] = "c7b3e5a18d24"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(table):
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    columns = _columns("knowledge_candidates")
    if "origin" not in columns:
        op.add_column(
            "knowledge_candidates",
            sa.Column(
                "origin", sa.String(length=20), nullable=False, server_default="EXTRACT"
            ),
        )
    if "level" not in columns:
        op.add_column(
            "knowledge_candidates",
            sa.Column("level", sa.Integer(), nullable=False, server_default="0"),
        )


def downgrade() -> None:
    columns = _columns("knowledge_candidates")
    if "level" in columns:
        op.drop_column("knowledge_candidates", "level")
    if "origin" in columns:
        op.drop_column("knowledge_candidates", "origin")
