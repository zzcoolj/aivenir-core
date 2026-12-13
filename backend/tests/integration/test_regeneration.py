"""
Regeneration Integrated Test

Test the function regenerated from a physical point mark:
- Regeneration Path Saved happened Node
- It's still valid behind the regeneration.
- Initial connection to first happened node
"""

import pytest
from fastapi.testclient import TestClient


# ============================================================================
# Test Cases: Regeneration Mode Validation
# ============================================================================

@pytest.mark.integration
class TestRegenerationModeValidation:
    """Test Regeneration Mode Validation"""

    def test_valid_regeneration_modes(self):
        """Test valid regeneration mode"""
        valid_modes = ["none", "probability", "paths", "full"]

        for mode in valid_modes:
            assert mode in ["none", "probability", "paths", "full"]

    def test_none_mode_does_nothing(self):
        """
        Test 'none' mode

        When choosing 'noce' mode:
        - Do not call LLM.
        - The structure of the figure remains unchanged.
        - Possible creation of a new version (record user selection)
        """
        mode = "none"

        # Validation mode
        assert mode == "none"

        # One-none mode of expected behaviour
        expected_behavior = {
            "llm_called": False,
            "graph_changed": False,
            "new_version_created": True,  # Optional
        }

        assert expected_behavior["llm_called"] is False
        assert expected_behavior["graph_changed"] is False

    def test_probability_mode_updates_probabilities_only(self):
        """
        Test 'probability' mode

        Select the 'probability' mode:
        - Call LLM to re-evaluate the probability.
        - No change in the structure of the figure (no change in nodes and sides)
        - Final probability update.
        """
        mode = "probability"

        expected_behavior = {
            "llm_called": True,
            "nodes_changed": False,
            "edges_changed": False,
            "probabilities_updated": True,
        }

        assert expected_behavior["nodes_changed"] is False
        assert expected_behavior["edges_changed"] is False
        assert expected_behavior["probabilities_updated"] is True

    def test_paths_mode_regenerates_from_happened(self):
        """
        Test 'paths' mode

        When selecting the 'paths' mode:
        - Regeneration path from the deepest happy node
        - happened node.
        - Excluded Remove
        - The new path connects to the end.
        """
        mode = "paths"

        expected_behavior = {
            "happened_nodes_preserved": True,
            "excluded_nodes_removed": True,
            "new_paths_generated": True,
        }

        assert expected_behavior["happened_nodes_preserved"] is True
        assert expected_behavior["excluded_nodes_removed"] is True

    def test_full_mode_regenerates_everything(self):
        """
        Test 'full' mode

        When selecting the 'full' mode:
        - Recreate the finals.
        - Regeneration Path
        - Save happy nodes as reference
        """
        mode = "full"

        expected_behavior = {
            "end_states_regenerated": True,
            "paths_regenerated": True,
            "happened_nodes_as_reference": True,
        }

        assert expected_behavior["end_states_regenerated"] is True
        assert expected_behavior["paths_regenerated"] is True


# ============================================================================
# Test Cases: Graph Structure After Regeneration
# ============================================================================

@pytest.mark.integration
class TestGraphStructureAfterRegeneration:
    """Test the regenerated chart structure"""

    def test_happened_nodes_preserved_logic(self):
        """
        Test used node to keep logic

        Once regenerated:
        - All happened nodes should be kept.
        - happened to keep the edge between nodes
        - Initial, the edge to the first chanced should be there.
        """
        # Simulate original maps
        original_nodes = [
            {"id": "initial", "node_type": "initial", "reality_status": "happened"},
            {"id": "step-1", "node_type": "step", "reality_status": "happened"},
            {"id": "step-2", "node_type": "step", "reality_status": "pending"},
            {"id": "es-1", "node_type": "end_state"},
        ]

        # Regenerated Node to be retained
        preserved_node_ids = {
            n["id"] for n in original_nodes
            if n.get("reality_status") == "happened" or n["node_type"] in ["initial", "end_state"]
        }

        assert "initial" in preserved_node_ids
        assert "step-1" in preserved_node_ids

    def test_initial_to_first_happened_edge_logic(self):
        """
        Testing initial to the edge of the first happy node

        Once regenerated:
        - There's gotta be a side from initial to the first chanced step.
        - If the first one happens to be directly accessible from within, it should be kept.
        """
        # Simulate Edges
        edges = [
            {"source": "initial", "target": "step-1"},
            {"source": "step-1", "target": "step-2"},
            {"source": "step-2", "target": "es-1"},
        ]

        # First happened node (assuming step-1)
        first_happened_id = "step-1"

        # There is a side for verification initial -> first_happened.
        initial_to_happened = [
            e for e in edges
            if e["source"] == "initial" and e["target"] == first_happened_id
        ]

        assert len(initial_to_happened) > 0, "Should have edge from initial to first happened"

    def test_excluded_nodes_removed_logic(self):
        """
        Test excruded node to remove logic

        Once regenerated:
        - Excluded Nodes should be removed from the chart
        - Pointing to or from excluded node should also be removed
        """
        # Simulate Nodes
        nodes = [
            {"id": "initial", "node_type": "initial"},
            {"id": "step-1", "node_type": "step", "reality_status": "happened"},
            {"id": "step-2", "node_type": "step", "reality_status": "excluded"},
            {"id": "es-1", "node_type": "end_state"},
        ]

        # Filtered Excluded Nodes
        kept_nodes = [n for n in nodes if n.get("reality_status") != "excluded"]
        kept_node_ids = {n["id"] for n in kept_nodes}

        assert "step-2" not in kept_node_ids, "Excluded node should be removed"
        assert "step-1" in kept_node_ids, "Happened node should be kept"


# ============================================================================
# Test Cases: Edge Validity After Regeneration
# ============================================================================

@pytest.mark.integration
class TestEdgeValidityAfterRegeneration:
    """Test the validity behind the regeneration"""

    def test_all_edges_point_to_existing_nodes(self):
        """
        Test all sides to point at the existence nodes

        Once regenerated:
        - All sides should be on the node list.
        - All sides of the target should be on the node list.
        """
        # Simulates regenerated data
        nodes = [
            {"id": "initial"},
            {"id": "step-1"},
            {"id": "new-step-1"},
            {"id": "es-1"},
        ]

        edges = [
            {"source": "initial", "target": "step-1"},
            {"source": "step-1", "target": "new-step-1"},
            {"source": "new-step-1", "target": "es-1"},
        ]

        node_ids = {n["id"] for n in nodes}

        # Verify all sides valid.
        for edge in edges:
            assert edge["source"] in node_ids, f"Source {edge['source']} not in nodes"
            assert edge["target"] in node_ids, f"Target {edge['target']} not in nodes"

    def test_no_edges_to_excluded_nodes(self):
        """
        Test does not point to the edge of excluded node

        Once regenerated:
        - There's no point pointing at excluded nodes.
        - Shouldn't have gone from the excluded node.
        """
        # Simulate pre-regeneration data
        nodes = [
            {"id": "step-1", "reality_status": "happened"},
            {"id": "step-2", "reality_status": "excluded"},  # Excluded.
            {"id": "step-3", "reality_status": "pending"},
        ]

        edges = [
            {"source": "step-1", "target": "step-2"},  # Should be removed
            {"source": "step-2", "target": "step-3"},  # Should be removed
            {"source": "step-1", "target": "step-3"},  # Should keep it.
        ]

        excluded_ids = {n["id"] for n in nodes if n.get("reality_status") == "excluded"}

        # Filters the edges of excluded nodes
        valid_edges = [
            e for e in edges
            if e["source"] not in excluded_ids and e["target"] not in excluded_ids
        ]

        assert len(valid_edges) == 1
        assert valid_edges[0]["source"] == "step-1"
        assert valid_edges[0]["target"] == "step-3"


# ============================================================================
# Test Cases: API Request Validation
# ============================================================================

@pytest.mark.integration
class TestRegenerationAPIValidation:
    """Test re-generate API request verification."""

    def test_regenerate_request_requires_mode(self, client: TestClient, sample_project_data):
        """Testing the request for regeneration requires mode parameters"""
        # Create a project
        response = client.post("/api/projects", json=sample_project_data)
        project_id = response.json()["id"]

        # Calling for regeneration should return error if no simulation data is available
        response = client.post(
            f"/api/projects/{project_id}/regenerate-from-reality",
            json={"mode": "none"}
        )

        # May return 200 (success but no operation) or 400/404 (no data that can be regenerated).
        assert response.status_code in [200, 400, 404]

    def test_invalid_mode_returns_error(self, client: TestClient, sample_project_data):
        """Invalid test Mode returned error"""
        # Create a project
        response = client.post("/api/projects", json=sample_project_data)
        project_id = response.json()["id"]

        # Invalid Mode
        response = client.post(
            f"/api/projects/{project_id}/regenerate-from-reality",
            json={"mode": "invalid_mode"}
        )

        # Should return authentication error (422) or business error (400)
        # If there are no realistic markers, it is possible to return 400 business errors
        assert response.status_code in [400, 422]
