"""Live fixed-input comparison of initialization Judge and merge; no project writes."""
import argparse
import asyncio
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--recording', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--models', nargs='+', required=True)
    parser.add_argument('--skip-current', action='store_true')
    parser.add_argument('--reasoning-low-models', nargs='*', default=[])
    args = parser.parse_args()
    if not args.live:
        parser.error('--live is required')
    if args.output.exists():
        parser.error('Output already exists')
    os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
    from app.services.llm_service import LLMService
    from app.services.runtime_settings import get_runtime_model_settings
    from app.services.linear_initialization_pipeline import Review, MergePlan, source_review_schema
    from app.models.linear_initialization import Brief
    from app.prompts.inputs.linear import SOURCE_JUDGE, MERGE
    from app.prompts.templates import render_prompt, PROMPT_VERSION
    from app.config_llm import OpenRouterLimits
    from app.services.runtime_settings import get_runtime_model_settings

    source_bytes = args.recording.read_bytes()
    recording = json.loads(source_bytes)
    if recording['prompt_version'] != PROMPT_VERSION:
        parser.error('Recording must use the current prompt version')
    tasks = []
    for event in recording['pipeline_events']:
        stage, sid = event['stage'], event.get('source_id')
        if stage == 'judge' and sid in ('E1', 'E3'):
            data = event['input']
            prompt = render_prompt(SOURCE_JUDGE,
                brief=Brief.model_validate(data['brief']).model_dump_json(),
                source=json.dumps(data['source'], ensure_ascii=False),
                candidates=json.dumps(data['candidates'], ensure_ascii=False),
                candidate_count=len(data['candidates']),candidate_ids=json.dumps([c['id'] for c in data['candidates']]))
        elif stage == 'merge':
            data = event['input']
            prompt = render_prompt(MERGE,
                brief=Brief.model_validate(data['brief']).model_dump_json(),
                accepted=json.dumps(data['accepted'], ensure_ascii=False),
                evidence=json.dumps(data['evidence'], ensure_ascii=False))
        else:
            continue
        tasks.append({'stage':stage, 'source_id':sid, 'prompt':prompt, 'input':data})
    if len(tasks) != 3:
        parser.error('Expected E1/E3 Judge and one merge event')
    runtime = get_runtime_model_settings()
    report = {'recorded_at':datetime.now(timezone.utc).isoformat(),
        'prompt_version':PROMPT_VERSION, 'recording_sha256':hashlib.sha256(source_bytes).hexdigest(),
        'method':'One fresh call per model and task, identical complete inputs/prompt. No search, extraction, repair or project writes.',
        'models':args.models, 'runs':[]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    def persist():
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')

    async def run(task, model, role):
        temperature = get_runtime_model_settings().linear.source_judge_temperature if task['stage']=='judge' else 0.2
        reasoning = {'effort':'low'} if model in args.reasoning_low_models else {'enabled':False}
        response = await LLMService(provider='openrouter', model=model).generate(
            task['prompt'], expect_json=True, temperature=temperature,
            max_tokens=OpenRouterLimits.MAX_OUTPUT_TOKENS, timeout=180.0, reasoning=reasoning,
            **({'response_schema': source_review_schema([c['id'] for c in task['input']['candidates']])} if task['stage']=='judge' else {}))
        row = {'role':role, 'requested_model':model, 'model':response.model,
            'stage':task['stage'], 'source_id':task['source_id'],
            'prompt_sha256':hashlib.sha256(task['prompt'].encode()).hexdigest(),
            'temperature':temperature, 'reasoning_requested':reasoning,
            'max_tokens':OpenRouterLimits.MAX_OUTPUT_TOKENS,
            'success':response.success, 'error':response.error,
            'output':response.parsed_json, 'raw_content':response.content,
            'finish_reason':response.finish_reason, 'input_tokens':response.input_tokens,
            'output_tokens':response.output_tokens, 'latency_ms':response.latency_ms,
            'cost_usd':response.reported_cost_usd, 'request_id':response.request_id}
        try:
            if not response.success or response.parsed_json is None:
                raise ValueError(response.error or 'No JSON result')
            if task['stage']=='judge':
                decisions = Review.model_validate(response.parsed_json).decisions
                expected = {c['id'] for c in task['input']['candidates']}
                if len(decisions)!=len(expected) or {d.id for d in decisions}!=expected:
                    raise ValueError('Judge IDs missing, duplicated or unknown')
                row['focus'] = {d.id:d.model_dump() for d in decisions if d.id in
                    ({'n20'} if task['source_id']=='E1' else {'edge:5','edge:6'})}
            else:
                plan = MergePlan.model_validate(response.parsed_json)
                known = {n['id'] for n in task['input']['accepted']['nodes']}
                grouped = [nid for group in plan.node_groups for nid in group]
                if any(not g for g in plan.node_groups) or len(grouped)!=len(set(grouped)) or not set(grouped)<=known:
                    raise ValueError('Invalid merge groups')
                row['omitted_ids'] = sorted(known-set(grouped))
                row['focus'] = {'congress_house_same_group':any({'E1:n5','E4:n4'}<=set(g) for g in plan.node_groups),
                                'uncertainties':plan.uncertainties}
            row['structure_valid'] = True
        except ValueError as exc:
            row['structure_valid'] = False
            row['validation_error'] = str(exc)
        report['runs'].append(row)
        persist()
        print(json.dumps({k:row.get(k) for k in ('model','stage','source_id','success','structure_valid','latency_ms','cost_usd','validation_error')},ensure_ascii=False),flush=True)

    async def compare():
        jobs=[]
        for task in tasks:
            baseline = runtime.judgment_model if task['stage']=='judge' else runtime.generation_model
            if not args.skip_current:
                jobs.append(run(task,baseline,'current'))
            jobs.extend(run(task,model,'candidate') for model in args.models)
        await asyncio.gather(*jobs)
    persist()
    asyncio.run(compare())


if __name__ == '__main__':
    main()
