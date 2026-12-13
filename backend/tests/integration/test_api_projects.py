"""
Test project API endpoint
"""

import pytest
from fastapi.testclient import TestClient


@pytest.mark.integration
class TestProjectsAPI:
    """API related to the test project"""

    def test_create_project(self, client: TestClient, sample_project_data):
        """Test Create Items"""
        response = client.post("/api/projects", json=sample_project_data)

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == sample_project_data["name"]
        assert data["context"] == sample_project_data["context"]
        assert "id" in data
        assert "created_at" in data
        assert "updated_at" in data

    def test_create_project_without_stakeholders(self, client: TestClient):
        """Test creation projects (without stakeholders)"""
        project_data = {
            "name": "简单项目",
            "context": "无利益相关者的项目",
            "reasoning_mode": "end_state_first",
        }
        response = client.post("/api/projects", json=project_data)

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "简单项目"

    def test_create_project_invalid_name(self, client: TestClient):
        """Test Create Items (empty name)"""
        project_data = {
            "name": "",
            "context": "背景",
        }
        response = client.post("/api/projects", json=project_data)

        assert response.status_code == 422  # Validation error

    def test_create_project_invalid_context(self, client: TestClient):
        """Test creation items (empty background)"""
        project_data = {
            "name": "项目",
            "context": "",
        }
        response = client.post("/api/projects", json=project_data)

        assert response.status_code == 422  # Validation error

    def test_list_projects_empty(self, client: TestClient):
        """Test list items (empty list)"""
        response = client.get("/api/projects")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 0

    def test_list_projects_with_data(self, client: TestClient, sample_project_data):
        """Test list items (data available)"""
        # Create an item first
        client.post("/api/projects", json=sample_project_data)

        # List items
        response = client.get("/api/projects")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["name"] == sample_project_data["name"]

    def test_list_projects_pagination(self, client: TestClient):
        """Test list items (page break)"""
        # Create multiple projects
        for i in range(5):
            project_data = {
                "name": f"项目 {i}",
                "context": f"背景 {i}",
                "reasoning_mode": "end_state_first",
            }
            client.post("/api/projects", json=project_data)

        # Test Pages
        response = client.get("/api/projects?skip=0&limit=2")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2

        response = client.get("/api/projects?skip=2&limit=2")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2

    def test_get_project_by_id(self, client: TestClient, sample_project_data):
        """Test to get project details"""
        # Create items first
        create_response = client.post("/api/projects", json=sample_project_data)
        project_id = create_response.json()["id"]

        # Get project details
        response = client.get(f"/api/projects/{project_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == project_id
        assert data["name"] == sample_project_data["name"]
        assert data["context"] == sample_project_data["context"]
        assert "stakeholders" in data
        assert "end_states" in data
        assert "node_count" in data
        assert "edge_count" in data

    def test_get_project_not_found(self, client: TestClient):
        """Test to get items that do not exist"""
        response = client.get("/api/projects/nonexistent_id")

        assert response.status_code == 404

    def test_update_project(self, client: TestClient, sample_project_data):
        """Test Update Project"""
        # Create items first
        create_response = client.post("/api/projects", json=sample_project_data)
        project_id = create_response.json()["id"]

        # Update project
        update_data = {
            "name": "更新后的项目名称",
        }
        response = client.patch(f"/api/projects/{project_id}", json=update_data)

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "更新后的项目名称"
        assert data["context"] == sample_project_data["context"]  # No change

    def test_update_project_not_found(self, client: TestClient):
        """Test items where updates do not exist"""
        update_data = {
            "name": "新名称",
        }
        response = client.patch("/api/projects/nonexistent_id", json=update_data)

        assert response.status_code == 404

    def test_delete_project(self, client: TestClient, sample_project_data):
        """Test Delete Items"""
        # Create items first
        create_response = client.post("/api/projects", json=sample_project_data)
        project_id = create_response.json()["id"]

        # Delete the project
        response = client.delete(f"/api/projects/{project_id}")

        assert response.status_code == 204

        # Confirm deleted
        get_response = client.get(f"/api/projects/{project_id}")
        assert get_response.status_code == 404

    def test_delete_project_not_found(self, client: TestClient):
        """Test to delete items that do not exist"""
        response = client.delete("/api/projects/nonexistent_id")

        assert response.status_code == 404


@pytest.mark.integration
class TestProjectStakeholders:
    """Testing of project stakeholder functions"""

    def test_create_project_with_multiple_stakeholders(self, client: TestClient):
        """Testing to create multi-stakeholder projects"""
        project_data = {
            "name": "多利益相关者项目",
            "context": "背景",
            "reasoning_mode": "end_state_first",
            "stakeholders": [
                {
                    "name": "张三",
                    "leverage": 8,
                    "resistance": 3,
                    "relationship": 7,
                    "hidden_agenda": "议程1",
                },
                {
                    "name": "李四",
                    "leverage": 6,
                    "resistance": 5,
                    "relationship": 6,
                },
            ],
        }

        response = client.post("/api/projects", json=project_data)

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "多利益相关者项目"

        # Obtain details to identify stakeholders
        project_id = data["id"]
        detail_response = client.get(f"/api/projects/{project_id}")
        detail_data = detail_response.json()

        assert len(detail_data["stakeholders"]) == 2
        assert detail_data["stakeholders"][0]["name"] == "张三"
        assert detail_data["stakeholders"][1]["name"] == "李四"

    def test_stakeholder_with_invalid_leverage(self, client: TestClient):
        """Testing stakeholder influence beyond range"""
        project_data = {
            "name": "项目",
            "context": "背景",
            "stakeholders": [
                {
                    "name": "张三",
                    "leverage": 15,  # Beyond 0-10
                    "resistance": 5,
                    "relationship": 5,
                },
            ],
        }

        response = client.post("/api/projects", json=project_data)

        assert response.status_code == 422  # Validation error
