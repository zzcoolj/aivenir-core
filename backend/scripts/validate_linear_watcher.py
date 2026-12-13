"""Record controlled Watcher runs using the existing real initialization/first graph.

This is explicitly a mock-provider regression, not live reality verification.
Future due time and all new sources/model outputs are simulated. No production DB
or external calls. The original real initialization and generated candidates stay intact.
"""
import os
os.environ['DATABASE_URL']='sqlite:///:memory:'
import hashlib
import subprocess
import asyncio
import copy
import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient
from main import app
from app.db.base import Base, get_db
from app.db import models, crud
from app.services.llm_service import LLMService, LLMResponse
from app.services.linear_watcher_service import LinearWatcherService, current_state, check_due_at
from app.prompts.templates import PROMPT_VERSION

ROOT=Path(__file__).resolve().parents[2]


def record_case(seed,kind):
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session=sessionmaker(bind=engine)
    def get_isolated_db():
        with Session() as db:yield db
    app.dependency_overrides[get_db]=get_isolated_db
    model_calls=[]
    second=copy.deepcopy([e['output'] for e in seed['events'] if e['node_id']=='D'][0])
    generated=False
    generation_count=0
    async def next_model(self,prompt,*args,**kwargs):
        nonlocal generated, generation_count
        if not generated:
            output=copy.deepcopy(second)
            for candidate in output['candidates']:
                candidate.update(window_start='2026-10-23' if generation_count else '2026-10-16',window_end='2026-10-30' if generation_count else '2026-10-23')
            if kind=='budget' and generation_count==0:
                for candidate in output['candidates']:candidate.update(window_start='2026-10-17',window_end='2026-10-23')
            generation_count+=1
            generated=True
        else:
            output={'choice':'accept'}
        model_calls.append(dict(stage='next-generation-or-judgment',input=prompt,output=output,provider='mock'))
        return LLMResponse(content=json.dumps(output),parsed_json=output,success=True,model='mock-replay',input_tokens=0,output_tokens=0)
    try:
        with TestClient(app) as client,Session() as db,patch.object(LLMService,'generate',next_model):
            project=client.post('/api/inputs/linear/projects',json=dict(name='Watcher offline replay',initialization=seed['initialization'])).json()
            pid=project['id'];project=db.get(models.Project,pid)
            state=copy.deepcopy(seed['versions'][0]['snapshot'])
            if kind=='budget':
                template=next(n for n in state['nodes'] if n['node_type']!='initial')
                for identifier, start, end in [('budget-unknown',None,None),('budget-future','2026-11-01','2026-11-07')]:
                    node=copy.deepcopy(template);node.update(id=identifier,label='Fictional candidate: '+identifier,predicted_time=end)
                    node['extra_data'].update(window_start=start,window_end=end,next_check_date=start or '2026-10-16',search_since='2026-10-09',last_checked_date=None)
                    state['nodes'].append(node)
                    state['edges'].append(dict(id='edge-'+identifier,source_id=state['nodes'][0]['id'],target_id=identifier,probability=None))
            if kind=='isolation':
                template=next(n for n in state['nodes'] if n['node_type']!='initial')
                node=copy.deepcopy(template);node.update(id='isolation-other',label='Fictional candidate: another action')
                node['extra_data'].update(next_check_date='2026-10-16',last_checked_date=None,search_since='2026-10-09')
                state['nodes'].append(node)
                state['edges'].append(dict(id='edge-isolation-other',source_id=state['nodes'][0]['id'],target_id=node['id'],probability=None))
                state['frontier_node_ids'].append(node['id'])
            config=models.LinearSimulationConfig(project_id=pid,max_total_steps=3,max_branches_per_step=3,merge_frequency=0,
                current_step=1,current_frontier=json.dumps(state['frontier_node_ids']))
            watcher=models.RealityWatcherConfig(project_id=pid,is_enabled=False)
            db.add_all([config,watcher]);db.flush()
            version=crud.create_graph_version_no_commit(db=db,project_id=pid,tree_id='test-tree',tree_number=1,version_number=1,
                source='recorded-real-baseline',snapshot_data=json.dumps(state,ensure_ascii=False))
            project.current_version_id=version.id
            run=models.RealityWatcherRun(id='example-'+kind,config_id=watcher.id,project_id=pid,status='running')
            db.add(run);db.commit()
            _,_,_,_,window=current_state(project,db)
            initial_window=copy.deepcopy(window)
            now=check_due_at(window)
            pending=[n for n in state['nodes'] if n['id'] in state['frontier_node_ids'] and n['reality_status']=='pending']
            combined_events=[];checks=[]
            cycles=2 if kind in ('recheck','budget') else 1
            for cycle in range(cycles):
                if cycle:
                    run=models.RealityWatcherRun(id=f'example-{kind}-2',config_id=watcher.id,project_id=pid,status='running')
                    db.add(run);db.commit()
                    _,_,_,_,window=current_state(project,db)
                    now=check_due_at(window)
                has_source=kind in ('update','isolation') or (kind=='recheck' and cycle==1)
                text='Fictional report for workflow verification: '+pending[0]['label'] if has_source else ''
                url='https://example.test/simulated-reality'
                event_date=initial_window['end']
                row=SimpleNamespace(url=url,title='Fictional report',snippet=text,published_date=window['end'])
                async def candidate_search(**kwargs):
                    rows=[row] if text and (kind!='isolation' or kwargs['query']==pending[0]['label']) else []
                    return SimpleNamespace(success=True,search_results=rows)
                search=SimpleNamespace(search_and_analyze_time_bounded=AsyncMock(side_effect=candidate_search))
                async def generate(stage,prompt):
                    sid='W:'+run.id+':1'
                    if stage=='extract':output=dict(nodes=[dict(id='f',type='Fact',label=text,description='',evidence_ids=[sid],valid_date=event_date,quote=text)],edges=[])
                    elif stage=='judge':output=dict(decisions=[dict(id='f',decision='accept',reason='The fictional report supports this fixture.')])
                    elif stage=='merge':output=dict(name='Fictional knowledge update',node_groups=[[sid+':f']],uncertainties=[])
                    else:
                        payload=json.loads(prompt.split('Input:\n')[1])
                        fact=next(f['id'] for f in payload['fact_kg']['assertions'] if f['text']==text)
                        output=dict(reason='The fixture exercises the verification and save path.',events=[dict(node_id=n['id'],outcome='confirmed' if n['id']==pending[0]['id'] else 'unknown',
                            reason='The fictional report places the action within the prediction window.' if n['id']==pending[0]['id'] else 'No fictional evidence',actual_outcome=text if n['id']==pending[0]['id'] else None,
                            actual_time=event_date if n['id']==pending[0]['id'] else None,fact_ids=[fact] if n['id']==pending[0]['id'] else [],
                            quotes=[dict(source_id=sid,text=text)] if n['id']==pending[0]['id'] else []) for n in payload['candidates']],uncertainty_updates=[])
                    model_calls.append(dict(stage=stage,input=prompt,output=output,provider='mock'))
                    return output
                generated=False
                worker=LinearWatcherService(search=search,read=AsyncMock(return_value={url:text}),generate=generate)
                db.query(models.LinearSimulationConfig).filter_by(project_id=pid).first().search_budget=1 if kind=='budget' else 5
                db.commit()
                result=asyncio.run(worker.run(project,db,run.id,now=now))
                assert result['advance']['success']
                for event in result['events']:
                    event['id']=f'event-{len(combined_events)+1:03}'
                    event['check_step']=result['step']
                    combined_events.append(event)
                checks.append(dict(step=result['step'],candidate_counts=result['candidate_counts'],action=result['action'],searches=result['searches']))
            after=client.get(f'/api/projects/{pid}/linear/graph').json()
            assert after['current_step']==1+cycles and project.linear_input==seed['initialization']
            if kind=='recheck':
                assert checks[1]['candidate_counts']==dict(current=3,previous=1)
                assert next(n for n in after['nodes'] if n['id']==pending[0]['id'])['reality_status']=='happened'
            if kind=='budget':
                assert checks[1]['searches'][0]['node_id']=='budget-unknown'
                assert checks[1]['searches'][0]['search_window']['start']=='2026-10-09'
                assert all(q['node_id']!='budget-future' for c in checks for q in c['searches'])
            if kind=='isolation':
                assert next(n for n in after['nodes'] if n['id']=='isolation-other')['reality_status']=='pending'
                assert next(n for n in after['nodes'] if n['id']==pending[0]['id'])['reality_status']=='happened'
            titles={'isolation':'Candidate isolation: evidence for one candidate only','budget':'Budget rotation: unknown and future timing', 'update':'New evidence: update both graphs and advance','empty':'Empty check: advance without new evidence','recheck':'Previous candidate: revisit after an empty check'}
            return dict(kind=kind,title=titles[kind],status='completed',mode='mock',simulated_due_at=now.isoformat(),step_window=window,
                events=combined_events,model_calls=model_calls,checks=checks,final_graph=after,initialization_unchanged=True,
                review_notes=[dict(node_id='V',level='review',message='The clock, search results, and model answers are fixtures. This verifies program behavior.'),
                    dict(node_id='N',level='review',message='Later mock candidates reuse the first response with adjusted dates. This exercises the next-round inputs and saves.')])

    finally:
        app.dependency_overrides.clear();engine.dispose()


def main():
    seed=json.loads((ROOT/'wiki/content/linear/examples/reasoning-example.json').read_text())
    trace=dict(workflow='linear-watcher-v1',recorded_at=datetime.now().isoformat(),prompt_version=PROMPT_VERSION,
        source='wiki/content/linear/examples/reasoning-example.json',mode='mock',
        source_revision=seed['code_revision'],source_sha256=hashlib.sha256((ROOT/'wiki/content/linear/examples/reasoning-example.json').read_bytes()).hexdigest(),
        code_revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()+' + working tree',
        cases=[record_case(seed,kind) for kind in ('empty','update','recheck','budget','isolation')])
    target=ROOT/'wiki/content/linear/examples/watcher-example.json'
    target.write_text(json.dumps(trace,ensure_ascii=False,indent=2)+'\n')
    print('Recorded five isolated mock cases:',target)

if __name__=='__main__':main()
