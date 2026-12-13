"""make reasoning_mode required

Revision ID: e85a0f8e044e
Revises: 5d2b31c492d5
Create Date: 2026-01-14
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e85a0f8e044e'
down_revision = '5d2b31c492d5'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Set the default value for the existing NULL value.
    op.execute("""
        UPDATE projects
        SET reasoning_mode = 'end_state_first'
        WHERE reasoning_mode IS NULL
    """)

    # 2. SQLite needs to use batch_alter_table to modify the columns.
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.alter_column('reasoning_mode',
                              existing_type=sa.String(),
                              nullable=False,
                              server_default='end_state_first')


def downgrade() -> None:
    # Rollback: Allow NULL
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.alter_column('reasoning_mode',
                              existing_type=sa.String(),
                              nullable=True,
                              server_default=None)
