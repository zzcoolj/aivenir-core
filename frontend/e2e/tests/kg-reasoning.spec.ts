import { test, expect } from '@playwright/test';

for (const locale of ['en-US', 'zh-CN']) {
  test(`KG events show assumptions, hide probabilities and have no manual reality action: ${locale}`, async ({page}) => {
    const meta = { window_start:null,window_end:null,next_check_date:'2026-10-18',last_checked_date:'2026-10-11',event_semantics: 'kg-coexisting-events-v1', conditions:['Review complete'], assumptions:['Review happens this week'],
      watcher_validation:{outcome:'unknown',reason:'Insufficient evidence'},
      fact_ids:['kg:r1'], uncertainties:[{id:'g1',question:'Review status unknown'}],
      coexistence:[{first:'c1',second:'c2',relation:'can_cooccur',reason:'Different actions can run in parallel'}] };
    const nodes = [
      {id:'root',label:'Current state',node_type:'initial',probability:1,reasoning_step:0,reality_status:'happened',extra_data:{event_semantics:meta.event_semantics}},
      {id:'c1',label:'Publish release',description:'Release becomes available',node_type:'step',probability:0,reasoning_step:1,is_frontier:true,reality_status:'pending',extra_data:meta},
      {id:'c2',label:'Publish announcement',description:'Announcement published',node_type:'step',probability:0,reasoning_step:1,is_frontier:true,reality_status:'pending',extra_data:meta},
    ];
    let marked = false;
    const config={max_total_steps:3,max_branches_per_step:2,search_budget:5,merge_frequency:0};
    page.on('pageerror',error=>{throw error;});
    await page.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname;
      const status = {project_id:'kg-test',is_initialized:true,current_step:1,max_total_steps:3,total_nodes:3,total_edges:2,frontier_count:2,can_advance:false,max_steps_reached:false,config};
      if(path.endsWith('/mark-reality')) {
        marked=true;
        return route.fulfill({status:403,json:{detail:'Use Watcher evidence validation'}});
      }
      if(path.endsWith('/kg-test')) return route.fulfill({json:{id:'kg-test',name:'KG project',context:'Context',reasoning_mode:'linear',linear_input:{knowledge_graph:{nodes:[],edges:[]},uncertainties:[]},stakeholders:[],end_states:[]}});
      if(path.endsWith('/linear/graph')) return route.fulfill({json:{project_id:'kg-test',nodes,edges:[{id:'e1',source_id:'root',target_id:'c1'},{id:'e2',source_id:'root',target_id:'c2'}],frontier_node_ids:['c1','c2'],current_step:1}});
      if(path.endsWith('/linear/config')) {Object.assign(config,route.request().postDataJSON());return route.fulfill({json:config});}
      if(path.endsWith('/linear/status')) return route.fulfill({json:status});
      if(path.endsWith('/linear/frontier')) return route.fulfill({json:{project_id:'kg-test',current_step:1,frontier_nodes:nodes.slice(1),total_nodes:3,total_edges:2}});
      if(path.endsWith('/linear/parameter-definitions')) return route.fulfill({json:{fields:{max_total_steps:{title:'Maximum rounds',type:'integer',minimum:1,maximum:200,default:10},max_branches_per_step:{title:'Candidates',type:'integer',minimum:1,maximum:3,default:3},search_budget:{title:'Search budget',type:'integer',minimum:1,maximum:20,default:5}},brief:{step_scale:'一周',as_of:'2026-10-09',horizon:'2026-11-03'}}});
      if(path.endsWith('/versions')) return route.fulfill({json:{trees:[],current_version_id:null}});
      if(path.endsWith('/watcher/runs')) return route.fulfill({json:[{id:'mock-run',project_id:'kg-test',status:'completed',started_at:'2026-10-11T12:00:00',frontier_count:3,tokens_used:0,cost_usd:0,action:'no_important_update',reason:'Insufficient evidence',run_data:{candidate_counts:{current:2,previous:1}}}]});
      if(path.endsWith('/watcher/config')) return route.fulfill({json:{project_id:'kg-test',is_active:false,current_month_cost:0,total_runs:0,total_marks:0,total_branches_added:0,confidence_threshold:0.7,monthly_budget_usd:5,search_language:'en'}});
      if(path.endsWith('/status')) return route.fulfill({json:{has_simulation:true,is_running:false,node_count:3,edge_count:2}});
      return route.fulfill({json:[]});
    });
    await page.goto(`/${locale}/project/kg-test`);
    const event=page.getByTestId('node-step-c1');await expect(event).toBeVisible();
    await expect(event.getByTestId('pending-verification-badge')).toHaveText(locale==='en-US'?'Still unverified':'待继续核实');
    await expect(page.getByText(locale==='en-US'?'Selected: current 2 · earlier 1':'本次选中：本轮 2 项 · 往轮 1 项',{exact:true})).toBeVisible();
    await expect(event).not.toContainText('0%');await event.click();
    const details=page.getByTestId('kg-event-details');await expect(details).toContainText('Review complete');
    await expect(details).toContainText(locale==='en-US'?'Prediction time unknown':'预测时间未知');
    await expect(details).toContainText('2026-10-18');await expect(details).toContainText('2026-10-11');
    await expect(details).toContainText('kg:r1');await expect(details).toContainText('Review status unknown');
    await expect(page.getByRole('button',{name:'标记为已发生',exact:true})).toHaveCount(0);
    await expect(page.getByTestId('mark-reality-dialog')).toHaveCount(0);
    expect(marked).toBe(false);
    await expect(page.getByTestId('node-step-c2').getByTestId('pending-verification-badge')).toBeVisible();
    expect(nodes[1].reality_status).toBe('pending');
    expect(nodes[2].reality_status).toBe('pending');
    const settings=page.locator('details').filter({has:page.locator('summary',{hasText:locale==='en-US'?'Run settings':'运行设置'})});
    await settings.locator('summary').click();
    const budget=settings.locator('label').filter({has:page.locator('code',{hasText:/^search_budget$/})}).getByRole('spinbutton');
    await expect(budget).toHaveValue('5');await expect(budget).toHaveAttribute('max','20');await budget.fill('2');
    await settings.getByRole('button',{name:locale==='en-US'?'Save':'保存',exact:true}).click();
    await expect(settings.getByRole('status')).toContainText(locale==='en-US'?'Saved for the next task':'已保存');
    expect(config.search_budget).toBe(2);
    await page.goto(`/${locale}/project/kg-test/edit`);
    await expect(page.locator('textarea').first()).toHaveJSProperty('readOnly',true);
  });
}
