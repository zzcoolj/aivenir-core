"""Replay fixed source-choice requests with Jev/Gemini; no KG or project writes."""
import argparse
import asyncio
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--requests', type=Path, required=True,
                        help='Saved source-choice comparison containing complete requests')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--llm-model', required=True)
    args = parser.parse_args()
    if not args.live:
        parser.error('--live is required')
    if args.output.exists():
        parser.error('Output already exists')
    os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
    from app.services.judgment_service import JudgmentRequest, JevJudgmentAdapter, LLMJudgmentAdapter
    from app.services.llm_service import LLMService
    from app.prompts.templates import PROMPT_VERSION

    class LowEffortService:
        def __init__(self):
            self.service = LLMService(provider='openrouter', model=args.llm_model)
            self.model = self.service.model

        async def generate(self, *call_args, **kwargs):
            kwargs['reasoning'] = {'effort': 'low'}
            return await self.service.generate(*call_args, **kwargs)

    adapters = {'jev': JevJudgmentAdapter(), 'llm': LLMJudgmentAdapter(LowEffortService())}
    raw = args.requests.read_bytes()
    fixed = json.loads(raw)
    if fixed['prompt_version'] != PROMPT_VERSION:
        parser.error('Prompt version mismatch; review the saved requests before replaying')
    # Validate all inputs before any paid call. Never infer labels from mutable KG IDs.
    cases = [(case, JudgmentRequest.model_validate(case['request'])) for case in fixed['cases']]
    if not cases:
        parser.error('No saved choice requests')
    report = {'kind': 'source-choice-comparison', 'prompt_version': PROMPT_VERSION,
              'requests_sha256': hashlib.sha256(raw).hexdigest(),
              'method': 'Identical saved request per pair. No rewrites, repair, search or KG writes. Gemini low effort; Jev native discrete-choice API.',
              'cases': []}
    args.output.parent.mkdir(parents=True, exist_ok=True)

    def persist():
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')

    async def evaluate(case, request):
        results = await asyncio.gather(*(adapter.judge(request, timeout=90) for adapter in adapters.values()))
        row = {key: case[key] for key in ('source_id', 'candidate_id', 'candidate', 'expected')}
        row.update(request=request.model_dump(), input_id=request.input_id(), results={})
        for label, result in zip(adapters, results):
            assert result.input_id == request.input_id()
            row['results'][label] = asdict(result)
        report['cases'].append(row)
        persist()
        print(json.dumps({'source': row['source_id'], 'id': row['candidate_id'],
            'expected': row['expected'], 'results': {k: {'success': v['success'], 'answer': v['answer'],
            'error': v['error'], 'cost': v['reported_cost_usd']} for k, v in row['results'].items()}}), flush=True)

    async def compare():
        await asyncio.gather(*(evaluate(*case) for case in cases))

    persist()
    asyncio.run(compare())


if __name__ == '__main__':
    main()
