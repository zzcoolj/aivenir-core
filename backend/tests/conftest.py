"""
Pytest Configure and Share Fixtures
"""

import os
import sys
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

# Add app directory to Python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# Settings and Database engine create the database when importing.
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from app.db.base import Base, get_db
from main import app


# ============================================================================
# Database Fixtures
# ============================================================================

@pytest.fixture(scope="function")
def test_db() -> Generator[Session, None, None]:
    """
    Create a temporary test database
    Database sessions for each test function
    """
    # Use memory database
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    # Create all tables
    Base.metadata.create_all(bind=engine)

    # Create Session
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSessionLocal()

    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def client(test_db: Session) -> Generator[TestClient, None, None]:
    """
    FastAPI Test client
    Reliance on injection to test database
    """
    def override_get_db():
        try:
            yield test_db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as c:
        yield c

    app.dependency_overrides.clear()


# ============================================================================
# Mock Fixtures
# ============================================================================

@pytest.fixture
def mock_llm_response():
    """
    Simulate LLM response
    Avoid actual calling API and incur costs.
    """
    return {
        "end_states": [
            {
                "label": "成功终局",
                "description": "项目成功达成目标",
                "probability": 0.6,
                "desirability": 0.9,
                "time_to_reach": "6个月",
                "key_indicators": ["用户增长", "收入增加"],
            },
            {
                "label": "失败终局",
                "description": "项目未能达成目标",
                "probability": 0.4,
                "desirability": 0.1,
                "time_to_reach": "3个月",
                "key_indicators": ["用户流失", "收入下降"],
            },
        ],
        "paths": {
            "end_state_1": [
                {
                    "step_number": 1,
                    "description": "启动项目",
                    "probability": 0.9,
                },
            ],
        },
    }


@pytest.fixture
def sample_project_data():
    """
    Example Item Data
    """
    return {
        "name": "测试项目",
        "context": "这是一个测试项目的背景描述",
        "reasoning_mode": "end_state_first",
        "stakeholders": [
            {
                "name": "张三",
                "leverage": 8,
                "resistance": 3,
                "relationship": 7,
                "hidden_agenda": "希望快速盈利",
            },
        ],
    }


@pytest.fixture
def sample_mark_reality_data():
    """
    Example Realistic Tag Data
    """
    return {
        "outcome_type": "expected",
        "actual_outcome": "项目按计划进行",
        "user_notes": "进展顺利",
        "new_facts": ["团队士气高涨", "客户反馈积极"],
        "actual_date": "2026-01-07",
    }
