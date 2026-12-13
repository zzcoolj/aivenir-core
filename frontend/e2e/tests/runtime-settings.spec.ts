import {test,expect} from '@playwright/test';

test('settings display backend limits and save effective linear parameters',async({page})=>{
  const values={search_results:10,selected_sources:5,extraction_temperature:0.2,source_judge_temperature:0.7,pipeline_max_tokens:8192,pipeline_timeout:90,generation_temperature:0.7,generation_max_tokens:4096,generation_timeout:240};
  const definitions=Object.fromEntries(Object.entries(values).map(([key,value])=>[key,{title:key,type:key.includes('temperature')?'number':'integer',minimum:key.includes('temperature')?0:1,maximum:key.includes('temperature')?1:key.includes('tokens')?8192:key.includes('timeout')?600:key==='selected_sources'?10:20,default:value}]));
  const data={models:{provider:'openrouter',generation_model:'example/gen',judgment_model:'example/judge',jev_model:'',judgment_mode:'llm',updated_at:null},linear:{values,definitions},search:{provider:'tavily',choices:['tavily','exa'],api_key_configured:true},connection:{provider:'openrouter',api_key_configured:true,generation_model_configured:true},judgment:{mode:'llm',mode_is_active_in_project_workflows:true},safeguards:{max_requests_per_process:100,max_reported_cost_usd_per_process:1,max_concurrency:2,max_input_chars:120000,max_output_tokens:8192,automatic_retries:true,transient_retry_attempts:1,transient_retry_delay_seconds:1,max_uncertain_charge_events_per_process:1},write_access:true};
  let submitted:Record<string,unknown>|undefined;
  await page.route('**/api/settings/runtime',async route=>{
    if(route.request().method()==='PUT') {submitted=route.request().postDataJSON();return route.fulfill({json:{...data,linear:{...data.linear,values:submitted!.linear}}});}
    return route.fulfill({json:data});
  });
  await page.goto('/zh-CN/settings');
  await expect(page.getByRole('heading',{name:'线性流程高级设置'})).toBeVisible();
  const field=page.locator('label').filter({has:page.locator('code',{hasText:/^selected_sources$/})}).getByRole('spinbutton');
  await expect(field).toHaveAttribute('max','10');await field.fill('2');
  await page.getByRole('button',{name:'保存本机设置',exact:true}).click();
  await expect.poll(()=>submitted?.linear).toMatchObject({selected_sources:2,search_results:10});
  expect(submitted).not.toHaveProperty('api_key');
});
