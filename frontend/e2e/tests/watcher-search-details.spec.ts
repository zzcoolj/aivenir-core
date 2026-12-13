import { test, expect, type Page } from '@playwright/test';

const query='Paris protest route announcement';
const goal='When will the next protest happen, and how large could it be?';
const searchEvent={id:'event-002',node_id:'S',input:{candidate_id:'candidate-original',query,search_window:{start:'2026-10-20',end:'2026-10-28'},max_results:10},output:{searches:[{node_id:'candidate-original',query,search_window:{start:'2026-10-20',end:'2026-10-28'},search_results:[{title:'Returned source',url:'https://example.test/article',published_date:'2026-10-27',snippet:'Public announcement.'},{title:'Unsafe URL',url:'javascript:alert(1)',published_date:null}]}],selected:[{id:'W:run:1',label:'Selected source',url:'https://example.test/article',published_date:'2026-10-27'}]}};

async function setup(page:Page,{status='failed',events=[searchEvent],mode='linear',locale='en-US'}:{status?:string;events?:unknown[];mode?:string;locale?:string}={}) {
  const writes:string[]=[];
  page.on('pageerror',error=>{throw error;});
  await page.route('**/api/**',route=>{
    const request=route.request();const path=new URL(request.url()).pathname;
    if(request.method()!=='GET'){writes.push(path);return route.abort();}
    const config={max_total_steps:30,max_branches_per_step:3,search_budget:5,merge_frequency:0};
    if(path.endsWith('/search-ui'))return route.fulfill({json:{id:'search-ui',name:'Project',context:'Preserved background',reasoning_mode:mode,linear_input:{brief:{question:goal,scope:{include:'France and major cities',exclude:''},as_of:'2026-10-20',horizon:'2026-11-19',step_scale:'daily'},knowledge_graph:{nodes:[],edges:[]},uncertainties:[]},stakeholders:[],end_states:[]}});
    if(path.endsWith('/linear/graph'))return route.fulfill({json:{nodes:[{id:'root',label:'Start',node_type:'initial',reasoning_step:0,reality_status:'happened',extra_data:{event_semantics:'kg-coexisting-events-v1'}}],edges:[],current_step:1,frontier_node_ids:[]}});
    if(path.endsWith('/linear/status'))return route.fulfill({json:{is_initialized:true,current_step:1,max_total_steps:30,total_nodes:1,total_edges:0,frontier_count:0,can_advance:false,config}});
    if(path.endsWith('/linear/frontier'))return route.fulfill({json:{frontier_nodes:[],current_step:1,total_nodes:1,total_edges:0}});
    if(path.endsWith('/linear/parameter-definitions'))return route.fulfill({json:{fields:{},brief:{step_scale:'daily',as_of:'2026-10-20',horizon:'2026-11-19'}}});
    if(path.endsWith('/watcher/config'))return route.fulfill({json:{project_id:'search-ui',is_enabled:false,automatic_available:true,current_month_cost:0,total_runs:1,total_marks:0,total_branches_added:0,confidence_threshold:0.7,monthly_budget_usd:5,search_language:'en'}});
    if(path.endsWith('/watcher/runs'))return route.fulfill({json:[{id:'run-original',project_id:'search-ui',status,started_at:'2026-10-28T23:00:00',frontier_count:1,tokens_used:0,cost_usd:0,action:'error',error_message:'Later stage failed',run_data:{events}}]});
    if(path.endsWith('/versions'))return route.fulfill({json:{trees:[],current_version_id:null}});
    if(path.endsWith('/status'))return route.fulfill({json:{has_simulation:true,is_running:false,node_count:1,edge_count:0}});
    return route.fulfill({json:[]});
  });
  await page.goto(`/${locale}/project/search-ui`);
  return writes;
}

test('research goal and recorded failed-run searches are visible without writes',async({page})=>{
  const writes=await setup(page);
  const research=page.getByTestId('research-goal');
  await expect(research).toContainText(goal);
  await expect(research).toContainText('France and major cities');
  await expect(research).toContainText('No exclusions specified');
  await research.getByText('How searches work',{exact:true}).click();
  await expect(research).toContainText('it does not re-search the research goal each round');
  await research.getByText('Full project background',{exact:true}).click();
  await expect(research).toContainText('Preserved background');
  await page.getByRole('button',{name:'View search details'}).click();
  const dialog=page.getByRole('dialog',{name:'View search details'});
  await expect(dialog).toContainText(query);
  await expect(dialog).toContainText('candidate-original');
  await expect(dialog).toContainText('2026-10-20 → 2026-10-28');
  await expect(dialog).not.toContainText(goal);
  await dialog.getByText('Returned search results · 2',{exact:true}).click();
  await expect(dialog.getByRole('link',{name:'Returned source',exact:true})).toHaveAttribute('href','https://example.test/article');
  await expect(dialog.getByRole('link',{name:'Unsafe URL',exact:true})).toHaveCount(0);
  await dialog.getByText('Selected source material · 1',{exact:true}).click();
  await expect(dialog.getByRole('link',{name:'Selected source',exact:true})).toBeVisible();
  await expect(dialog).toContainText('W:run:1');
  await page.keyboard.press('Escape');
  await expect(dialog).not.toBeVisible();
  expect(writes).toEqual([]);
});

test('zero returned results remain distinct from missing records',async({page})=>{
  const empty={...searchEvent,output:{searches:[{...searchEvent.output.searches[0],search_results:[]}],selected:[]}};
  await setup(page,{events:[empty],status:'completed'});
  await page.getByRole('button',{name:'View search details'}).click();
  const dialog=page.getByRole('dialog');
  await dialog.getByText('Returned search results · 0',{exact:true}).click();
  await expect(dialog).toContainText('The search returned 0 results.');
  await dialog.getByText('Selected source material · 0',{exact:true}).click();
  await expect(dialog).toContainText('No usable source material was selected.');
});

for(const status of ['running','failed'])test(`missing records are explicit: ${status}`,async({page})=>{
  await setup(page,{events:[],status});
  await page.getByRole('button',{name:'View search details'}).click();
  const dialog=page.getByRole('dialog');
  await expect(dialog).toContainText(status==='running'?'Execution has not ended.':'This record contains no search details;');
  await expect(dialog.getByTestId('watcher-search-record')).toHaveCount(0);
});

test('Chinese narrow-screen search dialog wraps long queries',async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await setup(page,{locale:'zh-CN'});
  await expect(page.getByRole('heading',{name:'研究目标',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'查看搜索详情'}).click();
  const dialog=page.getByRole('dialog');
  expect(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
  await expect(dialog).toContainText(query);
  await dialog.getByRole('button',{name:'关闭',exact:true}).click();
  await expect(dialog).not.toBeVisible();
});

test('end-state page keeps its background without linear research or Watcher UI',async({page})=>{
  await setup(page,{mode:'end_state_first'});
  await expect(page.getByTestId('research-goal')).toHaveCount(0);
  await expect(page.getByRole('button',{name:'View search details'})).toHaveCount(0);
  await expect(page.getByText('Preserved background',{exact:true})).toBeVisible();
});
