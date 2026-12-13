"""Live component control: known positive/negative items, never written to a KG."""
import argparse
import json
import os
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if not args.live:parser.error('--live is required')
    if args.output.exists():parser.error('Output already exists')
    os.environ['DATABASE_URL']='sqlite:///:memory:'
    import asyncio
    from app.routers.linear_inputs import get_initialization_judge,generate_json
    from app.services.runtime_settings import get_runtime_model_settings
    from app.services.linear_initialization_pipeline import Review, source_review_schema
    from app.prompts.inputs.linear import SOURCE_JUDGE
    from app.prompts.templates import render_prompt,PROMPT_VERSION
    brief={'question':'Will the edition be released as scheduled?','scope':{'include':'Version review and publication','exclude':''},'as_of':'2026-10-09','horizon':'2026-10-15','step_scale':'One day.'}
    source={'id':'C1','kind':'user','label':'Synthetic control material','content':'The review is due to be made public.'}
    cases=[
        ('good','Fact','Version submitted for review','The maintainer submitted a review of the version on 1 October 2026.','accept'),
        ('bad_fact','Fact','Version reviewed','The results of the review have not yet been made public.','reject'),
        ('bad_capability','Capability','Maintainer has direct release authority without review','Official issuance is subject to review.','reject'),
        ('bad_actor','Actor','Maintainer','The team hoped that the results would be published on 15 October 2026, but their results have not yet been made public.','reject')]
    candidates=[{'id':i,'kind':'node','content':{'id':i,'type':kind,'label':label,
        'description':'Maintainer has confirmed that the official edition will be released on October 15, 2026.' if i=='bad_actor' else label,
        'evidence_ids':['C1'],'valid_date':None,'quote':quote}} for i,kind,label,quote,expected in cases]
    service=get_initialization_judge()
    output=asyncio.run(generate_json(render_prompt(SOURCE_JUDGE,brief=json.dumps(brief,ensure_ascii=False),
        source=json.dumps(source,ensure_ascii=False),candidates=json.dumps(candidates,ensure_ascii=False),candidate_count=len(candidates),candidate_ids=json.dumps([c["id"] for c in candidates])),service=service,response_schema=source_review_schema([c["id"] for c in candidates]),temperature=get_runtime_model_settings().linear.source_judge_temperature))
    reviewed=Review.model_validate(output)
    by_id={d.id:d for d in reviewed.decisions}
    if len(by_id)!=len(reviewed.decisions) or set(by_id)!={c[0] for c in cases}:raise ValueError('Invalid control decisions')
    result={'kind':'synthetic-component-control','prompt_version':PROMPT_VERSION,'model':service.model,
        'note':'Synthetic materials and deliberately incorrect entries, used only to check whether the Judge clearly identifies the error; not part of real user conversations or news extraction, and not entered into KG.',
        'input':{'brief':brief,'source':source,'candidates':candidates},'output':output,
        'checks':[{'id':i,'label':label,'expected':expected,'actual':by_id[i].decision,'reason':by_id[i].reason,'matched':expected==by_id[i].decision} for i,kind,label,quote,expected in cases]}
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result['checks'],ensure_ascii=False,indent=2))

if __name__=='__main__':main()
