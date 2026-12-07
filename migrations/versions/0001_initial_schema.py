"""Create the initial Furaha and persistent USSD schema."""

from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("phone_number", sa.String(length=12), nullable=False),
        sa.Column("role", sa.String(length=8), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_users_phone_number", "users", ["phone_number"], unique=True)

    op.create_table(
        "ussd_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.String(length=100), nullable=False),
        sa.Column("phone_number", sa.String(length=12), nullable=False),
        sa.Column("service_code", sa.String(length=40), nullable=False),
        sa.Column("current_menu", sa.String(length=40), nullable=False),
        sa.Column("current_step", sa.String(length=60), nullable=False),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=7), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_tokens", sa.Integer(), nullable=False),
        sa.Column("last_text_hash", sa.String(length=64)),
        sa.Column("last_response", sa.Text()),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_ussd_sessions_session_id", "ussd_sessions", ["session_id"], unique=True)
    op.create_index("ix_ussd_sessions_phone_number", "ussd_sessions", ["phone_number"])
    op.create_index("ix_ussd_sessions_status", "ussd_sessions", ["status"])
    op.create_index("ix_ussd_sessions_expires_at", "ussd_sessions", ["expires_at"])

    op.create_table(
        "worker_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("full_name", sa.String(length=80), nullable=False),
        sa.Column("county", sa.String(length=60), nullable=False),
        sa.Column("sub_county", sa.String(length=60), nullable=False),
        sa.Column("town", sa.String(length=60), nullable=False),
        sa.Column("skills", sa.String(length=120), nullable=False),
        sa.Column("availability", sa.String(length=40), nullable=False),
        sa.Column("experience_years", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id"),
    )

    op.create_table(
        "employer_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("full_name", sa.String(length=80), nullable=False),
        sa.Column("business_name", sa.String(length=80), nullable=False),
        sa.Column("business_type", sa.String(length=60), nullable=False),
        sa.Column("county", sa.String(length=60), nullable=False),
        sa.Column("town", sa.String(length=60), nullable=False),
        sa.Column("landmark", sa.String(length=80), nullable=False),
        sa.Column("verification_status", sa.String(length=8), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id"),
    )

    op.create_table(
        "jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employer_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=80), nullable=False),
        sa.Column("category", sa.String(length=50), nullable=False),
        sa.Column("description", sa.String(length=200), nullable=False),
        sa.Column("county", sa.String(length=60), nullable=False),
        sa.Column("town", sa.String(length=60), nullable=False),
        sa.Column("landmark", sa.String(length=80), nullable=False),
        sa.Column("payment_kes", sa.Integer(), nullable=False),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("duration", sa.String(length=40), nullable=False),
        sa.Column("workers_required", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=6), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("payment_kes > 0", name="ck_jobs_payment_positive"),
        sa.CheckConstraint("workers_required > 0", name="ck_jobs_workers_positive"),
        sa.ForeignKeyConstraint(["employer_id"], ["employer_profiles.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_jobs_employer_id", "jobs", ["employer_id"])
    op.create_index("ix_jobs_category", "jobs", ["category"])
    op.create_index("ix_jobs_status", "jobs", ["status"])

    op.create_table(
        "applications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("worker_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["worker_id"], ["worker_profiles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("job_id", "worker_id", name="uq_applications_job_worker"),
    )
    op.create_index("ix_applications_job_id", "applications", ["job_id"])
    op.create_index("ix_applications_worker_id", "applications", ["worker_id"])
    op.create_index("ix_applications_status", "applications", ["status"])

    op.create_table(
        "bookings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("application_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=9), nullable=False),
        sa.Column("attendance_confirmed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("application_id"),
    )


def downgrade() -> None:
    op.drop_table("bookings")
    op.drop_index("ix_applications_status", table_name="applications")
    op.drop_index("ix_applications_worker_id", table_name="applications")
    op.drop_index("ix_applications_job_id", table_name="applications")
    op.drop_table("applications")
    op.drop_index("ix_jobs_status", table_name="jobs")
    op.drop_index("ix_jobs_category", table_name="jobs")
    op.drop_index("ix_jobs_employer_id", table_name="jobs")
    op.drop_table("jobs")
    op.drop_table("employer_profiles")
    op.drop_table("worker_profiles")
    op.drop_index("ix_ussd_sessions_expires_at", table_name="ussd_sessions")
    op.drop_index("ix_ussd_sessions_status", table_name="ussd_sessions")
    op.drop_index("ix_ussd_sessions_phone_number", table_name="ussd_sessions")
    op.drop_index("ix_ussd_sessions_session_id", table_name="ussd_sessions")
    op.drop_table("ussd_sessions")
    op.drop_index("ix_users_phone_number", table_name="users")
    op.drop_table("users")
