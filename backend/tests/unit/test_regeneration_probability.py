import pytest

from app.services.langgraph_service import regenerate_from_reality_node


@pytest.mark.asyncio
async def test_single_remaining_end_state_is_updated_without_llm_call():
    state = {
        "project_id": "test-project",
        "context": "测试背景",
        "stakeholders": [],
        "reality_checkpoints": [{"node": {"label": "已发生节点"}}],
        "end_states": [{"id": "only-end-state", "label": "唯一终局", "probability": 0.42}],
        "excluded_end_state_ids": [],
        "excluded_node_ids": [],
        "all_nodes": {},
        "paths": [],
        "llm_calls": [],
        "errors": [],
    }

    result = await regenerate_from_reality_node(state)

    assert result["end_states"][0]["probability"] == 1.0
    assert result["llm_calls"] == []
    assert result["errors"] == []
