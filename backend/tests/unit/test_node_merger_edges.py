"""
Remagnating cell test for node merge

Test the correctness of the edge mapping of the NodeMergerService._execute_merge function,
Ensures that references to the back of the merge node are correctly updated and do not have a self-ring or repeat side.
"""

import pytest
import sys
import os
import json
from unittest.mock import AsyncMock, Mock, patch

# Add app directory to Python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from app.services.node_merger_service import NodeMergerService, MergeGroup
from app.prompts.templates import PROMPT_MERGE_SIMILAR_NODES, render_prompt
from app.services.llm_service import LLMResponse


# ============================================================================
# Test Fixtures
# ============================================================================

@pytest.fixture
def node_merger_service():
    """Side heavy mapping only tests memory operations and does not initialize the real LLM client."""
    llm = Mock()
    llm.generate = AsyncMock(side_effect=AssertionError("边重映射测试不应调用 LLM"))
    with patch("app.services.node_merger_service.get_llm_service", return_value=llm):
        yield NodeMergerService()
    llm.generate.assert_not_called()


@pytest.fixture
def sample_nodes_for_merge():
    """Mergeable sample of nodes - two similar nodes"""
    return [
        {"id": "node-1", "label": "融资谈判", "description": "与投资人谈判", "node_type": "step", "reality_status": "pending"},
        {"id": "node-2", "label": "融资会谈", "description": "与投资人会谈", "node_type": "step", "reality_status": "pending"},  # Similar to Node-1
        {"id": "node-3", "label": "产品发布", "description": "发布产品", "node_type": "step", "reality_status": "pending"},
        {"id": "es-1", "label": "终局A", "description": "成功终局", "node_type": "end_state"},
    ]


@pytest.fixture
def sample_edges_for_merge():
    """- Node-1 and Node-2 have a side to node-3."""
    return [
        {"id": "edge-init-1", "source": "initial", "target": "node-1", "probability": 0.5},
        {"id": "edge-init-2", "source": "initial", "target": "node-2", "probability": 0.5},
        {"id": "edge-1-3", "source": "node-1", "target": "node-3", "probability": 0.8},
        {"id": "edge-2-3", "source": "node-2", "target": "node-3", "probability": 0.7},
        {"id": "edge-3-es1", "source": "node-3", "target": "es-1", "probability": 1.0},
    ]


@pytest.fixture
def merge_groups_1_2():
    """Merger group: Node-1 and Node-2 combined, node-1 represented"""
    return [
        MergeGroup(
            group_id="group-1",
            similar_node_ids=["node-1", "node-2"],
            similarity_reason="都是关于融资谈判",
            merged_node_label="融资谈判",
            merged_node_description="融资相关会议",
            representative_id="node-1",
            confidence=0.9,
        )
    ]


@pytest.fixture
def nodes_with_chain():
    """Node of the chain structure"""
    return [
        {"id": "initial", "label": "初始", "node_type": "initial"},
        {"id": "step-1", "label": "步骤1", "node_type": "step", "reality_status": "pending"},
        {"id": "step-2", "label": "步骤2", "node_type": "step", "reality_status": "pending"},
        {"id": "step-3", "label": "步骤3", "node_type": "step", "reality_status": "pending"},  # Similar to step-2
        {"id": "es-1", "label": "终局", "node_type": "end_state"},
    ]


@pytest.fixture
def edges_with_chain():
    """Chain Edge"""
    return [
        {"id": "edge-init-1", "source": "initial", "target": "step-1", "probability": 1.0},
        {"id": "edge-1-2", "source": "step-1", "target": "step-2", "probability": 0.9},
        {"id": "edge-1-3", "source": "step-1", "target": "step-3", "probability": 0.8},
        {"id": "edge-2-es1", "source": "step-2", "target": "es-1", "probability": 1.0},
        {"id": "edge-3-es1", "source": "step-3", "target": "es-1", "probability": 1.0},
    ]


@pytest.fixture
def merge_groups_2_3():
    """Merge groups: step-2 and step-3"""
    return [
        MergeGroup(
            group_id="group-1",
            similar_node_ids=["step-2", "step-3"],
            similarity_reason="相似步骤",
            merged_node_label="合并步骤",
            merged_node_description="合并描述",
            representative_id="step-2",
            confidence=0.85,
        )
    ]


@pytest.fixture
def nodes_with_happened():
    """Samples containing used nodes"""
    return [
        {"id": "node-1", "label": "步骤1", "node_type": "step", "reality_status": "happened"},
        {"id": "node-2", "label": "步骤2", "node_type": "step", "reality_status": "pending"},
        {"id": "node-3", "label": "步骤3", "node_type": "step", "reality_status": "pending"},
        {"id": "es-1", "label": "终局", "node_type": "end_state"},
    ]


# ============================================================================
# Test Cases: Basic Merge Functionality
# ============================================================================

class TestExecuteMergeBasic:
    """Test _execute_merge Basic functions of the function"""

    def test_merged_edges_point_to_representative(
        self,
        node_merger_service,
        sample_nodes_for_merge,
        sample_edges_for_merge,
        merge_groups_1_2,
    ):
        """The side after the merge should point to the representative node and no longer to the merged node"""
        # Add Initial Node
        nodes = [{"id": "initial", "label": "初始", "node_type": "initial"}] + sample_nodes_for_merge
        edges = sample_edges_for_merge

        result = node_merger_service._execute_merge(nodes, edges, merge_groups_1_2)

        new_edges = result["edges"]

        # Authentication does not point to the edge of the merged node-2
        for edge in new_edges:
            assert edge["source"] != "node-2", f"Edge should not have source='node-2': {edge}"
            assert edge["target"] != "node-2", f"Edge should not have target='node-2': {edge}"

        # Verify that the edge of the original node-2 is now pointing to node-1
        init_to_node1_edges = [e for e in new_edges if e["source"] == "initial" and e["target"] == "node-1"]
        assert len(init_to_node1_edges) >= 1, "There should be at least one edge from initial to node-1"

    def test_merged_node_removed_from_nodes_list(
        self,
        node_merger_service,
        sample_nodes_for_merge,
        sample_edges_for_merge,
        merge_groups_1_2,
    ):
        """The merged node (non-representative) should be removed from the list of nodes"""
        nodes = [{"id": "initial", "label": "初始", "node_type": "initial"}] + sample_nodes_for_merge
        edges = sample_edges_for_merge

        result = node_merger_service._execute_merge(nodes, edges, merge_groups_1_2)

        new_nodes = result["nodes"]
        node_ids = [n["id"] for n in new_nodes]

        # Node-1 should be retained (for nodes)
        assert "node-1" in node_ids, "Representative node-1 should be kept"

        # Node-2 should be removed
        assert "node-2" not in node_ids, "Merged node-2 should be removed"

    def test_no_duplicate_edges_after_merge(
        self,
        node_merger_service,
        sample_nodes_for_merge,
        sample_edges_for_merge,
        merge_groups_1_2,
    ):
        """There should be no repeat edges after merging (same source-target)"""
        nodes = [{"id": "initial", "label": "初始", "node_type": "initial"}] + sample_nodes_for_merge
        edges = sample_edges_for_merge

        result = node_merger_service._execute_merge(nodes, edges, merge_groups_1_2)

        new_edges = result["edges"]

        # Checking the side of a unique character.
        edge_pairs = [(e["source"], e["target"]) for e in new_edges]
        assert len(edge_pairs) == len(set(edge_pairs)), f"Found duplicate edges: {edge_pairs}"

    def test_no_self_loops_after_merge(
        self,
        node_merger_service,
        nodes_with_chain,
        edges_with_chain,
        merge_groups_2_3,
    ):
        """The merger should not result from the ring (source = target)"""
        result = node_merger_service._execute_merge(
            nodes_with_chain,
            edges_with_chain,
            merge_groups_2_3,
        )

        new_edges = result["edges"]

        # Verification has no self-loop (unless it is the edge marked with cycle_edge)
        for edge in new_edges:
            if not edge.get("is_cycle_edge"):
                assert edge["source"] != edge["target"], f"Self-loop found: {edge}"

    def test_shared_first_step_keeps_one_root_edge_and_provenance(self, node_merger_service):
        """A semantic shared first step becomes one real graph node, not an ID collision."""
        nodes = [
            {"id": "initial", "label": "当前状态", "node_type": "initial", "reality_status": "happened"},
            {"id": "a-1", "label": "完成尽调", "description": "投资人完成尽调", "node_type": "step", "step_number": 1, "path_id": "path-a", "end_state_id": "end-a", "reality_status": "pending"},
            {"id": "b-1", "label": "完成投资人尽调", "description": "投资人完成尽调", "node_type": "step", "step_number": 1, "path_id": "path-b", "end_state_id": "end-b", "reality_status": "pending"},
            {"id": "end-a", "label": "终局 A", "node_type": "end_state"},
            {"id": "end-b", "label": "终局 B", "node_type": "end_state"},
        ]
        edges = [
            {"id": "root-a", "source": "initial", "target": "a-1", "probability": 1.0},
            {"id": "root-b", "source": "initial", "target": "b-1", "probability": 1.0},
            {"id": "a-end", "source": "a-1", "target": "end-a", "probability": 1.0},
            {"id": "b-end", "source": "b-1", "target": "end-b", "probability": 1.0},
        ]
        group = MergeGroup(
            group_id="common-due-diligence",
            similar_node_ids=["a-1", "b-1"],
            similarity_reason="同一轮尽调",
            merged_node_label="完成投资人尽调",
            merged_node_description="投资人完成同一轮尽调",
            representative_id="a-1",
            confidence=0.95,
        )

        result = node_merger_service._execute_merge(nodes, edges, [group])

        root_edges = [edge for edge in result["edges"] if edge["source"] == "initial"]
        assert [(edge["source"], edge["target"]) for edge in root_edges] == [("initial", "a-1")]
        assert {edge["target"] for edge in result["edges"] if edge["source"] == "a-1"} == {"end-a", "end-b"}

        merged = next(node for node in result["nodes"] if node["id"] == "a-1")
        assert merged["path_id"] is None
        assert merged["end_state_id"] is None
        metadata = json.loads(merged["extra_data"])
        assert metadata["source_path_ids"] == ["path-a", "path-b"]
        assert metadata["source_end_state_ids"] == ["end-a", "end-b"]

    def test_validation_rejects_cross_layer_and_unknown_nodes(self, node_merger_service):
        candidates = [
            {"id": "first", "node_type": "step", "step_number": 1, "reality_status": "pending"},
            {"id": "second", "node_type": "step", "step_number": 2, "reality_status": "pending"},
        ]
        raw_groups = [
            {
                "group_id": "bad-layer",
                "similar_node_ids": ["first", "second"],
                "merged_node": {"representative_id": "first", "label": "x", "description": "x", "confidence": 0.9},
            },
            {
                "group_id": "bad-id",
                "similar_node_ids": ["first", "missing"],
                "merged_node": {"representative_id": "first", "label": "x", "description": "x", "confidence": 0.9},
            },
        ]

        accepted, rejected = node_merger_service._validate_merge_groups(raw_groups, candidates, 0.7)

        assert accepted == []
        assert len(rejected) == 2

    def test_merge_prompt_does_not_request_standalone_node_output(self):
        """A consolidated response to a complex chart should contain only real rewrite information."""
        prompt = render_prompt(
            PROMPT_MERGE_SIMILAR_NODES,
            nodes_json="[]",
            output_language="English",
        )

        assert '"standalone_nodes"' not in prompt
        assert "at most three high-confidence groups" in prompt
        assert "Different successors are allowed" in prompt
        assert "MANDATORY OUTPUT LANGUAGE: English" in prompt

    @pytest.mark.asyncio
    async def test_similarity_request_disables_reasoning(self, monkeypatch):
        """Merger judgement, like other structured generation, should not consume."""
        llm = Mock()
        llm.generate = AsyncMock(return_value=LLMResponse(
            content='{"merge_groups": [], "reasoning": "none"}',
            parsed_json={"merge_groups": [], "reasoning": "none"},
            success=True,
        ))
        llm.estimate_cost.return_value = 0.0
        merger = NodeMergerService(llm)
        monkeypatch.setattr(
            "app.services.node_merger_service.wait_for_rate_limit",
            AsyncMock(),
        )

        result = await merger._analyze_similarity(
            nodes=[{
                "id": "step-a",
                "node_type": "step",
                "step_number": 1,
                "label": "共同登记",
                "description": "登记",
            }],
            edges=[],
            graph_nodes=[{
                "id": "step-a",
                "node_type": "step",
                "step_number": 1,
                "label": "共同登记",
                "description": "登记",
            }],
            output_language="French",
        )

        assert result["success"]
        assert llm.generate.await_args.kwargs["reasoning"] == {"enabled": False}
        assert "MANDATORY OUTPUT LANGUAGE: French" in llm.generate.await_args.args[0]

    @pytest.mark.asyncio
    async def test_similarity_retries_once_with_short_candidates_after_length_error(self, monkeypatch):
        """A provider truncation retries once rather than silently skipping merge."""
        llm = Mock()
        llm.generate = AsyncMock(side_effect=[
            LLMResponse(content="", success=False, error="OpenRouter response incomplete: length"),
            LLMResponse(
                content='{"merge_groups": []}',
                parsed_json={"merge_groups": []},
                success=True,
            ),
        ])
        llm.estimate_cost.return_value = 0.0
        merger = NodeMergerService(llm)
        monkeypatch.setattr(
            "app.services.node_merger_service.wait_for_rate_limit",
            AsyncMock(),
        )
        nodes = [{
            "id": "step-a",
            "node_type": "step",
            "step_number": 1,
            "label": "A" * 300,
            "description": "B" * 800,
            "extra_data": "C" * 800,
        }, {
            "id": "step-b",
            "node_type": "step",
            "step_number": 1,
            "label": "another event",
            "description": "another description",
        }]

        result = await merger._analyze_similarity(nodes, [], nodes)

        assert result["success"]
        assert llm.generate.await_count == 2
        retry_prompt = llm.generate.await_args_list[1].args[0]
        assert "extra_data" not in retry_prompt
        assert "B" * 400 not in retry_prompt
        assert llm.generate.await_args_list[1].kwargs["max_tokens"] == 1024


# ============================================================================
# Test Cases: Edge Remapping Count
# ============================================================================

class TestEdgeRemappingCount:
    """Test margin rememing count"""

    def test_edges_remapped_count_correct(
        self,
        node_merger_service,
        sample_nodes_for_merge,
        sample_edges_for_merge,
        merge_groups_1_2,
    ):
        """edges_remapped The counting should be correct."""
        nodes = [{"id": "initial", "label": "初始", "node_type": "initial"}] + sample_nodes_for_merge
        edges = sample_edges_for_merge

        result = node_merger_service._execute_merge(nodes, edges, merge_groups_1_2)

        # Edge-init-2: source "initial" unchanged, target from "node-2" to "node-1"
        # Edge-2-3: source from "node-2" to "node-1"
        # So it should be remixed by 2 sides
        assert result["edges_remapped"] == 2, f"Expected 2 remapped edges, got {result['edges_remapped']}"


# ============================================================================
# Test Cases: Happened Node Protection
# ============================================================================

class TestHappenedNodeProtection:
    """Test happened node protection"""

    def test_happened_node_not_merged(
        self,
        node_merger_service,
        nodes_with_happened,
    ):
        """The node of the current status should not be merged"""
        edges = [
            {"id": "edge-1-2", "source": "node-1", "target": "node-2"},
            {"id": "edge-2-es1", "source": "node-2", "target": "es-1"},
        ]

        # Try to merge node-1 (happened) and node-2 (pending)
        merge_groups = [
            MergeGroup(
                group_id="group-1",
                similar_node_ids=["node-1", "node-2"],
                similarity_reason="测试",
                merged_node_label="合并",
                merged_node_description="描述",
                representative_id="node-1",
                confidence=0.9,
            )
        ]

        result = node_merger_service._execute_merge(nodes_with_happened, edges, merge_groups)

        new_node_ids = [n["id"] for n in result["nodes"]]

        # Node-1 is happened, should not participate in the merger and should be retained
        assert "node-1" in new_node_ids, "Happened node-1 should be kept"

        # Node-2 is pending, but node-1 is happening.
        # According to the implementation logic, _execute_merge will skip the merging of the happened node.


# ============================================================================
# Test Cases: Edge Field Consistency
# ============================================================================

class TestEdgeFieldConsistency:
    """Test border field consistency"""

    def test_edges_use_source_target_fields(
        self,
        node_merger_service,
        sample_nodes_for_merge,
        sample_edges_for_merge,
        merge_groups_1_2,
    ):
        """The merged side should use the source/target field instead of source_id/target_id."""
        nodes = [{"id": "initial", "label": "初始", "node_type": "initial"}] + sample_nodes_for_merge

        result = node_merger_service._execute_merge(nodes, sample_edges_for_merge, merge_groups_1_2)

        for edge in result["edges"]:
            assert "source" in edge, f"Edge should have 'source' field: {edge}"
            assert "target" in edge, f"Edge should have 'target' field: {edge}"
            # There should be no old fields
            assert "source_id" not in edge, f"Edge should not have 'source_id' field: {edge}"
            assert "target_id" not in edge, f"Edge should not have 'target_id' field: {edge}"

    def test_handles_source_id_format(self, node_merger_service):
        """Testing processing the input edge with the source_id/target_id format"""
        nodes = [
            {"id": "node-1", "label": "步骤1", "node_type": "step", "reality_status": "pending"},
            {"id": "node-2", "label": "步骤2", "node_type": "step", "reality_status": "pending"},
            {"id": "es-1", "label": "终局", "node_type": "end_state"},
        ]

        # Using the source_id/target_id format
        edges = [
            {"id": "edge-1", "source_id": "node-1", "target_id": "node-2"},
            {"id": "edge-2", "source_id": "node-2", "target_id": "es-1"},
        ]

        merge_groups = [
            MergeGroup(
                group_id="group-1",
                similar_node_ids=["node-1", "node-2"],
                similarity_reason="测试",
                merged_node_label="合并",
                merged_node_description="描述",
                representative_id="node-1",
                confidence=0.9,
            )
        ]

        result = node_merger_service._execute_merge(nodes, edges, merge_groups)

        # The output side should use the source/target format.
        for edge in result["edges"]:
            assert "source" in edge
            assert "target" in edge


# ============================================================================
# Test Cases: All Edges Valid After Merge
# ============================================================================

class TestEdgesValidAfterMerge:
    """All sides remain valid after the test merge."""

    def test_all_edge_sources_exist_after_merge(
        self,
        node_merger_service,
        sample_nodes_for_merge,
        sample_edges_for_merge,
        merge_groups_1_2,
    ):
        """All sides of the merger should point to existing nodes"""
        nodes = [{"id": "initial", "label": "初始", "node_type": "initial"}] + sample_nodes_for_merge

        result = node_merger_service._execute_merge(nodes, sample_edges_for_merge, merge_groups_1_2)

        node_ids = {n["id"] for n in result["nodes"]}

        for edge in result["edges"]:
            assert edge["source"] in node_ids, f"Edge source {edge['source']} not in nodes: {node_ids}"

    def test_all_edge_targets_exist_after_merge(
        self,
        node_merger_service,
        sample_nodes_for_merge,
        sample_edges_for_merge,
        merge_groups_1_2,
    ):
        """The combination should point to the existing node."""
        nodes = [{"id": "initial", "label": "初始", "node_type": "initial"}] + sample_nodes_for_merge

        result = node_merger_service._execute_merge(nodes, sample_edges_for_merge, merge_groups_1_2)

        node_ids = {n["id"] for n in result["nodes"]}

        for edge in result["edges"]:
            assert edge["target"] in node_ids, f"Edge target {edge['target']} not in nodes: {node_ids}"


# ============================================================================
# Test Cases: Representative Node Updates
# ============================================================================

class TestRepresentativeNodeUpdates:
    """Test for node update"""

    def test_representative_node_label_updated(
        self,
        node_merger_service,
        sample_nodes_for_merge,
        sample_edges_for_merge,
        merge_groups_1_2,
    ):
        """The label that represents the node should be updated to the merged label"""
        nodes = [{"id": "initial", "label": "初始", "node_type": "initial"}] + sample_nodes_for_merge

        result = node_merger_service._execute_merge(nodes, sample_edges_for_merge, merge_groups_1_2)

        # Found Representative Node
        representative = next(n for n in result["nodes"] if n["id"] == "node-1")

        # label should be updated
        assert representative["label"] == "融资谈判", f"Expected label '融资谈判', got '{representative['label']}'"

    def test_representative_node_has_merged_from_metadata(
        self,
        node_merger_service,
        sample_nodes_for_merge,
        sample_edges_for_merge,
        merge_groups_1_2,
    ):
        """The node representing should contain the merged_from metadata."""
        import json

        nodes = [{"id": "initial", "label": "初始", "node_type": "initial"}] + sample_nodes_for_merge

        result = node_merger_service._execute_merge(nodes, sample_edges_for_merge, merge_groups_1_2)

        # Found Representative Node
        representative = next(n for n in result["nodes"] if n["id"] == "node-1")

        # Analysis extra_data
        extra_data = json.loads(representative.get("extra_data", "{}"))

        assert "merged_from" in extra_data, "Representative should have merged_from metadata"
        assert set(extra_data["merged_from"]) == {"node-1", "node-2"}, "merged_from should contain original node IDs"
