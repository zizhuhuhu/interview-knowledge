"""Add versioned document learning outlines.

The outline is one JSON snapshot per version, so rollback is a pointer change and
a rollback of this migration only drops the new table and column. No existing
knowledge, relation, candidate or learning version row is rewritten.
"""

import sqlalchemy as sa
from alembic import op

revision = "d4c9a1e7b620"
down_revision = "b7d1e4f90c26"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())

    if not inspector.has_table("document_learning_outlines"):
        op.create_table(
            "document_learning_outlines",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "document_id",
                sa.String(36),
                sa.ForeignKey("documents.id"),
                nullable=False,
            ),
            sa.Column("outline_version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("input_hash", sa.String(64), nullable=False, server_default=""),
            sa.Column("text_revision_hash", sa.String(64), nullable=False, server_default=""),
            sa.Column(
                "policy_version", sa.String(50), nullable=False, server_default="outline.v1"
            ),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("quality_report", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "document_id", "outline_version", name="uq_outline_version"
            ),
        )
        op.create_index(
            "ix_document_learning_outlines_document_id",
            "document_learning_outlines",
            ["document_id"],
        )
        op.create_index(
            "ix_document_learning_outlines_input_hash",
            "document_learning_outlines",
            ["input_hash"],
        )

    columns = {column["name"] for column in inspector.get_columns("documents")}
    if "active_learning_outline_id" not in columns:
        op.add_column(
            "documents",
            sa.Column("active_learning_outline_id", sa.String(36), nullable=True),
        )


def downgrade():
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("documents")}
    if "active_learning_outline_id" in columns:
        op.drop_column("documents", "active_learning_outline_id")
    if inspector.has_table("document_learning_outlines"):
        op.drop_index(
            "ix_document_learning_outlines_input_hash",
            table_name="document_learning_outlines",
        )
        op.drop_index(
            "ix_document_learning_outlines_document_id",
            table_name="document_learning_outlines",
        )
        op.drop_table("document_learning_outlines")
