"""
Create a logical module test while creating

Test the correctness of the functions _build_graph_from_paths and _remap_path_step_ids,
Make sure that the creation logic of the side is clear and validates the underlying causes of "connected error".
"""

import pytest
import sys
import os

# Add app directory to Python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from app.services.langgraph_service import _build_graph_from_paths, _remap_path_step_ids


# ============================================================================
# Test Fixtures
# ============================================================================

@pytest.fixture
def single_path_single_end_state():
    """One-way single final test data"""
    end_states = [
        {"id": "es-1", "label": "终局A", "description": "描述A", "probability": 1.0}
    ]
    paths = [
        {
            "id": "path-1",
            "end_state_id": "es-1",
            "steps": [
                {"id": "step-1-1", "label": "步骤1", "description": "描述1", "step_number": 1, "probability": 0.8},
                {"id": "step-1-2", "label": "步骤2", "description": "描述2", "step_number": 2, "probability": 0.7},
            ]
        }
    ]
    return end_states, paths


@pytest.fixture
def multi_path_multi_end_state():
    """Multi-route multi-end test data"""
    end_states = [
        {"id": "es-1", "label": "终局A", "description": "描述A", "probability": 0.6},
        {"id": "es-2", "label": "终局B", "description": "描述B", "probability": 0.4},
    ]
    paths = [
        {
            "id": "path-1",
            "end_state_id": "es-1",
            "steps": [
                {"id": "es1-step-1-1", "label": "步骤1A", "step_number": 1, "probability": 0.9},
                {"id": "es1-step-1-2", "label": "步骤2A", "step_number": 2, "probability": 0.8},
            ]
        },
        {
            "id": "path-2",
            "end_state_id": "es-2",
            "steps": [
                {"id": "es2-step-2-1", "label": "步骤1B", "step_number": 1, "probability": 0.85},
                {"id": "es2-step-2-2", "label": "步骤2B", "step_number": 2, "probability": 0.75},
            ]
        },
    ]
    return end_states, paths


@pytest.fixture
def empty_paths():
    """Empty Path Test Data"""
    end_states = [{"id": "es-1", "label": "终局", "probability": 1.0}]
    paths = []
    return end_states, paths


@pytest.fixture
def single_step_path():
    """Single-step path test data"""
    end_states = [{"id": "es-1", "label": "终局", "probability": 1.0}]
    paths = [
        {
            "id": "path-1",
            "end_state_id": "es-1",
            "steps": [
                {"id": "step-1", "label": "唯一步骤", "step_number": 1, "probability": 0.9}
            ]
        }
    ]
    return end_states, paths


@pytest.fixture
def shared_nodes_paths():
    """Multipaths for sharing nodes (simulated consolidated situation)"""
    end_states = [
        {"id": "es-1", "label": "终局A", "probability": 0.5},
        {"id": "es-2", "label": "终局B", "probability": 0.5},
    ]
    # Two paths share the first step
    paths = [
        {
            "id": "path-1",
            "end_state_id": "es-1",
            "steps": [
                {"id": "shared-step-1", "label": "共享步骤", "step_number": 1, "probability": 0.9},
                {"id": "step-1-2", "label": "步骤A2", "step_number": 2, "probability": 0.8},
            ]
        },
        {
            "id": "path-2",
            "end_state_id": "es-2",
            "steps": [
                {"id": "shared-step-1", "label": "共享步骤", "step_number": 1, "probability": 0.9},  # the same ID
                {"id": "step-2-2", "label": "步骤B2", "step_number": 2, "probability": 0.7},
            ]
        },
    ]
    return end_states, paths


# ============================================================================
# Test Cases: _build_graph_from_paths
# ============================================================================

class TestBuildGraphFromPaths:
    """Test _build_graph_from_paths function"""

    def test_single_path_creates_correct_edges(self, single_path_single_end_state):
        """For a single path, the correct edge connections should be created: step1 -> step2 -> end_state."""
        end_states, paths = single_path_single_end_state

        nodes, edges = _build_graph_from_paths(paths, end_states)

        # Number of validated nodes: 1 starting point + 1 final + 2 steps = 4 nodes
        step_nodes = [n for n in nodes if n["node_type"] == "step"]
        end_state_nodes = [n for n in nodes if n["node_type"] == "end_state"]
        assert len(step_nodes) == 2, f"Expected 2 step nodes, got {len(step_nodes)}"
        assert len(end_state_nodes) == 1, f"Expected 1 end_state node, got {len(end_state_nodes)}"

        # Verification edge count: initial -> step1 -> step2 -> end_state = 3 edges.
        assert len(edges) == 3, f"Expected 3 edges, got {len(edges)}"

        # Validation of border connections
        node_ids = {n["id"] for n in nodes}
        for edge in edges:
            assert edge["source"] in node_ids, f"Edge source {edge['source']} not in nodes"
            assert edge["target"] in node_ids, f"Edge target {edge['target']} not in nodes"

    def test_edge_chain_is_correct(self, single_path_single_end_state):
        """Validation edges form the correct chain: step-1 - > step-1 - > es-1"""
        end_states, paths = single_path_single_end_state

        nodes, edges = _build_graph_from_paths(paths, end_states)

        # Map of Build Sides
        edge_map = {e["source"]: e["target"] for e in edges}

        # Certification chain: initial - > step-1-1 - > step-1-2 - > es-1
        assert edge_map.get("initial") == "step-1-1", "initial should connect to step-1-1"
        assert edge_map.get("step-1-1") == "step-1-2", "step-1-1 should connect to step-1-2"
        assert edge_map.get("step-1-2") == "es-1", "step-1-2 should connect to es-1"

    def test_multi_path_edges_point_to_correct_end_states(self, multi_path_multi_end_state):
        """Multi-path sides should be correctly connected to each other's end."""
        end_states, paths = multi_path_multi_end_state

        nodes, edges = _build_graph_from_paths(paths, end_states)

        # Verify final node exists
        end_state_ids = {es["id"] for es in end_states}
        end_state_node_ids = {n["id"] for n in nodes if n["node_type"] == "end_state"}
        assert end_state_ids == end_state_node_ids, "All end states should have corresponding nodes"

        # Verify that the last step of each path is connected to the right end
        # Path 1: es1-step-1-2 - > es-1
        # Path 2: es2-step-2 -> es-2
        edges_to_end_states = [e for e in edges if e["target"] in end_state_ids]
        assert len(edges_to_end_states) == 2, f"Expected 2 edges to end states, got {len(edges_to_end_states)}"

        edge_targets = {e["source"]: e["target"] for e in edges_to_end_states}
        assert edge_targets.get("es1-step-1-2") == "es-1", "Path 1 should connect to es-1"
        assert edge_targets.get("es2-step-2-2") == "es-2", "Path 2 should connect to es-2"

    def test_empty_paths_keeps_canonical_initial_and_end_state_nodes(self, empty_paths):
        """The empty path still retains the starting point of the normative chart, but does not create sides."""
        end_states, paths = empty_paths

        nodes, edges = _build_graph_from_paths(paths, end_states)

        assert len(nodes) == 2, f"Expected initial and end_state nodes, got {len(nodes)}"
        assert {node["node_type"] for node in nodes} == {"initial", "end_state"}
        assert len(edges) == 0, f"Expected 0 edges, got {len(edges)}"

    def test_single_step_path(self, single_step_path):
        """A single-step path should create two edges: initial -> step -> end_state."""
        end_states, paths = single_step_path

        nodes, edges = _build_graph_from_paths(paths, end_states)

        assert len(nodes) == 3, f"Expected 3 nodes, got {len(nodes)}"
        assert len(edges) == 2, f"Expected 2 edges, got {len(edges)}"

        # Verify side connection step -> end_state
        edge_pairs = {(edge["source"], edge["target"]) for edge in edges}
        assert edge_pairs == {("initial", "step-1"), ("step-1", "es-1")}

    def test_no_duplicate_edges(self, multi_path_multi_end_state):
        """Do not create repeat edges"""
        end_states, paths = multi_path_multi_end_state

        nodes, edges = _build_graph_from_paths(paths, end_states)

        # Checking the side of a unique character.
        edge_pairs = [(e["source"], e["target"]) for e in edges]
        assert len(edge_pairs) == len(set(edge_pairs)), "Found duplicate edges"

    def test_shared_nodes_no_duplicate_edges(self, shared_nodes_paths):
        """Do not create duplicate edges when sharing nodes"""
        end_states, paths = shared_nodes_paths

        nodes, edges = _build_graph_from_paths(paths, end_states)

        # Share nodes should only appear once
        node_ids = [n["id"] for n in nodes]
        assert node_ids.count("shared-step-1") == 1, "Shared node should appear only once"

        # I'm not gonna repeat it.
        edge_pairs = [(e["source"], e["target"]) for e in edges]
        assert len(edge_pairs) == len(set(edge_pairs)), "Found duplicate edges"

        # Verify two sides from shared nodes (to two different follow-up points)
        outgoing_from_shared = [e for e in edges if e["source"] == "shared-step-1"]
        assert len(outgoing_from_shared) == 2, f"Shared node should have 2 outgoing edges, got {len(outgoing_from_shared)}"

    def test_all_edges_have_required_fields(self, single_path_single_end_state):
        """All sides should have the necessary fields"""
        end_states, paths = single_path_single_end_state

        nodes, edges = _build_graph_from_paths(paths, end_states)

        required_fields = ["id", "source", "target"]
        for edge in edges:
            for field in required_fields:
                assert field in edge, f"Edge missing required field: {field}"

            # Authentication field is not empty
            assert edge["id"], "Edge id should not be empty"
            assert edge["source"], "Edge source should not be empty"
            assert edge["target"], "Edge target should not be empty"

    def test_all_nodes_have_required_fields(self, single_path_single_end_state):
        """All nodes should have the necessary fields"""
        end_states, paths = single_path_single_end_state

        nodes, edges = _build_graph_from_paths(paths, end_states)

        required_fields = ["id", "label", "node_type"]
        for node in nodes:
            for field in required_fields:
                assert field in node, f"Node missing required field: {field}"


# ============================================================================
# Test Cases: _remap_path_step_ids
# ============================================================================

class TestIdRemapping:
    """Test _remap_path_step_ids function"""

    def test_remap_adds_prefix_old_format(self):
        """Old format end_state_id should be added with the correct prefix."""
        paths = [
            {
                "id": "path-1",
                "steps": [
                    {"id": "step-1-1", "label": "步骤1"},
                    {"id": "step-1-2", "label": "步骤2"},
                ]
            }
        ]

        _remap_path_step_ids(paths, "end-state-1")

        # Verification ID has been remapped.
        assert paths[0]["steps"][0]["id"] == "es1-step-1-1"
        assert paths[0]["steps"][1]["id"] == "es1-step-1-2"
        assert paths[0]["id"] == "es1-path-1"

    def test_remap_adds_prefix_uuid_format(self):
        """UUID The end_state_id format should be correctly handled."""
        paths = [
            {
                "id": "path-1",
                "steps": [
                    {"id": "step-1-1", "label": "步骤1"},
                ]
            }
        ]

        uuid_id = "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
        _remap_path_step_ids(paths, uuid_id)

        # Verify UUID prefix format (take the first 8 characters)
        assert paths[0]["steps"][0]["id"].startswith("es-a1b2c3d4-")
        assert paths[0]["end_state_id"] == uuid_id

    def test_remap_updates_dependencies(self):
        """Remagnation should update depentencies references"""
        paths = [
            {
                "id": "path-1",
                "steps": [
                    {"id": "step-1-1", "label": "步骤1", "dependencies": []},
                    {"id": "step-1-2", "label": "步骤2", "dependencies": ["step-1-1"]},
                    {"id": "step-1-3", "label": "步骤3", "dependencies": ["step-1-1", "step-1-2"]},
                ]
            }
        ]

        _remap_path_step_ids(paths, "end-state-1")

        # Validates depentencies are also updated
        step2_deps = paths[0]["steps"][1]["dependencies"]
        assert len(step2_deps) == 1
        assert step2_deps[0] == "es1-step-1-1"

        step3_deps = paths[0]["steps"][2]["dependencies"]
        assert len(step3_deps) == 2
        assert "es1-step-1-1" in step3_deps
        assert "es1-step-1-2" in step3_deps

    def test_remap_sets_end_state_id(self):
        """The remapping should set end_state_id to the path."""
        paths = [
            {
                "id": "path-1",
                "steps": [{"id": "step-1", "label": "步骤1"}]
            }
        ]

        _remap_path_step_ids(paths, "test-end-state-id")

        assert paths[0]["end_state_id"] == "test-end-state-id"

    def test_remap_multiple_paths(self):
        """Multiple paths should be correctly removed."""
        paths = [
            {
                "id": "path-1",
                "steps": [{"id": "step-1-1", "label": "步骤1A"}]
            },
            {
                "id": "path-2",
                "steps": [{"id": "step-2-1", "label": "步骤1B"}]
            }
        ]

        _remap_path_step_ids(paths, "end-state-1")

        # Both paths should use the same prefix.
        assert paths[0]["steps"][0]["id"] == "es1-step-1-1"
        assert paths[1]["steps"][0]["id"] == "es1-step-2-1"


# ============================================================================
# Test Cases: Edge Reference Integrity
# ============================================================================

class TestEdgeReferenceIntegrity:
    """All the nodes cited by test margin exist"""

    def test_all_edge_sources_exist(self, multi_path_multi_end_state):
        """All sides should point to the node."""
        end_states, paths = multi_path_multi_end_state

        nodes, edges = _build_graph_from_paths(paths, end_states)
        node_ids = {n["id"] for n in nodes}

        for edge in edges:
            assert edge["source"] in node_ids, f"Edge source {edge['source']} not found in nodes"

    def test_all_edge_targets_exist(self, multi_path_multi_end_state):
        """The target on all sides should point to the node that exists."""
        end_states, paths = multi_path_multi_end_state

        nodes, edges = _build_graph_from_paths(paths, end_states)
        node_ids = {n["id"] for n in nodes}

        for edge in edges:
            assert edge["target"] in node_ids, f"Edge target {edge['target']} not found in nodes"

    def test_no_self_loops(self, multi_path_multi_end_state):
        """There should be no ring (source = target)"""
        end_states, paths = multi_path_multi_end_state

        nodes, edges = _build_graph_from_paths(paths, end_states)

        for edge in edges:
            # Unless it is the edge marked as cycle_edge.
            if not edge.get("is_cycle_edge"):
                assert edge["source"] != edge["target"], f"Self-loop found: {edge}"


# ============================================================================
# Test Cases: Node Properties
# ============================================================================

class TestNodeProperties:
    """Test the correctness of node properties"""

    def test_step_nodes_have_end_state_id(self, single_path_single_end_state):
        """The step nodes should be associated with the correct end_state_id."""
        end_states, paths = single_path_single_end_state

        nodes, edges = _build_graph_from_paths(paths, end_states)

        step_nodes = [n for n in nodes if n["node_type"] == "step"]
        for node in step_nodes:
            assert "end_state_id" in node, "Step node should have end_state_id"
            assert node["end_state_id"] == "es-1", f"Step node should be associated with es-1"

    def test_end_state_nodes_have_correct_type(self, multi_path_multi_end_state):
        """The final node should have the correct node_type."""
        end_states, paths = multi_path_multi_end_state

        nodes, edges = _build_graph_from_paths(paths, end_states)

        for es in end_states:
            matching_node = next((n for n in nodes if n["id"] == es["id"]), None)
            assert matching_node is not None, f"End state {es['id']} should have a node"
            assert matching_node["node_type"] == "end_state", "End state node should have type 'end_state'"
