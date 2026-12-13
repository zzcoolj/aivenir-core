"""Store the linear initialization separately from the event graph.
Revision ID: e7a1d902c6b3
Revises: d4c79a0b61f2
"""
from alembic import op
import sqlalchemy as sa
revision = "e7a1d902c6b3"
down_revision = "d4c79a0b61f2"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("projects", sa.Column("linear_input", sa.JSON(), nullable=True))

def downgrade():
    op.drop_column("projects", "linear_input")
