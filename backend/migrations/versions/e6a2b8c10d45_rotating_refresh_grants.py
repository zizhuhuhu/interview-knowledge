"""Add rotating JWT refresh grants without changing knowledge or document data."""

import sqlalchemy as sa
from alembic import op

revision = "e6a2b8c10d45"
down_revision = "d5f8a2c64e31"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("jwt_refresh_grants"):
        op.create_table(
            "jwt_refresh_grants",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "user_id",
                sa.String(36),
                sa.ForeignKey("admin_users.id"),
                nullable=False,
            ),
            sa.Column("current_jti_hash", sa.String(64), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
        )
    indexes = {
        i["name"] for i in sa.inspect(op.get_bind()).get_indexes("jwt_refresh_grants")
    }
    for column in ("user_id", "expires_at"):
        name = f"ix_jwt_refresh_grants_{column}"
        if name not in indexes:
            op.create_index(name, "jwt_refresh_grants", [column])


def downgrade():
    op.drop_table("jwt_refresh_grants")
