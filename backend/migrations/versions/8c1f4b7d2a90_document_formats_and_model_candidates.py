"""document formats and model candidates

Revision ID: 8c1f4b7d2a90
Revises: 30fc207bbb2f
Create Date: 2026-12-02 17:05:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8c1f4b7d2a90"
down_revision: Union[str, Sequence[str], None] = "30fc207bbb2f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(table):
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    # MySQL DDL commits independently, so every step checks the current schema.
    document_columns = _columns("documents")
    if "extraction_status" not in document_columns:
        op.add_column(
            "documents",
            sa.Column(
                "extraction_status",
                sa.String(length=30),
                nullable=False,
                server_default="NOT_RUN",
            ),
        )
        op.create_index(
            "ix_documents_extraction_status", "documents", ["extraction_status"]
        )
    if "extraction_error" not in document_columns:
        op.add_column(
            "documents", sa.Column("extraction_error", sa.Text(), nullable=True)
        )
    if "extracted_at" not in document_columns:
        op.add_column(
            "documents", sa.Column("extracted_at", sa.DateTime(), nullable=True)
        )
    if "source_id" not in document_columns:
        op.add_column(
            "documents", sa.Column("source_id", sa.String(length=36), nullable=True)
        )

    task_columns = _columns("parse_tasks")
    if "kind" not in task_columns:
        op.add_column(
            "parse_tasks",
            sa.Column(
                "kind", sa.String(length=20), nullable=False, server_default="TEXT"
            ),
        )
        op.create_index("ix_parse_tasks_kind", "parse_tasks", ["kind"])

    if not sa.inspect(op.get_bind()).has_table("knowledge_candidates"):
        op.create_table(
            "knowledge_candidates",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("document_id", sa.String(length=36), nullable=False),
            sa.Column("kind", sa.String(length=20), nullable=False),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("evidence", sa.JSON(), nullable=False),
            sa.Column("matched_id", sa.String(length=36), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Column("created_knowledge_id", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["document_id"], ["documents.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_knowledge_candidates_document_id",
            "knowledge_candidates",
            ["document_id"],
        )
        op.create_index(
            "ix_knowledge_candidates_status", "knowledge_candidates", ["status"]
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("knowledge_candidates"):
        op.drop_index(
            "ix_knowledge_candidates_status", table_name="knowledge_candidates"
        )
        op.drop_index(
            "ix_knowledge_candidates_document_id", table_name="knowledge_candidates"
        )
        op.drop_table("knowledge_candidates")

    task_columns = _columns("parse_tasks")
    if "kind" in task_columns:
        op.drop_index("ix_parse_tasks_kind", table_name="parse_tasks")
        op.drop_column("parse_tasks", "kind")

    document_columns = _columns("documents")
    if "source_id" in document_columns:
        op.drop_column("documents", "source_id")
    if "extracted_at" in document_columns:
        op.drop_column("documents", "extracted_at")
    if "extraction_error" in document_columns:
        op.drop_column("documents", "extraction_error")
    if "extraction_status" in document_columns:
        op.drop_index("ix_documents_extraction_status", table_name="documents")
        op.drop_column("documents", "extraction_status")
