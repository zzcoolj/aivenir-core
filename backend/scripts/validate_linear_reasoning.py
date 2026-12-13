"""Record production KG reasoning routes, reusing initialization verbatim.
Reality validation and later steps are recorded by validate_linear_watcher.py.
"""
import argparse
import copy
from contextvars import ContextVar
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def plain(value):
    if is_dataclass(value): return plain(asdict(value))
    if hasattr(value, 'model_dump'): return value.model_dump(mode='json')
    if isinstance(value, dict): return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)): return [plain(v) for v in value]
    return value



def source_version():
    """Fingerprint the implementation independent of commit or checkout location."""
    project_root = Path(__file__).resolve().parents[2]
    backend_root = project_root / 'backend'
    files = sorted((backend_root / 'app').rglob('*.py'))
    files.extend(sorted((backend_root / 'scripts').glob('*.py')))
    files.extend([backend_root / 'main.py', backend_root / 'forecast_lab.py', backend_root / 'uv.lock',
                  project_root / 'config.yaml', project_root / 'scripts/apply_config.py'])
    return 'source-sha256:' + fingerprint({
        str(file.relative_to(project_root)): hashlib.sha256(file.read_bytes()).hexdigest()
        for file in files
    })


def run(args):
    os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.db.base import Base, get_db
    from app.db import models
    from main import app
    from app.prompts.templates import PROMPT_VERSION
    from app.services import linear_kg_service as kg
    from app.services.llm_service import LLMService
    from app.services.openrouter_transport import OpenRouterTransport
    from app.services.judgment_service import JudgmentService

    seed = json.loads(args.seed.read_text())
    initialization = next(s['output']['initialization'] for s in seed['steps']
                          if s['path'].endswith('/initialize') and s['status'] == 200)
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    def database():
        with sessions() as db: yield db
    previous_db = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = database
    active = ContextVar('recorded_event', default=None)
    replay_path=getattr(args,'replay_models',None)
    phase = 'saved-response-replay' if replay_path else 'live-prediction'
    replay=json.loads(replay_path.read_text()) if replay_path else None
    replay_generations=iter([e['output'] for e in replay['events'] if e['node_id'] in ('C','D')]) if replay else None
    replay_judgments=iter([e['judgment'] for e in replay['events'] if e.get('judgment')]) if replay else None
    trace = dict(workflow='linear-kg-reasoning', status='running',
        recorded_at=datetime.now(timezone.utc).isoformat(), prompt_version=PROMPT_VERSION,
        code_revision=source_version(),
        database='isolated-memory', initialization=copy.deepcopy(initialization),
        baseline=dict(path='linear/examples/initialization-example.json',
                      file_sha256=hashlib.sha256(args.seed.read_bytes()).hexdigest(),
                      recorded_at=seed['recorded_at'], prompt_version=seed['prompt_version'],
                      initialization_sha256=fingerprint(initialization), reused=True),
        recording_note='The actual API reuses the saved initialization and runs the first prediction round with configured models. Watcher handles later reality checks.',
        events=[], model_calls=[], api_calls=[], snapshots=[], review_notes=[])
    if replay:
        trace['mode']='mock'
        trace['response_source_sha256']=hashlib.sha256(replay_path.read_bytes()).hexdigest()
        trace['response_source_revision']=replay['code_revision']
        trace['recording_note']='The actual API reuses the saved initialization and records the first prediction round using mocked generation and judgment.'
    def save(): args.output.write_text(json.dumps(trace, ensure_ascii=False, indent=2)+'\n')
    def begin(node, title, inputs):
        event=dict(id=f'event-{len(trace["events"])+1:03}', node_id=node, title=title,
                   phase=phase, parent_id=active.get(), started_at=datetime.now(timezone.utc).isoformat(),
                   input=plain(copy.deepcopy(inputs)), output=None, status='running')
        trace['events'].append(event); save(); return event
    def finish(event, output, error=None):
        event.update(output=plain(output), status='failed' if error else 'succeeded',
                     finished_at=datetime.now(timezone.utc).isoformat())
        if error: event['error']=str(error)
        save()
    patches=[]
    def patch(owner, name, value):
        patches.append((owner,name,getattr(owner,name)));setattr(owner,name,value)
    def observe_sync(owner, name, node, title):
        original=getattr(owner,name)
        def wrapped(*call_args, **kwargs):
            event=begin(node,title,dict(args=call_args,kwargs=kwargs))
            try:
                result=original(*call_args, **kwargs);finish(event,result);return result
            except Exception as exc:
                finish(event,None,exc);raise
        patch(owner,name,wrapped)
    observe_sync(kg,'build_reasoning_basis','A','Prepare the saved reasoning basis')
    observe_sync(kg,'prepare_step_input','I','Assemble the current round input')
    observe_sync(kg,'validate_initial','V','Validate the starting output')
    observe_sync(kg,'validate_step','E','Check candidate structure, references, and timing')
    original_initial=kg.KGLinearService.initial
    async def initialized(self,*call_args,**kwargs):
        first_event=len(trace['events'])
        node=await original_initial(self,*call_args,**kwargs)
        # The business step includes validation and creation of the actual in-memory node.
        event=next(e for e in reversed(trace['events'][first_event:]) if e['node_id']=='V')
        event.update(title='Validate and create the starting node',
                     graph_state=dict(current_step=0,nodes=[plain(node)],edges=[],frontier_node_ids=[node['id']]),
                     graph_state_saved=False,finished_at=datetime.now(timezone.utc).isoformat())
        save()
        return node
    patch(kg.KGLinearService,'initial',initialized)
    original_generate=kg.KGLinearService.generate
    async def generated(self,stage,prompt,payload):
        event=begin('C' if stage=='kg_initial_state' else 'D',
                    'Generate the starting node' if stage=='kg_initial_state' else 'Generate candidates for this round',
                    dict(payload=payload,prompt_template=prompt))
        token=active.set(event['id'])
        try:
            result=await original_generate(self,stage,prompt,payload);finish(event,result);return result
        except Exception as exc:
            finish(event,None,exc);raise
        finally: active.reset(token)
    patch(kg.KGLinearService,'generate',generated)
    original_judge=kg.KGLinearService.judge_item
    async def judged(self,task,state,question,options):
        event=begin('J' if task=='kg_event_support' else 'P',
                    'Review a candidate event' if task=='kg_event_support' else 'Review the relation between two candidates',
                    dict(task=task,state=state,question=question,options=options))
        token=active.set(event['id'])
        try:
            choice=await original_judge(self,task,state,question,options)
            finish(event,dict(choice=choice));return choice
        except Exception as exc:
            finish(event,None,exc);raise
        finally: active.reset(token)
    patch(kg.KGLinearService,'judge_item',judged)
    original_llm=LLMService.generate
    async def llm(self,*call_args,**kwargs):
        call=dict(event_id=active.get(),requested_model=self.model,
                  input=dict(args=call_args,kwargs=kwargs))
        trace['model_calls'].append(call);save()
        if replay:
            from app.services.llm_service import LLMResponse
            result=LLMResponse(content=json.dumps(next_output:=next(replay_generations),ensure_ascii=False),parsed_json=next_output,success=True,model='mock-saved-response',input_tokens=0,output_tokens=0,reported_cost_usd=0)
            call['requested_model']='mock-saved-response'
        else:
            result=await original_llm(self,*call_args,**kwargs)
        call['output']=plain(result);save();return result
    patch(LLMService,'generate',llm)
    if replay:
        async def reject_transport(*args, **kwargs):
            raise AssertionError("Unexpected provider call during replay")
        patch(OpenRouterTransport, 'post', reject_transport)
    original_evaluate=JudgmentService.evaluate
    async def evaluated(self,*call_args,**kwargs):
        if replay:
            from app.services.judgment_service import JudgmentResult
            result=copy.deepcopy(next(replay_judgments))
            for key in ('primary','shadow'):
                if result.get(key):
                    result[key].update(model='mock-saved-response',requested_model='mock-saved-response',input_tokens=0,output_tokens=0,reported_cost_usd=0,latency_ms=0)
                    result[key]=JudgmentResult(**result[key])
            result['input_id']=call_args[0].input_id()
        else:
            result=await original_evaluate(self,*call_args,**kwargs)
        event=next(e for e in trace['events'] if e['id']==active.get())
        event['judgment']=plain(result);save();return result
    patch(JudgmentService,'evaluate',evaluated)
    try:
        with TestClient(app) as client:
            def call(method,path,body=None):
                response=client.request(method,path,json=body)
                entry=dict(method=method,path=path,input=body,status=response.status_code,output=response.json())
                trace['api_calls'].append(entry);save()
                if response.status_code >= 400: raise ValueError(str(entry['output']))
                return entry['output']
            saved=call('POST','/api/inputs/linear/projects',dict(name='Linear reasoning replay',initialization=initialization))
            pid=saved['id'];trace['project_id']=pid
            call('POST',f'/api/projects/{pid}/linear/start',dict(config=dict(max_total_steps=2,max_branches_per_step=3,merge_frequency=0)))
            def snapshot(title):
                graph=call('GET',f'/api/projects/{pid}/linear/graph')
                trace['snapshots'].append(copy.deepcopy(graph))
                event=begin('F',title,dict(project_id=pid));finish(event,graph)
                return graph
            graph=snapshot('Reload the saved first-round graph')
            detail=call('GET',f'/api/projects/{pid}')
            trace['initialization_unchanged']=detail['linear_input']==initialization
            with sessions() as db:
                versions=db.query(models.GraphVersion).filter_by(project_id=pid).order_by(models.GraphVersion.created_at).all()
                trace['versions']=[dict(id=v.id,source=v.source,snapshot=json.loads(v.snapshot_data)) for v in versions]
            trace['status']='completed'
            if not trace['initialization_unchanged']:raise ValueError('reasoning modified initialization')
    except Exception as exc:
        trace.update(status='failed',error=str(exc))
        event=begin('X','Reasoning stopped with an error',dict(reason=str(exc)));finish(event,None,exc)
    finally:
        for owner,name,original in reversed(patches):setattr(owner,name,original)
        if previous_db is None:app.dependency_overrides.pop(get_db,None)
        else:app.dependency_overrides[get_db]=previous_db
        engine.dispose();save()
    costs=[c.get('output',{}).get('reported_cost_usd') for c in trace['model_calls']]
    print(json.dumps(dict(status=trace['status'],events=len(trace['events']),model_calls=len(costs),
        known_cost_usd=sum(c for c in costs if c is not None),unknown_cost_calls=sum(c is None for c in costs)),ensure_ascii=False))
    return trace


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--replay-models',type=Path,help='Use saved responses as mock providers, with no paid calls')
    args=parser.parse_args()
    if not args.live and not args.replay_models:parser.error('--live or --replay-models is required')
    if args.live and args.replay_models:parser.error('choose live calls or replayed providers, not both')
    if args.output.exists():parser.error('output already exists')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    result=run(args)
    raise SystemExit(0 if result['status']=='completed' else 1)
