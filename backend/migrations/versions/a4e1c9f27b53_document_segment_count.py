"""document segment count

Revision ID: a4e1c9f27b53
Revises: f2a9c6d41b07
Create Date: 2026-12-02 17:52:00.000000

Listing documents used to SELECT the whole ``segments`` JSON and sort it, which
overflows MySQL's sort buffer (error 1038) for large documents. The count is now
materialised so the list never touches the payload.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a4e1c9f27b53"
down_revision: Union[str, Sequence[str], None] = "f2a9c6d41b07"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(table):
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    if "segment_count" not in _columns("documents"):
        op.add_column(
            "documents",
            sa.Column(
                "segment_count", sa.Integer(), nullable=False, server_default="0"
            ),
        )
        # Backfill existing rows so the list view is correct without reading JSON.
        op.execute(
            "UPDATE documents SET segment_count = COALESCE(JSON_LENGTH(segments), 0)"
        )


def downgrade() -> None:
    if "segment_count" in _columns("documents"):
        op.drop_column("documents", "segment_count")
