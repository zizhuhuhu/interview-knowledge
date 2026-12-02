"""chunked extraction progress

Revision ID: f2a9c6d41b07
Revises: 8c1f4b7d2a90
Create Date: 2026-12-02 17:40:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f2a9c6d41b07"
down_revision: Union[str, Sequence[str], None] = "8c1f4b7d2a90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(table):
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    document_columns = _columns("documents")
    if "processed_segments" not in document_columns:
        op.add_column(
            "documents",
            sa.Column(
                "processed_segments", sa.Integer(), nullable=False, server_default="0"
            ),
        )
    if "extraction_progress" not in document_columns:
        op.add_column(
            "documents",
            sa.Column(
                "extraction_progress", sa.Integer(), nullable=False, server_default="0"
            ),
        )


def downgrade() -> None:
    document_columns = _columns("documents")
    if "extraction_progress" in document_columns:
        op.drop_column("documents", "extraction_progress")
    if "processed_segments" in document_columns:
        op.drop_column("documents", "processed_segments")
