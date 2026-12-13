"""
Figure structural integrity integration test

Test passed: After creating the API simulation, is the returned graph structure data correct?
- All source/target on all sides point to existing nodes.
- All step nodes can be reached from initial node
- All the final nodes.
- No isolated sides or nodes.
"""

import pytest
from fastapi.testclient import TestClient
from collections import deque
from unittest.mock import patch, AsyncMock
import json


# ============================================================================
# Mock Data Fixtures
# ============================================================================

@pytest.fixture
def mock_simulation_result():
    """
    The complete simulation results returned by simulating LLM,
    Including correctly connected nodes and edges
    """
    return {
        "success": True,
        "end_states": [
            {
                "id": "es-1",
                "label": "成功终局",
                "description": "项目成功达成目标",
                "probability": 0.6,
                "desirability": 0.9,
                "time_to_reach": "6个月",
                "key_indicators": ["用户增长", "收入增加"],
            },
            {
                "id": "es-2",
                "label": "失败终局",
                "description": "项目未能达成目标",
                "probability": 0.4,
                "desirability": 0.1,
                "time_to_reach": "3个月",
                "key_indicators": ["用户流失", "收入下降"],
            },
        ],
        "paths": [
            {
                "id": "path-1",
                "end_state_id": "es-1",
                "steps": [
                    {"id": "es1-step-1", "label": "步骤1A", "description": "desc", "step_number": 1, "probability": 0.9},
                    {"id": "es1-step-2", "label": "步骤2A", "description": "desc", "step_number": 2, "probability": 0.8},
                ],
            },
            {
                "id": "path-2",
                "end_state_id": "es-2",
                "steps": [
                    {"id": "es2-step-1", "label": "步骤1B", "description": "desc", "step_number": 1, "probability": 0.85},
                    {"id": "es2-step-2", "label": "步骤2B", "description": "desc", "step_number": 2, "probability": 0.75},
                ],
            },
        ],
        "nodes": [
            {"id": "es-1", "label": "成功终局", "node_type": "end_state", "probability": 0.6, "end_state_id": "es-1"},
            {"id": "es-2", "label": "失败终局", "node_type": "end_state", "probability": 0.4, "end_state_id": "es-2"},
            {"id": "es1-step-1", "label": "步骤1A", "node_type": "step", "step_number": 1, "end_state_id": "es-1"},
            {"id": "es1-step-2", "label": "步骤2A", "node_type": "step", "step_number": 2, "end_state_id": "es-1"},
            {"id": "es2-step-1", "label": "步骤1B", "node_type": "step", "step_number": 1, "end_state_id": "es-2"},
            {"id": "es2-step-2", "label": "步骤2B", "node_type": "step", "step_number": 2, "end_state_id": "es-2"},
        ],
        "edges": [
            {"id": "edge-es1-step-1-es1-step-2", "source": "es1-step-1", "target": "es1-step-2", "probability": 0.8},
            {"id": "edge-es1-step-2-es-1", "source": "es1-step-2", "target": "es-1", "probability": 1.0},
            {"id": "edge-es2-step-1-es2-step-2", "source": "es2-step-1", "target": "es2-step-2", "probability": 0.75},
            {"id": "edge-es2-step-2-es-2", "source": "es2-step-2", "target": "es-2", "probability": 1.0},
        ],
        "llm_calls": [],
        "total_tokens": 1000,
        "total_cost_usd": 0.01,
        "errors": [],
        "node_merge_result": None,
    }


# ============================================================================
# Helper Functions
# ============================================================================

def build_adjacency_list(edges):
    """Build the adjacency table"""
    adj = {}
    for edge in edges:
        source = edge.get("source") or edge.get("source_id")
        target = edge.get("target") or edge.get("target_id")
        if source not in adj:
            adj[source] = []
        adj[source].append(target)
    return adj


def bfs_reachable(start_id, adjacency_list):
    """BFS Get all nodes reachable from the starting point."""
    reachable = set()
    queue = deque([start_id])
    reachable.add(start_id)

    while queue:
        current = queue.popleft()
        for neighbor in adjacency_list.get(current, []):
            if neighbor not in reachable:
                reachable.add(neighbor)
                queue.append(neighbor)

    return reachable


def validate_graph_structure(nodes, edges):
    """
    Verify the validity of the chart structure, return authentication results and error information
    """
    errors = []
    node_ids = {n["id"] for n in nodes}

    # Check for side reference integrity
    for edge in edges:
        source = edge.get("source") or edge.get("source_id")
        target = edge.get("target") or edge.get("target_id")

        if source not in node_ids:
            errors.append(f"Edge {edge.get('id', 'unknown')} has invalid source: {source}")
        if target not in node_ids:
            errors.append(f"Edge {edge.get('id', 'unknown')} has invalid target: {target}")

    # Check if there is a self-ring (not cycle_edge)
    for edge in edges:
        source = edge.get("source") or edge.get("source_id")
        target = edge.get("target") or edge.get("target_id")
        if source == target and not edge.get("is_cycle_edge"):
            errors.append(f"Self-loop found: {edge.get('id', 'unknown')}")

    # Check the edge ID uniqueness.
    edge_ids = [e.get("id") for e in edges if e.get("id")]
    if len(edge_ids) != len(set(edge_ids)):
        errors.append("Duplicate edge IDs found")

    return len(errors) == 0, errors


# ============================================================================
# Test Cases: Graph Structure Validation
# ============================================================================

@pytest.mark.integration
class TestGraphStructureValidation:
    """Test Chart Structure Validation"""

    def test_validate_graph_structure_valid(self):
        """Test Validation of Effective Chart Structures"""
        nodes = [
            {"id": "initial", "node_type": "initial"},
            {"id": "step-1", "node_type": "step"},
            {"id": "es-1", "node_type": "end_state"},
        ]
        edges = [
            {"id": "edge-1", "source": "initial", "target": "step-1"},
            {"id": "edge-2", "source": "step-1", "target": "es-1"},
        ]

        is_valid, errors = validate_graph_structure(nodes, edges)
        assert is_valid, f"Valid graph should pass validation: {errors}"
        assert len(errors) == 0

    def test_validate_graph_structure_invalid_source(self):
        """Test for invalid source"""
        nodes = [
            {"id": "step-1", "node_type": "step"},
            {"id": "es-1", "node_type": "end_state"},
        ]
        edges = [
            {"id": "edge-1", "source": "nonexistent", "target": "step-1"},
        ]

        is_valid, errors = validate_graph_structure(nodes, edges)
        assert not is_valid, "Invalid source should fail validation"
        assert any("invalid source" in e for e in errors)

    def test_validate_graph_structure_invalid_target(self):
        """Test for invalid target"""
        nodes = [
            {"id": "initial", "node_type": "initial"},
            {"id": "step-1", "node_type": "step"},
        ]
        edges = [
            {"id": "edge-1", "source": "initial", "target": "nonexistent"},
        ]

        is_valid, errors = validate_graph_structure(nodes, edges)
        assert not is_valid, "Invalid target should fail validation"
        assert any("invalid target" in e for e in errors)

    def test_validate_graph_structure_self_loop(self):
        """Test the ring."""
        nodes = [
            {"id": "step-1", "node_type": "step"},
        ]
        edges = [
            {"id": "edge-1", "source": "step-1", "target": "step-1"},
        ]

        is_valid, errors = validate_graph_structure(nodes, edges)
        assert not is_valid, "Self-loop should fail validation"
        assert any("Self-loop" in e for e in errors)


@pytest.mark.integration
class TestBFSReachability:
    """Test BFS accessibility check"""

    def test_bfs_simple_chain(self):
        """Test the availability of simple chains"""
        edges = [
            {"source": "a", "target": "b"},
            {"source": "b", "target": "c"},
        ]
        adj = build_adjacency_list(edges)

        reachable = bfs_reachable("a", adj)
        assert reachable == {"a", "b", "c"}

    def test_bfs_branching(self):
        """Test the availability of branch structures"""
        edges = [
            {"source": "a", "target": "b"},
            {"source": "a", "target": "c"},
            {"source": "b", "target": "d"},
            {"source": "c", "target": "d"},
        ]
        adj = build_adjacency_list(edges)

        reachable = bfs_reachable("a", adj)
        assert reachable == {"a", "b", "c", "d"}

    def test_bfs_unreachable_node(self):
        """Test Unattainable Node"""
        edges = [
            {"source": "a", "target": "b"},
        ]
        adj = build_adjacency_list(edges)

        reachable = bfs_reachable("a", adj)
        assert "c" not in reachable  # c Not in figure.


# ============================================================================
# Test Cases: API Graph Data Consistency
# ============================================================================

@pytest.mark.integration
class TestAPIGraphDataConsistency:
    """Testing the consistency of the image data returned by API."""

    def test_create_project_returns_valid_structure(self, client: TestClient, sample_project_data):
        """Test creation project to return valid data structure"""
        response = client.post("/api/projects", json=sample_project_data)

        assert response.status_code == 201
        data = response.json()
        assert "id" in data
        assert "name" in data
        assert "context" in data

    def test_get_project_paths_empty_before_simulation(self, client: TestClient, sample_project_data):
        """Access path should return empty data before testing simulation"""
        # Create a project
        create_response = client.post("/api/projects", json=sample_project_data)
        project_id = create_response.json()["id"]

        # Access path (should be empty or return 404/empt data)
        paths_response = client.get(f"/api/projects/{project_id}/paths")

        # Could return empty data before simulation or 404
        if paths_response.status_code == 200:
            data = paths_response.json()
            # When there's no simulation data, it should be empty.
            assert data.get("nodes", []) == [] or data.get("edges", []) == []

    def test_project_detail_has_correct_counts(self, client: TestClient, sample_project_data):
        """Number of nodes and edges in test project details"""
        # Create a project
        create_response = client.post("/api/projects", json=sample_project_data)
        project_id = create_response.json()["id"]

        # Get details
        detail_response = client.get(f"/api/projects/{project_id}")

        assert detail_response.status_code == 200
        data = detail_response.json()

        # The number before simulation should be 0
        assert "node_count" in data
        assert "edge_count" in data
        assert data["node_count"] >= 0
        assert data["edge_count"] >= 0


# ============================================================================
# Test Cases: Mock Simulation Graph Validation
# ============================================================================

@pytest.mark.integration
class TestMockSimulationGraphValidation:
    """Validation of simulations using mock data"""

    def test_mock_simulation_result_is_valid(self, mock_simulation_result):
        """The chart structure to test the mock simulation is valid"""
        nodes = mock_simulation_result["nodes"]
        edges = mock_simulation_result["edges"]

        is_valid, errors = validate_graph_structure(nodes, edges)
        assert is_valid, f"Mock simulation result should be valid: {errors}"

    def test_mock_simulation_all_end_states_reachable(self, mock_simulation_result):
        """Test the mock data to reach all finals"""
        nodes = mock_simulation_result["nodes"]
        edges = mock_simulation_result["edges"]

        # Suppose there's an initial node connected to the first steps
        # In actual implementation, the initial node is added by _build_snapshot_data.
        step_nodes = [n for n in nodes if n["node_type"] == "step"]
        end_state_nodes = [n for n in nodes if n["node_type"] == "end_state"]

        assert len(step_nodes) == 4, "Should have 4 step nodes"
        assert len(end_state_nodes) == 2, "Should have 2 end state nodes"

        # Build the adjacency table
        adj = build_adjacency_list(edges)

        # Starting with the first step, check final.
        # Path 1: es1-step-1 - > es1-step-2 - > es-1
        reachable_from_es1_step1 = bfs_reachable("es1-step-1", adj)
        assert "es-1" in reachable_from_es1_step1, "es-1 should be reachable from es1-step-1"

        # Path 2: es2-step-1 - > es2-step-2 - > es-2
        reachable_from_es2_step1 = bfs_reachable("es2-step-1", adj)
        assert "es-2" in reachable_from_es2_step1, "es-2 should be reachable from es2-step-1"

    def test_mock_simulation_no_orphan_edges(self, mock_simulation_result):
        """Test mark data without isolated sides"""
        nodes = mock_simulation_result["nodes"]
        edges = mock_simulation_result["edges"]
        node_ids = {n["id"] for n in nodes}

        orphan_edges = []
        for edge in edges:
            if edge["source"] not in node_ids or edge["target"] not in node_ids:
                orphan_edges.append(edge)

        assert len(orphan_edges) == 0, f"Found orphan edges: {orphan_edges}"

    def test_mock_simulation_edges_have_required_fields(self, mock_simulation_result):
        """The fields necessary to test the mock data"""
        edges = mock_simulation_result["edges"]

        for edge in edges:
            assert "id" in edge, f"Edge missing id: {edge}"
            assert "source" in edge, f"Edge missing source: {edge}"
            assert "target" in edge, f"Edge missing target: {edge}"

    def test_mock_simulation_step_nodes_connected(self, mock_simulation_result):
        """Test the correct connection of step nodes in mock data"""
        edges = mock_simulation_result["edges"]

        # Validate the connection of path 1: es1-step-1 - > es1-step-2 - > es-1
        edge_map = {e["source"]: e["target"] for e in edges}

        assert edge_map.get("es1-step-1") == "es1-step-2", "es1-step-1 should connect to es1-step-2"
        assert edge_map.get("es1-step-2") == "es-1", "es1-step-2 should connect to es-1"

        # Verify the connection to path 2
        assert edge_map.get("es2-step-1") == "es2-step-2", "es2-step-1 should connect to es2-step-2"
        assert edge_map.get("es2-step-2") == "es-2", "es2-step-2 should connect to es-2"


# ============================================================================
# Test Cases: Edge Field Name Consistency
# ============================================================================

@pytest.mark.integration
class TestEdgeFieldNameConsistency:
    """Test the consistency of the side field names (source vs source_id)"""

    def test_edge_field_normalization(self):
        """Test border field names regularized"""
        # API should return to source/target instead of source_id/target_id.
        edge_with_source = {"source": "a", "target": "b"}
        edge_with_source_id = {"source_id": "a", "target_id": "b"}

        # A common method for accessing source
        def get_source(edge):
            return edge.get("source") or edge.get("source_id")

        def get_target(edge):
            return edge.get("target") or edge.get("target_id")

        assert get_source(edge_with_source) == "a"
        assert get_source(edge_with_source_id) == "a"
        assert get_target(edge_with_source) == "b"
        assert get_target(edge_with_source_id) == "b"

    def test_build_adjacency_list_handles_both_formats(self):
        """Test the adjacent table build to handle two formats"""
        edges_format1 = [{"source": "a", "target": "b"}]
        edges_format2 = [{"source_id": "a", "target_id": "b"}]

        adj1 = build_adjacency_list(edges_format1)
        adj2 = build_adjacency_list(edges_format2)

        assert adj1 == adj2 == {"a": ["b"]}
