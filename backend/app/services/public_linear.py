"""Pure database reads for explicitly published KG linear projects."""
import json
from datetime import datetime, timezone
from fastapi import HTTPException
from app.config import settings
from app.db import models
from app.models.public_linear import VersionInfo, CheckInfo, WatcherState
from app.services.linear_kg_service import metadata, kg_node
from app.services.linear_watcher_service import current_state, check_due_at


def timestamp(value):
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc).isoformat().replace('+00:00', 'Z')


def version_info(version):
    return VersionInfo(id=version.id, parent_version_id=version.parent_version_id,
        version_number=version.version_number, created_at=timestamp(version.created_at), source=version.source)


def published_project(db, slug):
    identifier = settings.PUBLIC_LINEAR_CASES.get(slug)
    project = db.get(models.Project, identifier) if identifier else None
    if not project or project.reasoning_mode != 'linear' or not project.linear_input:
        raise HTTPException(404, 'Public case not found')
    version = db.get(models.GraphVersion, project.current_version_id) if project.current_version_id else None
    if not version or version.project_id != project.id:
        raise HTTPException(404, 'Public case not found')
    snapshot = json.loads(version.snapshot_data)
    if not any(kg_node(n) and n.get('node_type') == 'initial' for n in snapshot.get('nodes', [])):
        raise HTTPException(404, 'Public case not found')
    return project, version


def lineage(db, project, current):
    """Only publish ancestors of the selected current version, never sibling trees."""
    seen = set()
    version = current
    while version and version.id not in seen and version.project_id == project.id:
        seen.add(version.id)
        yield version
        version = db.get(models.GraphVersion, version.parent_version_id) if version.parent_version_id else None


def public_runs(db, project):
    current = db.get(models.GraphVersion, project.current_version_id)
    versions = {v.id for v in lineage(db, project, current)}
    runs = db.query(models.RealityWatcherRun).filter_by(project_id=project.id).order_by(
        models.RealityWatcherRun.started_at.desc(), models.RealityWatcherRun.id.desc()).all()
    return [r for r in runs if metadata(r.run_data).get('base_version_id') in versions]


def check_info(run):
    data = metadata(run.run_data)
    return CheckInfo(id=run.id, status=run.status, started_at=timestamp(run.started_at),
        completed_at=timestamp(run.completed_at), action=run.action,
        reason=run.reason if run.status == 'completed' else None,
        error='check_failed' if run.status == 'failed' else None,
        auto_advance_status=data.get('auto_advance_status'))


def watcher_state(db, project, now=None):
    config = db.query(models.RealityWatcherConfig).filter_by(project_id=project.id).first()
    runs = public_runs(db, project)
    run = runs[0] if runs else None
    result = dict(state='not_started', enabled=bool(config and config.is_enabled), current_step=0,
                  max_total_steps=0, step_window=None, next_check_at=None,
                  latest_check=check_info(run) if run else None, stop_reason=None)
    try:
        _, snapshot, _, linear, window = current_state(project, db)
    except ValueError:
        return WatcherState(**result)
    result.update(current_step=linear.current_step, max_total_steps=linear.max_total_steps, step_window=window)
    if run and run.status in ('pending', 'running'):
        result['state'] = 'running'
    elif snapshot.get('watcher_check', {}).get('step') == linear.current_step:
        # Reality was saved before generating the next layer. Report that failure separately.
        if window['end'] >= metadata(next(n for n in snapshot['nodes'] if n.get('node_type') == 'initial')['extra_data'])['reasoning_basis']['brief']['horizon']:
            result.update(state='stopped', stop_reason='horizon_reached')
        elif linear.current_step >= linear.max_total_steps:
            result.update(state='stopped', stop_reason='max_steps_reached')
        else:
            result.update(state='failed', stop_reason='next_generation_failed')
    elif run and run.status == 'failed':
        data = metadata(run.run_data)
        if data.get('base_version_id') == project.current_version_id:
            result['state'] = 'failed'
        else:
            result['state'] = 'waiting' if result['enabled'] else 'disabled'
    else:
        result['state'] = 'waiting' if result['enabled'] else 'disabled'
    if result['state'] == 'waiting':
        due = check_due_at(window)
        result['next_check_at'] = timestamp(due)
        if (now or datetime.utcnow()) >= due:
            result['state'] = 'due'
    return WatcherState(**result)


def pick(value, keys):
    return {k: value[k] for k in keys if k in value}


def public_snapshot(version):
    """Field allowlists keep model prompts, raw background and article bodies private."""
    snapshot = json.loads(version.snapshot_data)
    root = next(n for n in snapshot['nodes'] if n.get('node_type') == 'initial' and kg_node(n))
    basis = metadata(root['extra_data'])['reasoning_basis']
    graph = snapshot['knowledge_graph']
    nodes = []
    for node in graph['nodes']:
        if node['type'] == 'Evidence':
            nodes.append(pick(node, ('id', 'type', 'label', 'kind', 'url', 'published_date', 'retrieved_at')))
        else:
            nodes.append(pick(node, ('id', 'type', 'label', 'description', 'evidence_ids', 'valid_date', 'quotes')))
    events = []
    for node in snapshot['nodes']:
        event = pick(node, ('id', 'label', 'description', 'node_type', 'reasoning_step', 'reality_status',
                           'actual_outcome', 'actual_time', 'is_frontier'))
        details = metadata(node.get('extra_data'))
        event.update(pick(details, ('window_start', 'window_end', 'conditions', 'state_changes', 'assumptions',
            'fact_ids', 'gap_ids', 'indicators', 'coexistence', 'basis_ids', 'next_check_date',
            'last_checked_date', 'search_since')))
        if 'watcher_validation' in details:
            event['watcher_validation'] = pick(details['watcher_validation'], ('node_id', 'outcome', 'reason', 'actual_outcome', 'actual_time', 'fact_ids', 'quotes'))
        if 'initial_state' in details:
            event['initial_state'] = pick(details['initial_state'], ('id', 'summary', 'observations', 'gap_ids'))
        events.append(event)
    return dict(brief=basis['brief'], knowledge_graph=dict(nodes=nodes, edges=[pick(e, ('source', 'type', 'target', 'evidence_ids')) for e in graph['edges']],
            assertions=[pick(a, ('id', 'subject', 'kind', 'text', 'evidence_ids', 'valid_date')) for a in basis['fact_kg']['assertions']]),
        reasoning_graph=dict(nodes=events, edges=[pick(e, ('id', 'source_id', 'target_id')) for e in snapshot['edges']],
                             frontier_node_ids=snapshot.get('frontier_node_ids', [])),
        uncertainties=[{**pick(q, ('id', 'question', 'status')), **({'resolution': pick(q['resolution'], ('uncertainty_id', 'reason', 'quotes'))} if q.get('resolution') else {})} for q in basis['uncertainties']])
