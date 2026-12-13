import { test, expect } from '@playwright/test';
import example from '../../data/kg-example.json';
const initialization = {
  brief: {question:'Release?',scope:{include:'Release',exclude:''},as_of:'2026-10-07',horizon:'2026-11-07',step_scale:'一周'},
  knowledge_graph:{nodes:[
    {id:'a1',type:'Actor',label:'Maintainer',description:'Can publish',evidence_ids:['S1']},
    {id:'c1',type:'Capability',label:'Publish software',description:'Release authority',evidence_ids:['S1']},
    {id:'f1',type:'Fact',label:'Version submitted for review',description:'',evidence_ids:['S1']},
    {id:'S1',type:'Evidence',kind:'search',label:'Release policy',content:'Maintainer can publish. Version submitted for review.',url:'https://example.test',published_date:'2026-10-01'},
  ],edges:[{source:'a1',target:'c1',type:'has_capability',evidence_ids:['S1']}]},uncertainties:['Review status unknown']};
const upload=(value:unknown)=>({name:'knowledge.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(value))});

test('KG shows evidence nodes, facts, sources and interactive layout',async({page})=>{
  const apiCalls:string[]=[];
  await page.route('**/api/**',route=>{apiCalls.push(route.request().url());return route.abort();});
  await page.goto('/en-US/knowledge-graph');
  const canvas=page.getByTestId('kg-canvas');
  await expect(canvas).toHaveAttribute('data-engine','cytoscape-fcose');
  await expect(canvas).toHaveAttribute('data-node-count',String(example.knowledge_graph.nodes.filter(n=>n.type!=='Evidence').length));
  await expect(canvas.locator('canvas').first()).toBeVisible();
  await page.getByRole('button',{name:'Inspect Atlas maintainers',exact:true}).click();
  const inspector=page.getByTestId('kg-inspector');
  await expect(inspector.getByRole('link',{name:'Open source'})).toHaveAttribute('href','https://example.test/atlas/release-plan');
  await page.getByLabel('Show source nodes',{exact:true}).check();
  await page.getByLabel('Search knowledge nodes',{exact:true}).fill('Atlas release plan');
  await page.getByRole('button',{name:/Inspect Atlas release plan/}).click();
  await expect(inspector.getByText('E1 · Atlas release plan')).toBeVisible();
  const before=await canvas.screenshot();
  await page.getByRole('button',{name:'Zoom in knowledge graph',exact:true}).click();
  await expect.poll(async()=> (await canvas.screenshot()).equals(before)).toBe(false);
  await page.getByRole('button',{name:'Expand view',exact:true}).click();
  await expect(page.getByRole('button',{name:'Collapse view',exact:true})).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('button',{name:'Expand view',exact:true})).toBeVisible();
  await page.getByRole('tab',{name:'Facts',exact:true}).click();
  await expect(page.getByRole('tabpanel').locator('article')).toHaveCount(1);
  expect(apiCalls).toEqual([]);
});

test('imported initialization keeps facts and source nodes together',async({page})=>{
  await page.goto('/en-US/knowledge-graph');
  await page.getByLabel('Import KG JSON').setInputFiles(upload(initialization));
  await expect(page.getByTestId('kg-canvas')).toHaveAttribute('data-node-count','3');
  await expect(page.getByTestId('kg-canvas')).toHaveAttribute('data-edge-count','1');
  await page.getByLabel('Show source nodes',{exact:true}).check();
  await expect(page.getByTestId('kg-canvas')).toHaveAttribute('data-node-count','4');
  await expect(page.getByTestId('kg-canvas')).toHaveAttribute('data-edge-count','4');
  await page.getByLabel('Search knowledge nodes',{exact:true}).fill('Release policy');
  await page.getByRole('button',{name:'Inspect Release policy',exact:true}).click();
  await page.getByTestId('kg-inspector').getByText('Read imported material').click();
  await expect(page.getByText('Maintainer can publish. Version submitted for review.',{exact:true})).toBeVisible();
});

test('invalid evidence references preserve current graph; empty KG loads',async({page})=>{
  await page.goto('/en-US/knowledge-graph');
  await page.getByLabel('Import KG JSON').setInputFiles(upload({initialization}));
  const bad={nodes:[{id:'a1',type:'Actor',label:'Actor',evidence_ids:['missing']}],edges:[]};
  await page.getByLabel('Import KG JSON').setInputFiles(upload(bad));
  await expect(page.locator('main [role="alert"]')).toBeVisible();
  await expect(page.getByTestId('kg-canvas')).toHaveAttribute('data-node-count','3');
  await page.getByLabel('Import KG JSON').setInputFiles(upload({nodes:[],edges:[]}));
  await expect(page.getByText('The KG is empty.')).toBeVisible();
});

test('saved linear projects expose KG; end-state projects do not',async({page})=>{
  page.on('pageerror',error=>{throw error;});
  const render=async(mode:string)=>{
    await page.route('**/api/**',route=>{
      const path=new URL(route.request().url()).pathname;
      if(path.endsWith('/viewer-test'))return route.fulfill({json:{id:'viewer-test',name:'Viewer project',context:'Context',reasoning_mode:mode,linear_input:initialization,stakeholders:[],nodes:[],edges:[],end_states:[],initialized:false}});
      if(path.endsWith('/linear/parameter-definitions')) return route.fulfill({json:{fields:{max_total_steps:{title:'Maximum rounds',type:'integer',minimum:1,maximum:200,default:10},max_branches_per_step:{title:'Candidates',type:'integer',minimum:1,maximum:3,default:3},search_budget:{title:'Search budget',type:'integer',minimum:1,maximum:20,default:5}},brief:{step_scale:'一周',as_of:'2026-10-09',horizon:'2026-11-03'}}});
      if(path.endsWith('/versions'))return route.fulfill({json:{trees:[],current_version_id:null}});
      if(path.endsWith('/watcher/config'))return route.fulfill({json:{project_id:'viewer-test',current_month_cost:0,total_runs:0,total_marks:0,total_branches_added:0,confidence_threshold:0.7,monthly_budget_usd:5,search_language:'en'}});
      if(path.endsWith('/status'))return route.fulfill({json:{initialized:false,is_initialized:false,has_simulation:false,is_running:false,frontier_nodes:[],total_nodes:0,total_edges:0}});
      return route.fulfill({json:[]});
    });await page.goto('/en-US/project/viewer-test');
  };
  await render('linear');await page.getByRole('button',{name:'Knowledge graph · KG · 4 nodes'}).click();
  await expect(page.getByTestId('kg-canvas')).toHaveAttribute('data-node-count','3');
  await page.unroute('**/api/**');await render('end_state_first');
  await expect(page.getByRole('button',{name:'Knowledge graph · KG · 4 nodes'})).toHaveCount(0);
});

test('Chinese mobile viewer remains readable',async({page})=>{
  await page.setViewportSize({width:390,height:844});await page.goto('/zh-CN/knowledge-graph');
  await page.getByRole('button',{name:'查看 Atlas maintainers',exact:true}).click();
  await expect(page.getByTestId('kg-inspector').getByRole('heading',{name:'Atlas maintainers',exact:true})).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
});

test('French viewer labels are translated',async({page})=>{
  await page.goto('/fr-FR/knowledge-graph');
  await expect(page.getByRole('heading',{name:'Graphe de connaissances · KG',exact:true}).first()).toBeVisible();
  await expect(page.getByRole('tab',{name:'Faits',exact:true})).toBeVisible();
  await expect(page.getByLabel('Afficher les nœuds sources',{exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Agrandir la vue',exact:true})).toBeVisible();
});


test('dark mobile graph controls stay readable and within the viewport',async({page})=>{
  await page.emulateMedia({colorScheme:'dark'});
  await page.setViewportSize({width:390,height:844});
  await page.goto('/en-US/knowledge-graph');
  const control=page.getByRole('button',{name:'Fit graph',exact:true});
  const contrast=await control.evaluate(button=>{
    const fg=getComputedStyle(button).color.match(/[\d.]+/g)!.slice(0,3).map(Number);
    const bg=getComputedStyle(button.parentElement!).backgroundColor.match(/[\d.]+/g)!.slice(0,3).map(Number);
    const luminance=(rgb:number[])=>rgb.map(v=>{const s=v/255;return s<=0.04045?s/12.92:((s+0.055)/1.055)**2.4;}).reduce((sum,v,i)=>sum+v*[0.2126,0.7152,0.0722][i],0);
    const a=luminance(fg),b=luminance(bg);return (Math.max(a,b)+0.05)/(Math.min(a,b)+0.05);
  });
  expect(contrast).toBeGreaterThanOrEqual(4.5);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
});


test('focusing relations brings the expanded mobile canvas below its sticky header',async({page})=>{
  await page.setViewportSize({width:855,height:827});
  await page.goto('/en-US/knowledge-graph');
  await page.getByRole('button',{name:'Expand view',exact:true}).click();
  await page.getByRole('button',{name:'Inspect Atlas maintainers',exact:true}).click();
  await page.getByRole('button',{name:'Focus relations',exact:true}).click();
  const geometry=await page.getByTestId('kg-canvas').evaluate(el=>{
    const box=el.getBoundingClientRect(),section=el.closest('section')!;
    return {top:box.top,bottom:box.bottom,headerBottom:section.firstElementChild!.getBoundingClientRect().bottom,viewport:innerHeight};
  });
  expect(geometry.top).toBeGreaterThanOrEqual(geometry.headerBottom);
  expect(geometry.bottom).toBeLessThanOrEqual(geometry.viewport);
});
