"""candidate importance

Revision ID: c7b3e5a18d24
Revises: a4e1c9f27b53
Create Date: 2026-12-02 20:20:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c7b3e5a18d24"
down_revision: Union[str, Sequence[str], None] = "a4e1c9f27b53"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(table):
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    if "importance" not in _columns("knowledge_candidates"):
        op.add_column(
            "knowledge_candidates",
            sa.Column("importance", sa.Float(), nullable=False, server_default="0"),
        )
        op.create_index(
            "ix_knowledge_candidates_importance",
            "knowledge_candidates",
            ["importance"],
        )


def downgrade() -> None:
    if "importance" in _columns("knowledge_candidates"):
        op.drop_index(
            "ix_knowledge_candidates_importance", table_name="knowledge_candidates"
        )
        op.drop_column("knowledge_candidates", "importance")
