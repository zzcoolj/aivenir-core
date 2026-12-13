"""Project-level KG Watcher search budget."""
from alembic import op
import sqlalchemy as sa
revision = "f9b84d302a71"
down_revision = "e7a1d902c6b3"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("linear_simulation_configs", sa.Column("search_budget", sa.Integer(), nullable=False, server_default="5"))

def downgrade():
    op.drop_column("linear_simulation_configs", "search_budget")
