"""Opt-in due checks for KG linear projects. Single backend process only."""
import asyncio
import json
import logging
from datetime import datetime
from app.db import models
from app.db.base import SessionLocal
from app.services.linear_watcher_service import current_state, check_due_at
from app.services.linear_kg_service import metadata

logger=logging.getLogger(__name__)


async def check_due_projects(now=None):
    from app.routers.reality_watcher import execute_watcher_run
    now=now or datetime.utcnow()
    with SessionLocal() as db:
        project_ids=[row.project_id for row in db.query(models.RealityWatcherConfig).filter_by(is_enabled=True).all()]
    # Sequential execution avoids overlapping model work; pending run records also block manual repeats.
    for project_id in project_ids:
        with SessionLocal() as db:
            project=db.get(models.Project,project_id)
            if not project or project.reasoning_mode!='linear' or not project.linear_input: continue
            config=db.query(models.RealityWatcherConfig).filter_by(project_id=project_id).one()
            try: _,snapshot,_,linear,window=current_state(project,db)
            except ValueError: continue
            if snapshot.get('watcher_check',{}).get('step')==linear.current_step:
                config.next_run_at=None;db.commit();continue
            due=check_due_at(window)
            config.next_run_at=due;db.commit()
            if now<due: continue
            runs=db.query(models.RealityWatcherRun).filter_by(project_id=project_id).all()
            if any(r.status in ('pending','running') for r in runs): continue
            # Failures require explicit manual retry; switching to another version is a new check.
            def failed_current(r):
                if r.status != 'failed': return False
                try: data=json.loads(r.run_data or '{}')
                except ValueError: return False
                events=data.get('events') or []
                base=data.get('base_version_id') or (events[0].get('input',{}).get('version_id') if events else None)
                return base==project.current_version_id
            if any(failed_current(r) for r in runs):
                config.next_run_at=None;db.commit();continue
            run=models.RealityWatcherRun(config_id=config.id,project_id=project_id,status='pending',
                started_at=now,run_data=json.dumps({'scheduled_step':linear.current_step,'base_version_id':project.current_version_id}))
            db.add(run);db.commit();run_id=run.id;config_id=config.id
        await execute_watcher_run(project_id,run_id,config_id)


def recover_interrupted_runs():
    """Called once on single-process startup; never retry partially executed model work."""
    with SessionLocal() as db:
        runs = db.query(models.RealityWatcherRun).filter(
            models.RealityWatcherRun.status.in_(['pending', 'running'])).all()
        for run in runs:
            project = db.get(models.Project, run.project_id)
            if not project or project.reasoning_mode != 'linear' or not project.linear_input:
                continue
            data = metadata(run.run_data)
            data.setdefault('base_version_id', project.current_version_id)
            data['interrupted'] = True
            run.run_data = json.dumps(data)
            run.status = 'failed'
            run.completed_at = datetime.utcnow()
            run.error_message = 'Backend restarted during reality check; inspect saved version and retry manually'
            config = db.get(models.RealityWatcherConfig, run.config_id)
            if config:
                config.next_run_at = None
        db.commit()


async def scheduler_loop():
    recover_interrupted_runs()
    while True:
        try: await check_due_projects()
        except Exception: logger.exception('Due reality checks failed')
        await asyncio.sleep(60)
