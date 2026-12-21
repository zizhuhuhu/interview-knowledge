"""Add resume structured parsing, task queue, and analysis tables."""

from alembic import op
import sqlalchemy as sa

revision = "c8f4d2e91a3b"
down_revision = "b3d6c8a120fe"


def upgrade():
    op.add_column(
        "user_documents",
        sa.Column(
            "parse_status",
            sa.String(30),
            nullable=False,
            server_default="NOT_PARSED",
        ),
    )
    op.add_column(
        "user_documents",
        sa.Column("parse_stage", sa.String(100), nullable=False, server_default=""),
    )
    op.add_column(
        "user_documents",
        sa.Column("parse_progress", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "user_documents",
        sa.Column("parse_error", sa.String(500), nullable=True),
    )
    op.add_column(
        "user_documents",
        sa.Column("parsed_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_user_documents_parse_status", "user_documents", ["parse_status"]
    )

    op.create_table(
        "resume_parse_tasks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "resume_id",
            sa.String(36),
            sa.ForeignKey("user_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default="QUEUED"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lease_owner", sa.String(64), nullable=True),
        sa.Column("lease_until", sa.DateTime(), nullable=True),
        sa.Column("error", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_resume_parse_tasks_resume_id", "resume_parse_tasks", ["resume_id"])
    op.create_index("ix_resume_parse_tasks_user_id", "resume_parse_tasks", ["user_id"])
    op.create_index("ix_resume_parse_tasks_status", "resume_parse_tasks", ["status"])
    op.create_index(
        "ix_resume_parse_tasks_created_at", "resume_parse_tasks", ["created_at"]
    )

    op.create_table(
        "resume_analyses",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "resume_id",
            sa.String(36),
            sa.ForeignKey("user_documents.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("source_sha256", sa.String(64), nullable=False, server_default=""),
        sa.Column("redacted_segments", sa.JSON(), nullable=False),
        sa.Column("redaction_summary", sa.JSON(), nullable=False),
        sa.Column("structured_profile", sa.JSON(), nullable=False),
        sa.Column("extracted_skills", sa.JSON(), nullable=False),
        sa.Column("matched_knowledge_ids", sa.JSON(), nullable=False),
        sa.Column("unmatched_skills", sa.JSON(), nullable=False),
        sa.Column(
            "extraction_mode", sa.String(20), nullable=False, server_default="RULE_ONLY"
        ),
        sa.Column("model_name", sa.String(100), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_resume_analyses_resume_id", "resume_analyses", ["resume_id"])
    op.create_index("ix_resume_analyses_user_id", "resume_analyses", ["user_id"])


def downgrade():
    op.drop_index("ix_resume_analyses_user_id", table_name="resume_analyses")
    op.drop_index("ix_resume_analyses_resume_id", table_name="resume_analyses")
    op.drop_table("resume_analyses")

    op.drop_index("ix_resume_parse_tasks_created_at", table_name="resume_parse_tasks")
    op.drop_index("ix_resume_parse_tasks_status", table_name="resume_parse_tasks")
    op.drop_index("ix_resume_parse_tasks_user_id", table_name="resume_parse_tasks")
    op.drop_index("ix_resume_parse_tasks_resume_id", table_name="resume_parse_tasks")
    op.drop_table("resume_parse_tasks")

    op.drop_index("ix_user_documents_parse_status", table_name="user_documents")
    op.drop_column("user_documents", "parsed_at")
    op.drop_column("user_documents", "parse_error")
    op.drop_column("user_documents", "parse_progress")
    op.drop_column("user_documents", "parse_stage")
    op.drop_column("user_documents", "parse_status")
