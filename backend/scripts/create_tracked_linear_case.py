"""Create a real tracked case using the application pipeline, without publishing it."""
import argparse
import asyncio
import json
import logging
from pathlib import Path


async def create(args):
    from app.db.base import SessionLocal
    from app.db import models
    from app.routers.linear_inputs import InitializeRequest, initialize, save
    from app.routers.linear import start_linear_reasoning
    from app.routers.reality_watcher import enable_watcher
    from app.models.linear_reasoning import LinearStartRequest
    form = InitializeRequest.model_validate_json(args.form.read_text())
    request = LinearStartRequest.model_validate({'config': {
        'max_total_steps': args.max_steps, 'max_branches_per_step': 3, 'merge_frequency': 0}})
    with SessionLocal() as db:
        if db.query(models.Project).filter_by(name=args.name).first():
            raise ValueError('A project with this name exists; inspect it before creating another')
    draft = await initialize(form)
    draft.name = args.name
    # Existing tables and migrations must already be in place. No database initialization here.
    with SessionLocal() as db:
        if db.query(models.Project).filter_by(name=args.name).first():
            raise ValueError('A project with this name exists; inspect it before creating another')
        project = await save(draft, db)
        print(json.dumps({'project_id': project.id, 'stage': 'initialized'}), flush=True)
        await start_linear_reasoning(project.id, request, db)
        if args.enable_watcher:
            await enable_watcher(project.id, db)
        result = dict(project_id=project.id, version_id=db.get(models.Project, project.id).current_version_id,
                      watcher_enabled=args.enable_watcher, brief=form.brief.model_dump(mode='json'))
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
        print(json.dumps(result, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--form', type=Path, required=True)
    parser.add_argument('--name', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--max-steps', type=int, default=30)
    parser.add_argument('--enable-watcher', action='store_true')
    parser.add_argument('--live', action='store_true', required=True, help='Explicitly allow paid model/search calls and create a saved project')
    args = parser.parse_args()
    if args.output.exists(): parser.error('Output already exists')
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    asyncio.run(create(args))


if __name__ == '__main__': main()
