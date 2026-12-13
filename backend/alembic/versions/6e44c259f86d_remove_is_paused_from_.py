"""remove is_paused from LinearSimulationConfig

Revision ID: 6e44c259f86d
Revises: a1b2c3d4e5f6
Create Date: 2026-01-17 00:22:16.998737

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6e44c259f86d'
down_revision: Union[str, None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Remove the LinearSimulationConfig.is_paused field (simplify the control button, only keep Advance)"""
    with op.batch_alter_table('linear_simulation_configs', schema=None) as batch_op:
        batch_op.drop_column('is_paused')


def downgrade() -> None:
    """Restore is_paused field"""
    with op.batch_alter_table('linear_simulation_configs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('is_paused', sa.BOOLEAN(), nullable=True, default=False))
