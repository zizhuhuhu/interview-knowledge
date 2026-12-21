"""Optional knowledge document covers."""

from alembic import op
import sqlalchemy as sa

revision = "9c2e47b18d30"
down_revision = "79b2c83e4a61"


def upgrade():
    op.add_column("documents", sa.Column("cover_key", sa.String(100), nullable=True))


def downgrade():
    op.drop_column("documents", "cover_key")
