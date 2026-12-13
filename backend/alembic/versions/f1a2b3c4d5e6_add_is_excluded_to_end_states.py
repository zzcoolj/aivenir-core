"""add is_excluded to end_states

Revision ID: f1a2b3c4d5e6
Revises: e85a0f8e044e
Create Date: 2026-01-15
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'f1a2b3c4d5e6'
down_revision = 'e85a0f8e044e'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Add the is_excluded column
    with op.batch_alter_table('end_states', schema=None) as batch_op:
        batch_op.add_column(sa.Column('is_excluded', sa.Boolean(), nullable=True, default=False))
        batch_op.create_index('idx_end_state_is_excluded', ['is_excluded'])

    # 2. Synchronize the existing final results that have been excluded (deduced from the reality_status in the Node table)
    op.execute("""
        UPDATE end_states
        SET is_excluded = 1
        WHERE id IN (
            SELECT DISTINCT end_state_id FROM nodes
            WHERE node_type = 'end_state'
            AND reality_status = 'excluded'
            AND end_state_id IS NOT NULL
        )
    """)

    # 3. Set default values
    op.execute("""
        UPDATE end_states
        SET is_excluded = 0
        WHERE is_excluded IS NULL
    """)


def downgrade() -> None:
    with op.batch_alter_table('end_states', schema=None) as batch_op:
        batch_op.drop_index('idx_end_state_is_excluded')
        batch_op.drop_column('is_excluded')
