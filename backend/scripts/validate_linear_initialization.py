"""Run the form → search → KG → save/reload workflow in an isolated database."""
import argparse
import copy
import json
import os
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--form', type=Path, required=True, help='JSON with brief and optional background')
    parser.add_argument('--output', type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--live', action='store_true', help='Allow configured paid model and search calls')
    mode.add_argument('--replay-recording', type=Path, help='Use saved source bodies and model responses as mock providers')
    args = parser.parse_args()
    if args.output.exists(): parser.error('Output already exists')
    form = json.loads(args.form.read_text())
    baseline = json.loads(args.replay_recording.read_text()) if args.replay_recording else None
    os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.db.base import Base, get_db
    from main import app
    from app.routers import linear_inputs
    from app.services.llm_service import LLMResponse
    from app.services.linear_source_reader import LinearSourceReader
    from app.services.search_service import SearchResponse, SearchResult
    from app.prompts.templates import PROMPT_VERSION

    engine = create_engine('sqlite://', connect_args={'check_same_thread':False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    def isolated_db():
        with sessions() as db: yield db
    app.dependency_overrides[get_db] = isolated_db
    trace = dict(workflow='linear-initialization', input_kind='form', database='isolated-memory',
        execution='mock-saved-responses' if baseline else 'live', steps=[], search_calls=[], model_calls=[],
        pipeline_events=[], review_notes=[], recorded_at=datetime.now(timezone.utc).isoformat(), prompt_version=PROMPT_VERSION,
        recording_note=('The actual form API ran in an isolated database with recorded search and model fixtures.' if baseline else
                        'The form used live search and model calls, followed by save and reload in an isolated database.'))
    original_pipeline = linear_inputs.InitializationPipeline
    original_select = linear_inputs.select_initialization_sources
    stage = None
    if baseline:
        responses = deque((event['stage'], event['output']) for event in baseline['pipeline_events']
            if event['stage'] in ('extract','judge','merge') and (form.get('background','').strip() or event.get('source_id')!='U1'))
        search_result = baseline['search_calls'][0]
        bodies = next(event['output'] for event in baseline['pipeline_events'] if event['stage']=='read')
        async def search(**kwargs):
            result = SearchResponse(content='', search_results=[SearchResult(**row) for row in search_result['results']])
            trace['search_calls'].append(dict(input=kwargs,success=True,results=copy.deepcopy(search_result['results'])))
            return result
        async def generate(*call_args, **kwargs):
            expected, output = responses.popleft()
            if expected != stage: raise ValueError(f'Fixture stage mismatch: {expected} / {stage}')
            trace['model_calls'].append(dict(purpose=stage,model='mock-saved-response',provider='mock',
                input=dict(args=call_args,kwargs=kwargs),output=copy.deepcopy(output),success=True,cost_usd=0))
            return LLMResponse(content=json.dumps(output,ensure_ascii=False),parsed_json=copy.deepcopy(output),success=True,model='mock-saved-response',provider='mock',reported_cost_usd=0)
        async def read(urls): return {url:bodies[url] for url in urls}
        search_service = SimpleNamespace(search_and_analyze_time_bounded=search)
        generation_service = judgment_service = SimpleNamespace(generate=generate)
    else:
        real_search = linear_inputs.get_search_service()
        real_generation = linear_inputs.get_llm_service()
        real_judgment = linear_inputs.get_initialization_judge()
        async def search(**kwargs):
            result = await real_search.search_and_analyze_time_bounded(**kwargs)
            trace['search_calls'].append(dict(input=kwargs,success=result.success,results=[vars(row) for row in result.search_results]))
            return result
        def model_client(service):
            async def generate(*call_args, **kwargs):
                result=await service.generate(*call_args,**kwargs)
                trace['model_calls'].append(dict(purpose=stage,model=result.model,provider=result.provider,
                    input=dict(args=call_args,kwargs=kwargs),output=result.parsed_json,success=result.success,
                    cost_usd=result.reported_cost_usd,error=result.error,raw_content=result.content,
                    finish_reason=result.finish_reason,request_id=result.request_id,input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,latency_ms=result.latency_ms))
                return result
            return SimpleNamespace(generate=generate)
        search_service = SimpleNamespace(search_and_analyze_time_bounded=search)
        generation_service=model_client(real_generation);judgment_service=model_client(real_judgment)
        read=LinearSourceReader(real_search).read

    def pipeline(generate, unused_read):
        async def tracked_generate(current_stage,prompt,**kwargs):
            nonlocal stage
            stage=current_stage
            return await generate(current_stage,prompt,**kwargs)
        instance=original_pipeline(tracked_generate,read)
        trace['pipeline_events']=instance.events
        return instance
    def select(results,as_of,limit):
        selected=original_select(results,as_of,limit)
        trace['selected_sources']=[dict(id=f'E{i+1}',title=row.title,url=row.url,published_date=row.published_date,snippet=row.snippet) for i,row in enumerate(selected)]
        return selected
    endpoint=next(route for route in app.routes if getattr(route,'path','')=='/api/inputs/linear/initialize')
    original_endpoint=endpoint.dependant.call
    async def tracked_initialize(request):
        trace['validated_input']=request.model_dump(mode='json')
        trace['effective_settings']=linear_inputs.get_runtime_model_settings().linear.model_dump()
        return await original_endpoint(request)
    def call(client,path,payload=None):
        response=client.post(path,json=payload) if payload is not None else client.get(path)
        trace['steps'].append(dict(path=path,input=copy.deepcopy(payload),status=response.status_code,output=response.json()))
        response.raise_for_status()
        return response.json()
    try:
        with patch.object(endpoint.dependant,'call',tracked_initialize), \
             patch.object(linear_inputs,'get_search_service',lambda:search_service), \
             patch.object(linear_inputs,'get_llm_service',lambda:generation_service), \
             patch.object(linear_inputs,'get_initialization_judge',lambda:judgment_service), \
             patch.object(linear_inputs,'LinearSourceReader',lambda unused:SimpleNamespace(read=read)), \
             patch.object(linear_inputs,'InitializationPipeline',pipeline), \
             patch.object(linear_inputs,'select_initialization_sources',select), TestClient(app) as client:
            draft=call(client,'/api/inputs/linear/initialize',form)
            saved=call(client,'/api/inputs/linear/projects',draft)
            reloaded=call(client,'/api/projects/'+saved['id'])
            assert reloaded['linear_input']==draft['initialization']
            assert reloaded['stakeholders']==[] and reloaded['node_count']==0 and reloaded['edge_count']==0
            if baseline:
                assert not responses
                trace['review_notes']=[note for note in baseline.get('review_notes',[]) if not note['stage'].startswith('chat:') and ':U1' not in note['stage']]
            trace['result']='completed'
            print(json.dumps(dict(result=trace['result'],execution=trace['execution'],model_calls=len(trace['model_calls']),kg_nodes=len(draft['initialization']['knowledge_graph']['nodes'])),ensure_ascii=False))
    except Exception as exc:
        trace['result']='failed';trace['error']=str(exc)
        raise
    finally:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(trace,ensure_ascii=False,indent=2)+'\n')
        app.dependency_overrides.pop(get_db,None)
        engine.dispose()


if __name__=='__main__': main()
