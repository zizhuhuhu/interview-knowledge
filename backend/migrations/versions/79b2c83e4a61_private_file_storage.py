"""Separate member resume metadata and public object storage location."""
from alembic import op
import sqlalchemy as sa

revision = "79b2c83e4a61"
down_revision = "24e0fa6b1a72"


def upgrade():
    op.add_column("documents", sa.Column("storage_backend", sa.String(16), nullable=False, server_default="local"))
    op.create_table(
        "user_documents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("original_name", sa.String(200), nullable=False),
        sa.Column("object_key", sa.String(100), nullable=False, unique=True),
        sa.Column("storage_backend", sa.String(16), nullable=False),
        sa.Column("byte_size", sa.Integer, nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False, index=True),
        sa.Column("deleted_at", sa.DateTime, nullable=True),
    )


def downgrade():
    op.drop_table("user_documents")
    op.drop_column("documents", "storage_backend")
