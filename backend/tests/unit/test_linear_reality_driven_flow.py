"""Linear reasoning must be a proven reality-driven regression test."""

import json
from types import SimpleNamespace

import pytest

from app.db import models
from app.routers import linear, simulation
from app.services.linear_reasoning_service import LinearReasoningService


class FakeLinearService:
    """Returns a defined candidate level without calling an external model."""

    def __init__(self):
        self.advance_calls = 0

    async def initialize(self, **_kwargs):
        return SimpleNamespace(
            success=True,
            nodes=[{
                "id": "initial-1",
                "label": "当前状态",
                "description": "已发生的现实",
                "node_type": "initial",
                "probability": 1.0,
                "reasoning_step": 0,
                "is_frontier": True,
                "reality_status": "happened",
            }],
            edges=[],
            current_frontier=["initial-1"],
            llm_calls=[],
            errors=[],
        )

    async def advance_one_step(self, **_kwargs):
        self.advance_calls += 1
        step_number = self.advance_calls
        source_id = "initial-1" if step_number == 1 else "candidate-1"
        return SimpleNamespace(
            success=True,
            step_number=step_number,
            new_nodes=[{
                "id": f"candidate-{step_number}",
                "label": f"第 {step_number} 层候选",
                "description": "待确认的预测",
                "node_type": "step",
                "probability": 0.6,
                "reasoning_step": step_number,
                "is_frontier": True,
                "reality_status": "pending",
            }],
            new_edges=[{
                "id": f"edge-{step_number}",
                "source_id": source_id,
                "target_id": f"candidate-{step_number}",
                "probability": 0.6,
            }],
            new_frontier=[f"candidate-{step_number}"],
            merged_count=0,
            llm_calls=[],
            errors=[],
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("context", "expected_label"),
    [
        ("Track a product launch and supplier response.", "Starting point"),
        ("跟踪产品发布和供应商响应。", "当前状态"),
        ("Suivre le lancement du produit avec les partenaires dans le marché.", "Point de départ"),
    ],
)
async def test_initial_node_uses_the_scenario_language(context, expected_label):
    service = LinearReasoningService.__new__(LinearReasoningService)

    result = await service.initialize("project-1", context)

    assert result.nodes[0]["label"] == expected_label


def _create_linear_project(client):
    response = client.post("/api/projects", json={
        "name": "线性现实驱动测试",
        "context": "测试初始现实生成候选",
        "reasoning_mode": "linear",
    })
    assert response.status_code == 201
    return response.json()["id"]


def test_start_generates_first_pending_candidates(client, test_db, monkeypatch):
    fake_service = FakeLinearService()
    monkeypatch.setattr(linear, "get_linear_reasoning_service", lambda: fake_service)
    project_id = _create_linear_project(client)

    response = client.post(
        f"/api/projects/{project_id}/linear/start",
        json={"config": {"max_total_steps": 3, "max_branches_per_step": 2, "merge_frequency": 0}},
    )

    assert response.status_code == 200
    graph = response.json()
    assert graph["current_step"] == 1
    assert graph["frontier_node_ids"] == ["candidate-1"]
    assert [node["reality_status"] for node in graph["nodes"]] == ["happened", "pending"]
    assert fake_service.advance_calls == 1

    status = client.get(f"/api/projects/{project_id}/linear/status")
    assert status.status_code == 200
    assert status.json()["can_advance"] is False

    versions = test_db.query(models.GraphVersion).filter_by(project_id=project_id).all()
    assert len(versions) == 1
    assert versions[0].snapshot_data


def test_status_handles_initialized_config_without_a_graph_version(client, test_db):
    """When creating a failed legacy configuration, the status interface should be readable rather than citing uninitiated snapshot variables."""
    project_id = _create_linear_project(client)
    test_db.add(models.LinearSimulationConfig(
        project_id=project_id,
        current_frontier=json.dumps(["candidate-that-was-not-saved"]),
    ))
    test_db.commit()

    response = client.get(f"/api/projects/{project_id}/linear/status")

    assert response.status_code == 200
    assert response.json()["total_nodes"] == 0
    assert response.json()["can_advance"] is False


def test_pending_frontier_cannot_bypass_reality_confirmation(client, monkeypatch):
    fake_service = FakeLinearService()
    monkeypatch.setattr(linear, "get_linear_reasoning_service", lambda: fake_service)
    project_id = _create_linear_project(client)

    started = client.post(
        f"/api/projects/{project_id}/linear/start",
        json={"config": {"merge_frequency": 0}},
    )
    assert started.status_code == 200

    response = client.post(f"/api/projects/{project_id}/linear/advance", json={"steps": 1})

    assert response.status_code == 400
    assert response.json()["message"] == "Mark a frontier candidate as happened before generating the next step."
    assert fake_service.advance_calls == 1


def test_confirmed_retry_creates_a_child_version(client, test_db, monkeypatch):
    fake_service = FakeLinearService()
    monkeypatch.setattr(linear, "get_linear_reasoning_service", lambda: fake_service)
    project_id = _create_linear_project(client)

    started = client.post(
        f"/api/projects/{project_id}/linear/start",
        json={"config": {"merge_frequency": 0}},
    )
    assert started.status_code == 200

    config = test_db.query(models.LinearSimulationConfig).filter_by(project_id=project_id).one()
    parent = test_db.query(models.GraphVersion).filter_by(project_id=project_id).one()
    parent_snapshot = json.loads(parent.snapshot_data)
    parent_snapshot["nodes"][1]["reality_status"] = "happened"
    parent_snapshot["nodes"][1]["is_frontier"] = True
    parent.snapshot_data = json.dumps(parent_snapshot)
    config.current_step = 1
    config.current_frontier = json.dumps(["candidate-1"])
    test_db.commit()

    response = client.post(f"/api/projects/{project_id}/linear/advance", json={"steps": 1})

    assert response.status_code == 200
    assert response.json()["step_number"] == 2
    assert fake_service.advance_calls == 2

    versions = test_db.query(models.GraphVersion).filter_by(project_id=project_id).order_by(
        models.GraphVersion.version_number
    ).all()
    assert len(versions) == 2
    assert versions[1].parent_version_id == parent.id
    assert "candidate-2" not in versions[0].snapshot_data
    assert "candidate-2" in versions[1].snapshot_data


def test_mark_reality_exposes_rate_limit_and_keeps_retry_available(client, test_db, monkeypatch):
    """429. No swallowing: reality should be preserved and the front end restored."""
    starter = FakeLinearService()
    monkeypatch.setattr(linear, "get_linear_reasoning_service", lambda: starter)
    project_id = _create_linear_project(client)
    started = client.post(
        f"/api/projects/{project_id}/linear/start",
        json={"config": {"max_total_steps": 3, "merge_frequency": 0}},
    )
    assert started.status_code == 200

    class RateLimitedService:
        async def advance_one_step(self, **_kwargs):
            return SimpleNamespace(
                success=False,
                errors=["Step generation failed: OpenRouter HTTP 429; not retried"],
            )

    monkeypatch.setattr(simulation, "get_linear_reasoning_service", lambda: RateLimitedService())
    marked = client.post(
        f"/api/projects/{project_id}/nodes/candidate-1/mark-reality",
        json={"outcome_type": "confirmed", "actual_outcome": "It happened."},
    )

    assert marked.status_code == 200
    body = marked.json()
    assert body["success"] is True
    assert body["auto_advanced"] is False
    assert body["auto_advance_status"] == "rate_limited"

    status = client.get(f"/api/projects/{project_id}/linear/status")
    assert status.status_code == 200
    assert status.json()["can_advance"] is True

    version = test_db.query(models.GraphVersion).filter_by(project_id=project_id).order_by(
        models.GraphVersion.version_number.desc()
    ).first()
    snapshot = json.loads(version.snapshot_data)
    candidate = next(node for node in snapshot["nodes"] if node["id"] == "candidate-1")
    assert candidate["reality_status"] == "happened"
