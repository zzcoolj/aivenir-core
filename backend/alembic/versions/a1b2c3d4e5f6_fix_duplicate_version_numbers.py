"""fix duplicate version numbers and add unique constraint

Revision ID: a1b2c3d4e5f6
Revises: f1a2b3c4d5e6
Create Date: 2026-01-15
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a1b2c3d4e5f6'
down_revision = 'f1a2b3c4d5e6'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Fix existing duplicate version numbers
    # Use the native SQL to handle duplicates
    connection = op.get_bind()

    # Find all duplicate combinations
    duplicates = connection.execute(sa.text("""
        SELECT project_id, tree_id, version_number, COUNT(*) as cnt
        FROM graph_versions
        GROUP BY project_id, tree_id, version_number
        HAVING COUNT(*) > 1
    """)).fetchall()

    for dup in duplicates:
        project_id, tree_id, version_number, count = dup

        # Get the current version number with the largest in the current tree
        max_version = connection.execute(sa.text("""
            SELECT MAX(version_number) FROM graph_versions
            WHERE project_id = :project_id AND tree_id = :tree_id
        """), {"project_id": project_id, "tree_id": tree_id}).scalar() or 0

        # Get all duplicate records sorted by creation time
        records = connection.execute(sa.text("""
            SELECT id, label FROM graph_versions
            WHERE project_id = :project_id
              AND tree_id = :tree_id
              AND version_number = :version_number
            ORDER BY created_at ASC
        """), {
            "project_id": project_id,
            "tree_id": tree_id,
            "version_number": version_number
        }).fetchall()

        # Keep the first one, and renumber the rest.
        next_version = max_version + 1
        for i, record in enumerate(records[1:], 1):  # Skip the first one
            record_id, old_label = record
            new_version = next_version
            next_version += 1

            # Update version number
            connection.execute(sa.text("""
                UPDATE graph_versions
                SET version_number = :new_version
                WHERE id = :record_id
            """), {"new_version": new_version, "record_id": record_id})

            # If the label is an automatically generated format (v1, v2, ...), also update it.
            if old_label and old_label.startswith('v') and old_label[1:].isdigit():
                connection.execute(sa.text("""
                    UPDATE graph_versions
                    SET label = :new_label
                    WHERE id = :record_id
                """), {"new_label": f"v{new_version}", "record_id": record_id})

    # 2. Add unique constraints
    with op.batch_alter_table('graph_versions', schema=None) as batch_op:
        batch_op.create_unique_constraint(
            'uq_version_project_tree_number',
            ['project_id', 'tree_id', 'version_number']
        )


def downgrade() -> None:
    with op.batch_alter_table('graph_versions', schema=None) as batch_op:
        batch_op.drop_constraint('uq_version_project_tree_number', type_='unique')
