"""Add server defaults to job application timestamps.

Revision ID: 20261227_06
Revises: 20260829_05
"""

import sqlalchemy as sa

from alembic import op

revision = "20261227_06"
down_revision = "20260829_05"
branch_labels = None
depends_on = None

TIMESTAMP_COLUMNS = ("created_at", "updated_at")


def upgrade() -> None:
    with op.batch_alter_table("job_applications") as batch_op:
        for column in TIMESTAMP_COLUMNS:
            batch_op.alter_column(
                column,
                existing_type=sa.DateTime(timezone=True),
                existing_nullable=False,
                server_default=sa.func.now(),
            )


def downgrade() -> None:
    with op.batch_alter_table("job_applications") as batch_op:
        for column in TIMESTAMP_COLUMNS:
            batch_op.alter_column(
                column,
                existing_type=sa.DateTime(timezone=True),
                existing_nullable=False,
                server_default=None,
            )
