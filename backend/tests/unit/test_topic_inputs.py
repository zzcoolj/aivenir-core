"""Harmonize topic preservation, responsiveness and migration of existing data; no external model is called."""
import importlib.util
from pathlib import Path
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text, inspect
import pytest
from app.db import models
from app.models.project import ProjectCreate
from app.models.linear_reasoning import LinearConfigCreate
from app.routers.linear import _get_or_create_linear_config
from app.services.reality_watcher_service import RealityWatcherService


@pytest.mark.parametrize('field', ['topic', 'public_topic'])
def test_project_input_saves_canonical_topic(client, test_db, field):
    response=client.post('/api/projects',json={'name':'Input topic','context':'Background',
        'reasoning_mode':'linear','is_public_info_mode':True,field:'新品发布'})
    assert response.status_code==201
    project_id=response.json()['id']
    cfg=test_db.query(models.LinearSimulationConfig).filter_by(project_id=project_id).one()
    assert cfg.topic=='新品发布'
    for endpoint in ['status','graph']:
        result=client.get(f'/api/projects/{project_id}/linear/{endpoint}')
        assert result.status_code==200
        assert result.json()['config']['topic']=='新品发布'
        assert result.json()['config']['is_public_info_mode'] is True
        assert 'public_topic' not in result.json()['config']
    result=client.put(f'/api/projects/{project_id}/linear/config',json={'max_total_steps':12})
    assert result.status_code==200 and result.json()['topic']=='新品发布'


@pytest.mark.parametrize('schema', [ProjectCreate,LinearConfigCreate])
def test_topic_schema_has_one_output_field_and_legacy_input_alias(schema):
    extra={'name':'Name','context':'Context','reasoning_mode':'linear'} if schema==ProjectCreate else {}
    data=schema(**extra,public_topic='Legacy topic')
    assert data.topic=='Legacy topic'
    assert data.model_dump()['topic']=='Legacy topic' and 'public_topic' not in data.model_dump()
    assert 'topic' in schema.model_json_schema()['properties']
    assert 'public_topic' not in schema.model_json_schema()['properties']


def test_linear_config_initialization_uses_canonical_topic(test_db):
    project=models.Project(name='Name',context='Context',reasoning_mode='linear')
    test_db.add(project);test_db.commit()
    cfg=_get_or_create_linear_config(test_db,project.id,config=LinearConfigCreate(topic='Launch'))
    assert cfg.topic=='Launch'


def test_watcher_query_keeps_current_behavior_without_reading_topic(test_db):
    project=models.Project(name='Name',context='Context',reasoning_mode='linear')
    test_db.add(project);test_db.commit()
    test_db.add(models.LinearSimulationConfig(project_id=project.id,topic='Stored topic'))
    test_db.commit()
    service=RealityWatcherService.__new__(RealityWatcherService)
    config=models.RealityWatcherConfig(project_id=project.id)
    assert service._build_search_query(project,[{'label':'Frontier event'}],config)=='Frontier event'
    config.search_keywords='["custom", "query"]'
    assert service._build_search_query(project,[],config)=='custom query'


def test_topic_migration_round_trip_preserves_data_and_indexes(tmp_path):
    path=Path(__file__).resolve().parents[2]/'alembic/versions/d4c79a0b61f2_rename_public_topic_to_topic.py'
    spec=importlib.util.spec_from_file_location('topic_migration',path)
    revision=importlib.util.module_from_spec(spec);spec.loader.exec_module(revision)
    engine=create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    with engine.begin() as conn:
        conn.execute(text('CREATE TABLE linear_simulation_configs (id TEXT PRIMARY KEY, project_id TEXT UNIQUE, public_topic TEXT, current_frontier TEXT, created_at TEXT)'))
        conn.execute(text('CREATE INDEX ix_linear_project ON linear_simulation_configs (project_id)'))
        rows=[{'id':'a','project':'p1','topic':'发布 🚀','frontier':'["node"]','created':'2026-01-01'},
              {'id':'b','project':'p2','topic':None,'frontier':'[]','created':'2026-01-02'}]
        conn.execute(text('INSERT INTO linear_simulation_configs VALUES (:id,:project,:topic,:frontier,:created)'),rows)
        before=conn.execute(text('SELECT * FROM linear_simulation_configs ORDER BY id')).fetchall()
        with Operations.context(MigrationContext.configure(conn)):revision.upgrade()
        assert [col['name'] for col in inspect(conn).get_columns('linear_simulation_configs')]==['id','project_id','topic','current_frontier','created_at']
        assert conn.execute(text('SELECT * FROM linear_simulation_configs ORDER BY id')).fetchall()==before
        assert inspect(conn).get_indexes('linear_simulation_configs')[0]['name']=='ix_linear_project'
        with Operations.context(MigrationContext.configure(conn)):revision.downgrade()
        assert conn.execute(text('SELECT * FROM linear_simulation_configs ORDER BY id')).fetchall()==before
        assert 'public_topic' in [col['name'] for col in inspect(conn).get_columns('linear_simulation_configs')]
