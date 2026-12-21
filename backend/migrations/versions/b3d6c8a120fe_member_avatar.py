"""Persist member avatar object references."""

from alembic import op
import sqlalchemy as sa

revision = "b3d6c8a120fe"
down_revision = "9c2e47b18d30"


def upgrade():
    op.add_column("users", sa.Column("avatar_key", sa.String(100), nullable=True))
    op.add_column("users", sa.Column("avatar_storage", sa.String(16), nullable=True))


def downgrade():
    op.drop_column("users", "avatar_storage")
    op.drop_column("users", "avatar_key")
