"""add watcher suggestions table

Revision ID: b2c3d4e5f6a7
Revises: af6bd838c97f
Create Date: 2026-01-28 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b2c3d4e5f6a7'
down_revision: Union[str, None] = 'af6bd838c97f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create watcher_suggestions table
    op.create_table('watcher_suggestions',
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('project_id', sa.String(), nullable=False),
        sa.Column('run_id', sa.String(), nullable=False),
        sa.Column('suggestion_type', sa.String(), nullable=False),
        sa.Column('suggested_label', sa.String(), nullable=False),
        sa.Column('suggested_description', sa.Text(), nullable=True),
        sa.Column('search_evidence', sa.Text(), nullable=True),
        sa.Column('related_node_ids', sa.Text(), nullable=True),
        sa.Column('status', sa.String(), nullable=True),
        sa.Column('resolved_at', sa.DateTime(), nullable=True),
        sa.Column('resolved_by', sa.String(), nullable=True),
        sa.Column('created_node_id', sa.String(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ),
        sa.ForeignKeyConstraint(['run_id'], ['reality_watcher_runs.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('watcher_suggestions', schema=None) as batch_op:
        batch_op.create_index('idx_suggestion_project_status', ['project_id', 'status'], unique=False)
        batch_op.create_index(batch_op.f('ix_watcher_suggestions_project_id'), ['project_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_watcher_suggestions_status'), ['status'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('watcher_suggestions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_watcher_suggestions_status'))
        batch_op.drop_index(batch_op.f('ix_watcher_suggestions_project_id'))
        batch_op.drop_index('idx_suggestion_project_status')

    op.drop_table('watcher_suggestions')
