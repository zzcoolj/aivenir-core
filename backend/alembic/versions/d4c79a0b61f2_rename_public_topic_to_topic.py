"""Rename the stored linear tracking theme without changing its values.

Revision ID: d4c79a0b61f2
Revises: 3bead52285df
Create Date: 2026-10-07
"""
from alembic import op
import sqlalchemy as sa

revision = "d4c79a0b61f2"
down_revision = "3bead52285df"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("linear_simulation_configs", "public_topic", new_column_name="topic",
                    existing_type=sa.Text(), existing_nullable=True)


def downgrade() -> None:
    op.alter_column("linear_simulation_configs", "topic", new_column_name="public_topic",
                    existing_type=sa.Text(), existing_nullable=True)
