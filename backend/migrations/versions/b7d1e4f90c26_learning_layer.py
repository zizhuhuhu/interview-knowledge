"""Add the six-dimension learning layer tables.

Only new tables are created; documents, candidates, knowledge and relation rows
are untouched, so a rollback simply drops the four new tables.
"""

import sqlalchemy as sa
from alembic import op

revision = "b7d1e4f90c26"
down_revision = "e6a2b8c10d45"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())

    if not inspector.has_table("learning_profiles"):
        op.create_table(
            "learning_profiles",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("knowledge_id", sa.String(36), nullable=False),
            sa.Column("context_key", sa.String(64), nullable=False, server_default="global"),
            sa.Column("document_id", sa.String(36), nullable=True),
            sa.Column(
                "technology_version",
                sa.String(50),
                nullable=False,
                server_default="unspecified",
            ),
            sa.Column("active_version_id", sa.String(36), nullable=True),
            sa.Column("manual_overrides", sa.JSON(), nullable=False),
            sa.Column(
                "state", sa.String(30), nullable=False, server_default="NOT_GENERATED"
            ),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "knowledge_id",
                "context_key",
                "technology_version",
                name="uq_learning_profile_context",
            ),
        )
        op.create_index(
            "ix_learning_profiles_knowledge_id", "learning_profiles", ["knowledge_id"]
        )
        op.create_index("ix_learning_profiles_state", "learning_profiles", ["state"])

    if not inspector.has_table("learning_versions"):
        op.create_table(
            "learning_versions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "profile_id",
                sa.String(36),
                sa.ForeignKey("learning_profiles.id"),
                nullable=False,
            ),
            sa.Column("input_hash", sa.String(64), nullable=False),
            sa.Column(
                "schema_version", sa.String(40), nullable=False, server_default="learning.v1"
            ),
            sa.Column(
                "policy_version", sa.String(40), nullable=False, server_default="policy.v0"
            ),
            sa.Column(
                "prompt_version", sa.String(40), nullable=False, server_default="prompt.v0"
            ),
            sa.Column("model_provider", sa.String(60), nullable=False, server_default=""),
            sa.Column("model_name", sa.String(100), nullable=False, server_default=""),
            sa.Column("reference_set_hash", sa.String(64), nullable=False, server_default=""),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("quality_report", sa.JSON(), nullable=False),
            sa.Column("origin", sa.String(10), nullable=False, server_default="AUTO"),
            sa.Column("previous_version_id", sa.String(36), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index(
            "ix_learning_versions_profile_id", "learning_versions", ["profile_id"]
        )
        op.create_index(
            "ix_learning_versions_input_hash", "learning_versions", ["input_hash"]
        )
        op.create_index(
            "ix_learning_versions_created_at", "learning_versions", ["created_at"]
        )

    if not inspector.has_table("learning_jobs"):
        op.create_table(
            "learning_jobs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "profile_id",
                sa.String(36),
                sa.ForeignKey("learning_profiles.id"),
                nullable=False,
            ),
            sa.Column("input_hash", sa.String(64), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="QUEUED"),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("lease_owner", sa.String(64), nullable=True),
            sa.Column("lease_until", sa.DateTime(), nullable=True),
            sa.Column("available_at", sa.DateTime(), nullable=False),
            sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("stage", sa.String(50), nullable=False, server_default=""),
            sa.Column("error_code", sa.String(50), nullable=True),
            sa.Column("safe_error", sa.String(500), nullable=True),
            sa.Column("result_version_id", sa.String(36), nullable=True),
            sa.Column("requested_by", sa.String(36), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("finished_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_learning_jobs_profile_id", "learning_jobs", ["profile_id"])
        op.create_index("ix_learning_jobs_input_hash", "learning_jobs", ["input_hash"])
        op.create_index("ix_learning_jobs_status", "learning_jobs", ["status"])
        op.create_index("ix_learning_jobs_created_at", "learning_jobs", ["created_at"])

    if not inspector.has_table("learning_reference_snapshots"):
        op.create_table(
            "learning_reference_snapshots",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("url", sa.String(500), nullable=False),
            sa.Column(
                "version", sa.String(50), nullable=False, server_default="unspecified"
            ),
            sa.Column("title", sa.String(300), nullable=False, server_default=""),
            sa.Column("content_hash", sa.String(64), nullable=False, server_default=""),
            sa.Column("excerpt", sa.Text(), nullable=False),
            sa.Column(
                "fetch_status", sa.String(20), nullable=False, server_default="PENDING"
            ),
            sa.Column("fetched_at", sa.DateTime(), nullable=True),
            sa.Column("expires_at", sa.DateTime(), nullable=True),
        )
        op.create_index(
            "ix_learning_reference_snapshots_url", "learning_reference_snapshots", ["url"]
        )


def downgrade():
    inspector = sa.inspect(op.get_bind())
    for table in (
        "learning_reference_snapshots",
        "learning_jobs",
        "learning_versions",
        "learning_profiles",
    ):
        if inspector.has_table(table):
            op.drop_table(table)
