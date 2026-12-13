"""
Test the Pydantic model
"""

import pytest
from datetime import datetime
from pydantic import ValidationError

from app.models.project import (
    ProjectBase,
    ProjectCreate,
    ProjectUpdate,
    Project,
    ProjectDetail,
)
from app.models.stakeholder import StakeholderCreate, Stakeholder
from app.models.end_state import EndStateCreate, EndState


class TestProjectModels:
    """Test project model"""

    def test_project_base_valid(self):
        """Test valid project base data"""
        data = {
            "name": "测试项目",
            "context": "这是项目背景",
        }
        project = ProjectBase(**data)
        assert project.name == "测试项目"
        assert project.context == "这是项目背景"

    def test_project_base_empty_name(self):
        """Test empty project name should fail"""
        data = {
            "name": "",
            "context": "背景",
        }
        with pytest.raises(ValidationError):
            ProjectBase(**data)

    def test_project_base_empty_context(self):
        """Test empty background should fail"""
        data = {
            "name": "项目",
            "context": "",
        }
        with pytest.raises(ValidationError):
            ProjectBase(**data)

    def test_project_base_name_too_long(self):
        """The test project name should fail"""
        data = {
            "name": "A" * 201,  # More than 200 characters
            "context": "背景",
        }
        with pytest.raises(ValidationError):
            ProjectBase(**data)

    def test_project_create_with_stakeholders(self):
        """Test creation projects with stakeholders"""
        data = {
            "name": "测试项目",
            "context": "背景",
            "reasoning_mode": "end_state_first",
            "stakeholders": [
                {
                    "name": "张三",
                    "leverage": 8,
                    "resistance": 3,
                    "relationship": 7,
                    "hidden_agenda": "快速盈利",
                }
            ],
        }
        project = ProjectCreate(**data)
        assert len(project.stakeholders) == 1
        assert project.stakeholders[0].name == "张三"
        assert project.stakeholders[0].leverage == 8

    def test_project_create_empty_stakeholders(self):
        """Test creation project without stakeholders"""
        data = {
            "name": "测试项目",
            "context": "背景",
            "reasoning_mode": "end_state_first",
        }
        project = ProjectCreate(**data)
        assert len(project.stakeholders) == 0

    def test_project_update_partial(self):
        """Test Part Update Project"""
        # Update only name
        data = {"name": "新名称"}
        update = ProjectUpdate(**data)
        assert update.name == "新名称"
        assert update.context is None

        # Update background only
        data = {"context": "新背景"}
        update = ProjectUpdate(**data)
        assert update.name is None
        assert update.context == "新背景"

    def test_project_response(self):
        """Test project response model"""
        data = {
            "id": "proj_123",
            "name": "测试项目",
            "context": "背景",
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
        }
        project = Project(**data)
        assert project.id == "proj_123"
        assert project.name == "测试项目"

    def test_project_detail_with_relations(self):
        """Test project details model"""
        data = {
            "id": "proj_123",
            "name": "测试项目",
            "context": "背景",
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
            "stakeholders": [],
            "end_states": [],
            "node_count": 10,
            "edge_count": 15,
        }
        detail = ProjectDetail(**data)
        assert detail.node_count == 10
        assert detail.edge_count == 15


class TestStakeholderModels:
    """Testing of stakeholder models"""

    def test_stakeholder_create_valid(self):
        """Test effective stakeholder creation"""
        data = {
            "name": "李四",
            "leverage": 5,
            "resistance": 5,
            "relationship": 5,
        }
        stakeholder = StakeholderCreate(**data)
        assert stakeholder.name == "李四"
        assert stakeholder.leverage == 5
        assert stakeholder.hidden_agenda is None

    def test_stakeholder_leverage_range(self):
        """Test impact range validation"""
        # Min
        data = {
            "name": "测试",
            "leverage": 0,
            "resistance": 5,
            "relationship": 5,
        }
        stakeholder = StakeholderCreate(**data)
        assert stakeholder.leverage == 0

        # Maximum value
        data["leverage"] = 10
        stakeholder = StakeholderCreate(**data)
        assert stakeholder.leverage == 10

        # It's a failure to go beyond the range.
        data["leverage"] = 11
        with pytest.raises(ValidationError):
            StakeholderCreate(**data)

        data["leverage"] = -1
        with pytest.raises(ValidationError):
            StakeholderCreate(**data)

    def test_stakeholder_with_hidden_agenda(self):
        """Test stakeholders with hidden agendas"""
        data = {
            "name": "王五",
            "leverage": 7,
            "resistance": 6,
            "relationship": 8,
            "hidden_agenda": "希望获得更多资源",
        }
        stakeholder = StakeholderCreate(**data)
        assert stakeholder.hidden_agenda == "希望获得更多资源"


class TestEndStateModels:
    """Test Final Model"""

    def test_end_state_create_minimal(self):
        """Test Minimum Final Creation"""
        data = {
            "label": "成功终局",
            "description": "项目成功",
            "probability": 0.7,
        }
        end_state = EndStateCreate(**data)
        assert end_state.label == "成功终局"
        assert end_state.probability == 0.7

    def test_end_state_create_full(self):
        """Test Full Final Creation"""
        data = {
            "label": "成功终局",
            "description": "项目成功达成目标",
            "probability": 0.7,
            "desirability": 0.9,
            "time_to_reach": "6个月",
            "key_indicators": ["指标1", "指标2"],
            "stakeholder_favorability": {"张三": 0.8, "李四": 0.5},
        }
        end_state = EndStateCreate(**data)
        assert end_state.desirability == 0.9
        assert end_state.time_to_reach == "6个月"
        assert len(end_state.key_indicators) == 2
        assert end_state.stakeholder_favorability["张三"] == 0.8

    def test_end_state_probability_range(self):
        """Test probability range validation"""
        data = {
            "label": "终局",
            "description": "描述",
            "probability": 0.5,
        }

        # Effective scope
        end_state = EndStateCreate(**data)
        assert end_state.probability == 0.5

        # Boundary value
        data["probability"] = 0.0
        end_state = EndStateCreate(**data)
        assert end_state.probability == 0.0

        data["probability"] = 1.0
        end_state = EndStateCreate(**data)
        assert end_state.probability == 1.0

        # It's a failure to go beyond the range.
        data["probability"] = 1.1
        with pytest.raises(ValidationError):
            EndStateCreate(**data)

        data["probability"] = -0.1
        with pytest.raises(ValidationError):
            EndStateCreate(**data)

    def test_end_state_desirability_range(self):
        """Test aspiration range validation"""
        data = {
            "label": "终局",
            "description": "描述",
            "probability": 0.5,
            "desirability": 0.8,
        }

        # Valid value
        end_state = EndStateCreate(**data)
        assert end_state.desirability == 0.8

        # Beyond range
        data["desirability"] = 1.5
        with pytest.raises(ValidationError):
            EndStateCreate(**data)


@pytest.mark.unit
class TestModelIntegrity:
    """Test model integrity"""

    def test_all_models_importable(self):
        """Test all models to import"""
        from app.models.project import (
            ProjectBase,
            ProjectCreate,
            ProjectUpdate,
            Project,
            ProjectDetail,
            ProjectSummary,
        )
        from app.models.stakeholder import StakeholderCreate, Stakeholder
        from app.models.end_state import EndStateCreate, EndState

        # If we can get here, all models can be imported correctly.
        assert True

    def test_model_config(self):
        """Test Model Configuration"""
        # Test from_attributes configuration
        assert Project.model_config.get("from_attributes") == True
        assert Stakeholder.model_config.get("from_attributes") == True
        assert EndState.model_config.get("from_attributes") == True
