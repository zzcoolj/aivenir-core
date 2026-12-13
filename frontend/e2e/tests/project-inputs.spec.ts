import { test, expect } from '@playwright/test';

const draft = {
  success: true,
  name: 'Normalized project name',
  name_english: 'English project title',
  context: 'Current status: Preparing an open source release.',
  stakeholders: [{
    name: 'Maintainer', leverage: 7, resistance: 2, relationship: 10,
    hidden_agenda: 'Collect feedback', leverage_explanation: 'Owns the release',
    resistance_explanation: 'Limited time', relationship_explanation: 'Self',
  }],
  extraction_confidence: 0.8,
  warnings: [],
  raw_extraction: {
    project_name: { value: 'Raw name must not replace normalized name' },
    project_background: { current_status: 'Raw background must not replace context' },
  },
};

for (const scenario of [
  { mode: 'end_state_first', title: 'End-State First', publicInfo: false },
]) {
  test(`normalized inputs reach preview, form and save: ${scenario.mode}, public=${scenario.publicInfo}`, async ({ page }) => {
    const userMessage = 'I am preparing an open source project release.';
    const question = 'Do you mean Company A or Company B?';
    const answer = 'The latter. The budget is not confirmed.';
    const acknowledgement = 'Company B; the budget remains unknown.';
    let chatCalls = 0;
    const unexpectedAPI: string[] = [];
    await page.route('**/api/**', async (route) => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      const json = (data: unknown) => route.fulfill({ status: 200, json: data });
      if (path === '/api/settings/runtime') {
        return json({ connection: { api_key_configured: true, generation_model_configured: true } });
      }
      const inputBase = `/api/inputs/${scenario.mode === 'linear' ? 'linear' : 'end-state'}`;
      if (path === `${inputBase}/chat` || (scenario.publicInfo && path === `${inputBase}/public-chat`)) {
        chatCalls += 1;
        const chatPayload = request.postDataJSON();
        expect(chatPayload.message).toBe(chatCalls === 1 ? userMessage : answer);
        expect(chatPayload.conversation_history).toEqual(chatCalls === 1 ? [] : [
          { role: 'user', content: userMessage }, { role: 'assistant', content: question },
        ]);
        expect(chatPayload).not.toHaveProperty('collected_info');
        if (scenario.publicInfo) {
          expect(chatPayload.missing_info).toEqual(chatCalls === 1 ? [] : ["Budget unknown"]);
          expect(chatPayload.topic).toBe(chatCalls === 1 ? undefined : 'Release tracking');
          expect(chatPayload.search_cache).toEqual(chatCalls === 1 ? [] : [{
            topic: 'Release tracking', query: 'Release tracking', search_results: [],
            searched_at: '2026-10-07T00:00:00Z',
          }]);
        }
        return json({
          ai_message: chatCalls === 1 ? question : acknowledgement,
          topic: chatCalls === 1 ? 'Release tracking' : 'Company B release',
          completeness_score: 0.8, missing_info: ["Budget unknown"], ready_for_extraction: true,
          search_results: [], suggested_turns_remaining: 0,
          search_cache: [{ topic: 'Release tracking', query: 'Release tracking', search_results: [],
            searched_at: '2026-10-07T00:00:00Z' }],
          search_status: chatCalls === 1 ? 'searched' : 'reused', search_notice: '',
        });
      }
      if (path === `${inputBase}/extract`) {
        expect(request.postDataJSON()).toEqual({ messages: [
          { role: 'user', content: userMessage },
          { role: 'assistant', content: question },
          { role: 'user', content: answer },
          { role: 'assistant', content: acknowledgement },
        ], force_extract: true,
          ...(scenario.mode === 'linear' ? {
            missing_info: ['Budget unknown'],
            search_cache: scenario.publicInfo ? [{topic:'Release tracking', query:'Release tracking',
              search_results:[], searched_at:'2026-10-07T00:00:00Z'}] : [],
            ...(scenario.publicInfo ? {topic:'Company B release'} : {}),
          } : {}),
        });
        return json(draft);
      }
      if (path === '/api/projects' && request.method() === 'POST') {
        return route.fulfill({ status: 201, json: {
          ...request.postDataJSON(), id: 'input-flow-project',
          created_at: '2026-01-01T00:00:00', updated_at: '2026-01-01T00:00:00',
        } });
      }
      // Project-detail requests may start after the successful redirect.
      if (path.startsWith('/api/projects/input-flow-project')) {
        return json({ ...draft, id: 'input-flow-project', reasoning_mode: scenario.mode,
          nodes: [], edges: [], end_states: [], initialized: false });
      }
      unexpectedAPI.push(`${request.method()} ${path}`);
      return route.abort();
    });

    await page.goto('/en-US/project/new');
    await page.getByRole('button', { name: new RegExp(scenario.title) }).click();
    if (scenario.publicInfo) await page.getByRole('checkbox').check();
    await page.getByRole('button', { name: 'Continue', exact: true }).click();
    await page.getByPlaceholder('Describe your situation...').fill(userMessage);
    const chatReply = page.waitForResponse(response => /\/inputs\/(end-state|linear)\/(public-)?chat$/.test(response.url()));
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await chatReply;
    await expect(page.getByText(question, { exact: true })).toBeVisible();
    await page.getByPlaceholder('Describe your situation...').fill(answer);
    const secondReply = page.waitForResponse(response => /\/inputs\/(end-state|linear)\/(public-)?chat$/.test(response.url()));
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await secondReply;
    await expect(page.getByText(acknowledgement, { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Generate Now', exact: true }).click();
    await expect(page.getByText(new RegExp(`^${draft.name}`))).toBeVisible();
    await expect(page.getByText(`(${draft.name_english})`, { exact: true })).toBeVisible();
    await expect(page.getByText(draft.context, { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Use This Analysis', exact: true }).click();

    const nameField = page.getByPlaceholder('e.g., SaaS Product Growth Strategy');
    const contextField = page.getByPlaceholder('Describe project background, goals, current status in detail...');
    await expect(nameField).toHaveValue(draft.name);
    await expect(contextField).toHaveValue(draft.context);
    await nameField.fill('Edited project name');
    await contextField.fill('Edited background retained for simulation.');
    const saveRequest = page.waitForRequest(request =>
      new URL(request.url()).pathname === '/api/projects' && request.method() === 'POST');
    await page.getByRole('button', { name: 'Create Project', exact: true }).click();
    const payload = (await saveRequest).postDataJSON();
    expect(payload).toEqual({
      name: 'Edited project name', context: 'Edited background retained for simulation.',
      reasoning_mode: scenario.mode,
      stakeholders: [{ name: 'Maintainer', leverage: 7, resistance: 2, relationship: 10,
        hidden_agenda: 'Collect feedback' }],
      ...(scenario.mode === "linear" ? { is_public_info_mode: scenario.publicInfo } : {}),
      ...(scenario.publicInfo ? { topic: 'Company B release' } : {}),
    });
    expect(unexpectedAPI).toEqual([]);
  });
}



const brief = { question: 'Will the release ship?', scope: { include: 'Release process', exclude: '' }, as_of: '2026-10-07', horizon: 'One month', step_scale: 'One week' };
const initialization = {
  brief,
  knowledge_graph: {
    nodes: [{ id: 'a', type: 'Actor', label: 'Maintainer', description: 'Can publish', evidence_ids: ['E1'] },
      { id: 'c', type: 'Capability', label: 'Publish', description: 'Release authority', evidence_ids: ['E1'] },
      { id: 'f', type: 'Fact', label: 'Waiting for review', description: '', evidence_ids: ['E1'] },
      { id: 'E1', type: 'Evidence', kind: 'search', label: 'Release policy', content: 'R'.repeat(9000) + 'Review required', url: 'https://example.test', published_date: '2026-10-01',
        review: { status: 'reviewed', chunk_ranges:[{index:1,start:0,end:8000,source_chars:9015},{index:2,start:7700,end:9015,source_chars:9015}], skipped_judge_segments:[2], accepted_ids: ['a','c','f','edge:0'], rejected: [{id:'bad',reason:'A prediction is not an observed release.',judge_decision:'reject'}],
          extraction: {nodes:[{id:'bad',type:'Fact',label:'Already released',evidence_ids:['E1'],quote:'May release'}],edges:[]} } }],
    edges: [{ source: 'a', type: 'has_capability', target: 'c', evidence_ids: ['E1'] }],
  },
  uncertainties: [{id:'g1',question:'Review date unknown',status:'open'}],
};

test('linear form searches once, reviews and saves the KG separately', async ({ page }) => {
  const calls: string[] = [];
  let searches = 0;
  await page.route('**/api/**', async route => {
    const request = route.request(); const path = new URL(request.url()).pathname;
    calls.push(path);
    if (path === '/api/inputs/linear/initialize') {
      searches += 1;
      const payload = request.postDataJSON();
      expect(payload.brief.question).toBe('Will my software release be ready next month?');
      expect(payload.brief.scope).toEqual({ include: 'Release process', exclude: 'Marketing' });
      expect(payload.background).toBe('The release is awaiting approval.');
      expect(payload.brief.step_scale).toBe('daily');
      expect(payload).not.toHaveProperty('messages');
      expect(payload).not.toHaveProperty('search_cache');
      return route.fulfill({ json: { name: 'Release', initialization: { ...initialization, brief: payload.brief } } });
    }
    if (path === '/api/inputs/linear/projects') {
      const payload = request.postDataJSON();
      expect(payload.name).toBe('Edited release');
      expect(payload.initialization.knowledge_graph.nodes[0].description).toBe('Owns publishing');
      expect(payload.initialization.knowledge_graph.nodes[2].label).toBe('Awaiting approval');
      expect(payload.initialization.knowledge_graph.nodes[3].id).toBe('E1');
      expect(payload).not.toHaveProperty('stakeholders');
      expect(payload).not.toHaveProperty('context');
      expect(payload.initialization).not.toHaveProperty('current_situation');
      expect(payload.initialization).not.toHaveProperty('evidence');
      return route.fulfill({ status: 201, json: { id: 'linear-init' } });
    }
    if (path.startsWith('/api/projects/linear-init')) return route.fulfill({ json: { id:'linear-init', name:'Release', context:'Situation', reasoning_mode:'linear', stakeholders:[], nodes:[], edges:[], end_states:[], initialized:false } });
    return route.abort();
  });
  await page.goto('/en-US/project/new');
  await page.getByRole('button', { name: /Linear Reasoning/ }).click();
  await expect(page.getByRole('checkbox')).toHaveCount(0);
  await page.getByRole('button', { name: 'Continue', exact: true }).click();
  await page.getByRole('textbox', { name: 'What do you want to predict?', exact:true }).fill('Will my software release be ready next month?');
  await page.getByRole('textbox', { name: 'What aspects do you care about?', exact:true }).fill('Release process');
  await page.getByLabel('Start date', {exact:true}).fill('2026-10-07');
  await page.getByLabel('Predict through', {exact:true}).fill('2026-11-07');
  await expect(page.getByLabel('What should be excluded? (optional)', {exact:true})).toHaveValue('');
  await page.getByLabel('What should be excluded? (optional)', {exact:true}).fill('Marketing');
  await page.getByLabel('What do you already know? (optional)', {exact:true}).fill('The release is awaiting approval.');
  const checkInterval = page.getByLabel('How often should reality be checked?', {exact:true});
  await expect(checkInterval).toHaveValue('weekly');
  await checkInterval.selectOption('daily');
  expect(searches).toBe(0);
  await page.getByRole('button', { name: 'Confirm and search', exact:true }).click();
  await expect(page.getByText('Review initialization', { exact: true })).toBeVisible();
  await expect(page.getByText('Source review', { exact: true })).toBeVisible();
  await expect(page.getByText('Full text processed in 2 segments; all extracted candidates reviewed.',{exact:true})).toBeVisible();
  await expect(page.getByText('One segment contained no relevant candidates; no review model was called.',{exact:true})).toBeVisible();
  await expect(page.getByText(/Not adopted · Already released/)).toContainText('A prediction is not an observed release.');
  await page.getByRole('textbox', { name: 'Project name', exact: true }).fill('Edited release');
  await page.getByRole('textbox', { name: 'Name', exact: true }).nth(2).fill('Awaiting approval');
  await page.getByRole('textbox', { name: 'Meaning and role', exact: true }).first().fill('Owns publishing');
  await page.getByRole('button', { name: 'Confirm and create project', exact: true }).click();
  await expect(page).toHaveURL(/project\/linear-init$/);
  expect(searches).toBe(1);
  expect(calls.some(path => /chat|extract/.test(path))).toBe(false);
});

test('mandatory search failure remains visible and cannot be saved', async ({ page }) => {
  let saves = 0;
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/inputs/linear/initialize') return route.fulfill({ status:503, json:{ detail:'Mandatory search failed; initialization stopped.' } });
    if (path === '/api/inputs/linear/projects') saves += 1;
    return route.abort();
  });
  await page.goto('/en-US/project/new');
  await page.getByRole('button', { name:/Linear Reasoning/ }).click();
  await page.getByRole('button', { name:'Continue', exact:true }).click();
  await page.getByLabel('What do you want to predict?',{exact:true}).fill('Will my software release be ready next month?');
  await page.getByLabel('What aspects do you care about?',{exact:true}).fill('Release process');
  await page.getByLabel('Start date',{exact:true}).fill('2026-10-07');
  await page.getByLabel('Predict through',{exact:true}).fill('2026-11-07');
  await page.getByRole('button', { name:'Confirm and search', exact:true }).click();
  await expect(page.getByRole('alert').filter({ hasText: 'Mandatory search failed' })).toHaveText('Mandatory search failed; initialization stopped.');
  await expect(page.getByRole('button', { name:'Confirm and create project' })).toHaveCount(0);
  expect(saves).toBe(0);
});

test('linear form rejects reversed dates without calling search or AI', async ({page}) => {
  const inputCalls:string[]=[];
  await page.route('**/api/**', route => {
    const path=new URL(route.request().url()).pathname;
    if(path.startsWith('/api/inputs/linear/')) inputCalls.push(path);
    return route.abort();
  });
  await page.goto('/en-US/project/new');
  await page.getByRole('button',{name:/Linear Reasoning/}).click();
  await page.getByRole('button',{name:'Continue',exact:true}).click();
  await page.getByLabel('What do you want to predict?',{exact:true}).fill('Will my software release be ready next month?');
  await page.getByLabel('What aspects do you care about?',{exact:true}).fill('Release process');
  await page.getByLabel('Start date',{exact:true}).fill('2026-10-14');
  await page.getByLabel('Predict through',{exact:true}).fill('2026-10-13');
  await expect(page.getByLabel('What do you already know? (optional)',{exact:true})).toHaveValue('');
  await expect(page.getByLabel('How often should reality be checked?',{exact:true}).locator('option')).toHaveText(['Once a day', 'Once a week']);
  await page.getByRole('button',{name:'Confirm and search',exact:true}).click();
  await expect(page.getByRole('alert').filter({hasText:'The prediction end date'})).toHaveText('The prediction end date must be later than the start date.');
  expect(inputCalls).toEqual([]);
});
