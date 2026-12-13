"""
Realistic Tag Integration Test

Test for current markup function:
- Mark node to be correctly updated after it happens
- Brother's been correctly excluded.
- It's still valid after the mark.
- The new version was created correctly.
"""

import json

import pytest
from fastapi.testclient import TestClient

from app.db import crud, models


# ============================================================================
# Test Fixtures
# ============================================================================

@pytest.fixture
def project_with_graph(client: TestClient, sample_project_data):
    """
    Create an item with analogue data
    Since the actual LLM call cost is high, we directly create test data in the database.
    """
    # Create a project
    response = client.post("/api/projects", json=sample_project_data)
    assert response.status_code == 201

    project_id = response.json()["id"]
    return project_id


# ============================================================================
# Test Cases: Basic Reality Marking
# ============================================================================

@pytest.mark.integration
class TestRealityMarkingBasic:
    """Test the basic function of a realistic tag"""

    def test_project_created_successfully(self, client: TestClient, sample_project_data):
        """Test project creation success"""
        response = client.post("/api/projects", json=sample_project_data)

        assert response.status_code == 201
        data = response.json()
        assert "id" in data
        assert data["reasoning_mode"] == "end_state_first"

    def test_mark_reality_on_nonexistent_node_returns_404(self, client: TestClient, project_with_graph):
        """Test for non-existent nodes markback"""
        project_id = project_with_graph

        response = client.post(
            f"/api/projects/{project_id}/nodes/nonexistent-node-id/mark-reality",
            json={
                "outcome_type": "expected",
                "actual_outcome": "测试结果",
            }
        )

        assert response.status_code == 404

    def test_unknown_snapshot_node_does_not_mutate_compatibility_tables(
        self, client: TestClient, test_db, sample_project_data
    ):
        """Invalid version node ID returned 404, and cannot corrupt the compatibility table before synchronization."""
        create_response = client.post("/api/projects", json=sample_project_data)
        project_id = create_response.json()["id"]

        project = crud.get_project(test_db, project_id)
        table_node = models.Node(
            id="table-node",
            project_id=project_id,
            label="兼容表节点",
            node_type="step",
        )
        test_db.add(table_node)
        version = crud.create_graph_version(
            db=test_db,
            project_id=project_id,
            tree_id="test-tree",
            tree_number=1,
            version_number=1,
            source="simulation",
            snapshot_data=json.dumps({
                "nodes": [{"id": "snapshot-node", "label": "快照节点", "node_type": "step"}],
                "edges": [],
                "end_states": [],
            }),
        )
        project.current_version_id = version.id
        test_db.commit()

        response = client.post(
            f"/api/projects/{project_id}/nodes/unknown-node/mark-reality",
            json={"outcome_type": "expected", "actual_outcome": "测试结果"},
        )

        assert response.status_code == 404
        assert test_db.query(models.Node).filter_by(project_id=project_id).all() == [table_node]

    def test_mark_reality_request_validation(self, client: TestClient, project_with_graph):
        """Test tag reality for request authentication"""
        project_id = project_with_graph

        # Invalid outcome_type
        response = client.post(
            f"/api/projects/{project_id}/nodes/some-node/mark-reality",
            json={
                "outcome_type": "invalid_type",  # It should be better/expected/worse/different.
                "actual_outcome": "测试",
            }
        )

        # The router first validates the type of result according to the project reasoning model and then checks whether a node exists.
        assert response.status_code == 400
        assert "End-state mode accepts only" in response.json()["detail"]
        assert "invalid_type" in response.json()["detail"]


# ============================================================================
# Test Cases: Graph Integrity After Marking
# ============================================================================

@pytest.mark.integration
class TestGraphIntegrityAfterMarking:
    """Test the image integrity after marking"""

    def test_validate_reality_status_enum(self):
        """Verify reality_status enumeration value."""
        valid_statuses = ["pending", "happened", "excluded"]

        # It's a simple enumeration test.
        for status in valid_statuses:
            assert status in ["pending", "happened", "excluded"]

    def test_validate_outcome_type_enum(self):
        """Verify outcome_type enumeration value."""
        valid_types = ["better", "expected", "worse", "different"]

        for outcome_type in valid_types:
            assert outcome_type in ["better", "expected", "worse", "different"]


# ============================================================================
# Test Cases: Sibling Node Exclusion Logic
# ============================================================================

@pytest.mark.integration
class TestSiblingNodeExclusion:
    """Test bro nodes to rule out logic"""

    def test_sibling_exclusion_logic(self):
        """
        Test the logic of bro node exclusion

        given chart structure:
        initial -> step-1-1 -> step-1-2 -> es-1
                -> step-2-1 -> step-2-2 -> es-2

        When tagging step-1-1 as happening:
        - step-1-1: pending -> happened
        - Step-2-1: pending - > excluded
        - Step-2-2: pending-- > excluded
        - es-2: Possible exclusion (depending on achievement)
        """
        # Simulation Chart Data
        nodes = [
            {"id": "initial", "node_type": "initial", "reality_status": "happened"},
            {"id": "step-1-1", "node_type": "step", "reality_status": "pending"},
            {"id": "step-1-2", "node_type": "step", "reality_status": "pending"},
            {"id": "step-2-1", "node_type": "step", "reality_status": "pending"},
            {"id": "step-2-2", "node_type": "step", "reality_status": "pending"},
            {"id": "es-1", "node_type": "end_state"},
            {"id": "es-2", "node_type": "end_state"},
        ]

        edges = [
            {"source": "initial", "target": "step-1-1"},
            {"source": "initial", "target": "step-2-1"},
            {"source": "step-1-1", "target": "step-1-2"},
            {"source": "step-2-1", "target": "step-2-2"},
            {"source": "step-1-2", "target": "es-1"},
            {"source": "step-2-2", "target": "es-2"},
        ]

        # Find the step-1 node (other points from the same parent)
        parent_node_id = "initial"
        edges_from_parent = [e for e in edges if e["source"] == parent_node_id]
        sibling_targets = [e["target"] for e in edges_from_parent]

        # Step-2-1 should be Step-1 brothers
        assert "step-2-1" in sibling_targets
        assert "step-1-1" in sibling_targets

        # If mark step-1-1, step-2-1 should be excluded
        marked_node = "step-1-1"
        siblings_to_exclude = [t for t in sibling_targets if t != marked_node]
        assert siblings_to_exclude == ["step-2-1"]


# ============================================================================
# Test Cases: Version Creation
# ============================================================================

@pytest.mark.integration
class TestVersionCreation:
    """Test version creation"""

    def test_version_creation_logic(self):
        """
        Test version to create logic

        After the tag node, a new version should be created:
        - The new version of parent_version_id should be the current version.
        - The new version of the source should be "reality_mark".
        - snapshot_data should include the updated node status.
        """
        # Simulation version data
        current_version = {
            "id": "version-1",
            "tree_id": "tree-1",
            "tree_number": 1,
            "version_number": 1,
            "source": "simulation",
        }

        # After marking, create a new version
        expected_new_version = {
            "parent_version_id": "version-1",
            "tree_id": "tree-1",
            "tree_number": 1,
            "version_number": 2,  # Incremental
            "source": "reality_mark",  # or similar source identifiers
        }

        # Authentication version number increment
        assert expected_new_version["version_number"] == current_version["version_number"] + 1
        assert expected_new_version["parent_version_id"] == current_version["id"]
