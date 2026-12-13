"""Publication reads stored graphs only; providers and writes are forbidden."""
import copy
import json
from datetime import datetime
from unittest.mock import AsyncMock
import pytest
from app.config import settings
from app.db import models
from tests.unit.test_kg_linear_flow import start, providers


@pytest.fixture
def published(client, test_db, providers, monkeypatch):
    pid, graph = start(client, providers)
    monkeypatch.setattr(settings, 'PUBLIC_LINEAR_CASES', {'release': pid})
    project = test_db.get(models.Project, pid)
    version = test_db.get(models.GraphVersion, project.current_version_id)
    snapshot = json.loads(version.snapshot_data)
    snapshot['private_debug'] = 'secret-debug'
    source = next(n for n in snapshot['knowledge_graph']['nodes'] if n['type']=='Evidence')
    source['content'] = 'private-full-body'
    source['review'] = {'prompt':'secret-review-prompt'}
    version.snapshot_data = json.dumps(snapshot)
    test_db.commit()
    providers.reset_mock()
    providers.side_effect = AssertionError('Public read invoked a model')
    return pid, version.id


def test_public_reads_do_not_call_models_or_write(client, test_db, published, providers, monkeypatch):
    pid, version_id = published
    monkeypatch.setattr(test_db, 'commit', lambda: pytest.fail('Public request committed data'))
    test_db.autoflush = False
    monkeypatch.setattr(test_db, 'flush', lambda *a, **k: pytest.fail('Public request flushed data'))
    for path in ('', '/release', '/release/versions', f'/release/versions/{version_id}', '/release/checks'):
        response = client.get('/api/public/linear-cases'+path)
        assert response.status_code == 200, response.text
        assert response.headers['cache-control'] == 'no-store'
        assert not any(secret in response.text for secret in ('private-full-body','secret-review-prompt','secret-debug','reasoning_basis','OPENROUTER'))
    data=client.get('/api/public/linear-cases/release').json()
    assert data['schema_version']==1
    assert data['selected_version']['id']==data['current_version']['id']==version_id
    assert data['knowledge_graph']['assertions'][0]['id']=='kg:r1'
    assert data['uncertainties'][0]['id']=='g1'
    assert data['reasoning_graph']['nodes'][0]['initial_state']['observations']
    assert data['watcher']['state']=='disabled'
    providers.assert_not_awaited()


def test_private_cases_and_mutations_are_inaccessible(client, published, monkeypatch):
    pid, _ = published
    assert client.get(f'/api/public/linear-cases/{pid}').status_code==404
    for method in ('post','put','patch','delete'):
        assert getattr(client,method)('/api/public/linear-cases/release').status_code==405
    assert client.post('/api/public/linear-cases/release/watcher/trigger').status_code==404
    monkeypatch.setattr(settings,'PUBLIC_LINEAR_CASES',{})
    assert client.get('/api/public/linear-cases').json()['cases']==[]
    assert client.get('/api/public/linear-cases/release').status_code==404


def test_history_only_current_ancestry_and_paginated(client, test_db, published):
    pid, first_id = published
    project=test_db.get(models.Project,pid);first=test_db.get(models.GraphVersion,first_id)
    def child(parent,number):
        row=models.GraphVersion(project_id=pid,tree_id=first.tree_id,tree_number=1,
            version_number=number,parent_version_id=parent,source='test',snapshot_data=first.snapshot_data)
        test_db.add(row);test_db.flush();return row
    hidden=child(first_id,2);second=child(first_id,3);third=child(second.id,4)
    project.current_version_id=third.id;test_db.commit()
    page=client.get('/api/public/linear-cases/release/versions?limit=1').json()
    assert page['versions'][0]['id']==third.id and page['next_before']==third.id
    page2=client.get('/api/public/linear-cases/release/versions',params={'before':page['next_before'],'limit':2}).json()
    assert [v['id'] for v in page2['versions']]==[second.id,first_id] and page2['next_before'] is None
    assert client.get(f'/api/public/linear-cases/release/versions/{hidden.id}').status_code==404
    assert client.get('/api/public/linear-cases/release/versions?before=missing').status_code==404
    historic=client.get(f'/api/public/linear-cases/release/versions/{first_id}').json()
    assert historic['current_version']['id']==third.id and historic['selected_version']['id']==first_id
    assert client.get('/api/public/linear-cases/release/versions?limit=100').status_code==422


def test_failed_check_sanitizes_errors_and_reports_retry_needed(client, test_db, published):
    pid, version_id=published
    config=models.RealityWatcherConfig(project_id=pid,is_enabled=True)
    test_db.add(config);test_db.flush()
    run=models.RealityWatcherRun(project_id=pid,config_id=config.id,status='failed',
        reason='raw failure',error_message='secret-key internal-stack',
        run_data=json.dumps({'base_version_id':version_id,'prompt':'private-prompt'}))
    test_db.add(run);test_db.commit()
    response=client.get('/api/public/linear-cases/release')
    state=response.json()['watcher']
    assert state['state']=='failed' and state['next_check_at'] is None
    assert state['latest_check']['error']=='check_failed'
    assert 'secret-key' not in response.text and 'private-prompt' not in response.text
    checks=client.get('/api/public/linear-cases/release/checks').json()['checks']
    assert checks[0]['id']==run.id and checks[0]['reason'] is None


def test_corrupt_saved_data_returns_safe_unavailable(client,test_db,published):
    _,vid=published
    version=test_db.get(models.GraphVersion,vid)
    snapshot=json.loads(version.snapshot_data)
    del snapshot['knowledge_graph']
    snapshot['sensitive_value']='never-echo-this'
    version.snapshot_data=json.dumps(snapshot);test_db.commit()
    response=client.get('/api/public/linear-cases/release')
    assert response.status_code==503
    assert response.json()=={'detail':'Public case unavailable'}
    assert response.headers['cache-control']=='no-store'


def test_public_openapi_export_matches_code():
    from pathlib import Path
    from scripts.export_public_linear_contract import schema
    path=Path(__file__).resolve().parents[3]/'DOCS/development/public-linear.openapi.json'
    assert json.loads(path.read_text())==schema()


def test_checks_do_not_publish_other_version_branches(client,test_db,published):
    pid,version_id=published
    version=test_db.get(models.GraphVersion,version_id)
    hidden=models.GraphVersion(project_id=pid,tree_id=version.tree_id,tree_number=1,
        version_number=2,parent_version_id=version_id,source='test',snapshot_data=version.snapshot_data)
    config=models.RealityWatcherConfig(project_id=pid,is_enabled=False)
    test_db.add_all([hidden,config]);test_db.flush()
    for base,reason in [(version_id,'public check'),(hidden.id,'private branch check')]:
        test_db.add(models.RealityWatcherRun(project_id=pid,config_id=config.id,status='completed',reason=reason,
            run_data=json.dumps({'base_version_id':base})))
    test_db.commit()
    response=client.get('/api/public/linear-cases/release/checks')
    assert [c['reason'] for c in response.json()['checks']]==['public check']
    assert 'private branch check' not in client.get('/api/public/linear-cases/release').text
