import { test, expect, type Page } from '@playwright/test';
import type { ForecastState } from '../../app/[locale]/forecast-lab/types';
import { readFile } from 'node:fs/promises';

test.use({ channel: 'chrome', video: 'off' });

// Browser controls use intercepted, explicitly synthetic responses. They cannot launch a live run.
async function mockLab(page: Page, failure = false, priorAttempts = false, typedKnowledge = false) {
  const posts: string[] = [];
  let saved: Record<string, unknown> | null = null;
  await page.route('**/api/forecast-lab/**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Methods': 'GET, POST', 'Access-Control-Allow-Headers': 'Content-Type' } });
    if (request.method() === 'POST') {
      posts.push(path);
      if (path.endsWith('/scenarios')) {
        saved = { ...saved, id: 'mock-scenario-run', mode: 'scenarios',
          source_snapshot: { run_id: 'mock-browser-run', knowledge_as_of: '2026-10-31T10:00:00Z', state_sha256: 'fixture', note: 'mock reuse' },
          scenario_graph: { paths: [{ title: '模拟路线', explanation: '模拟：值得观察的变化', conjecture: '模拟：未来事件不是事实', fact_ids: typedKnowledge ? ['capability'] : [], steps: [
            { event: '可能出现新的活动公告', condition: '如果组织者决定公开安排' },
            { event: '可能出现人员聚集', condition: '如果公告得到响应' },
          ] }], limitation: '模拟材料，未新搜索' },
          events: [{ id: 'scenario-event', stage: 'scenarios', title: '生成有条件的情景路线', round: 1, status: 'succeeded', started_at: '2026-10-31T10:00:00Z', input: {}, output: {} }],
        };
        return route.fulfill({ json: saved, headers: { 'Access-Control-Allow-Origin': '*' } });
      }
      const card = request.postDataJSON();
      const state: ForecastState = { as_of: '2026-10-31T10:00:00Z', brief: { target: { id: 'target', question: card.question, answers: ['发生', '未发生'], window_start: card.start_date, window_end: card.end_date }, scope_include: card.scope_include, scope_exclude: card.scope_exclude }, knowledge_graph: { entities: [], facts: [], evidence: [] }, reasoning_graph: { forecasts: [], inquiries: [], resolution: null } };
      if (typedKnowledge) {
        state.knowledge_graph.entities = [{ id: 'actor', name: '模拟机构', type: 'Actor' }, { id: 'place', name: '模拟地点', type: 'Place' }];
        state.knowledge_graph.evidence = [{ id: 'source', title: '模拟来源', url: 'https://example.com/article', content: '模拟机构有权关闭场所，但必须提前公告。', retrieved_at: state.as_of }];
        state.knowledge_graph.facts = [
          { id: 'capability', kind: 'Capability', statement: '模拟机构有权关闭场所', actor_ids: ['actor'], entity_ids: ['actor', 'place'], valid_at: null, relevance: '模拟权限', quotes: [{ evidence_id: 'source', text: '模拟机构有权关闭场所' }] },
          { id: 'constraint', kind: 'Constraint', statement: '模拟机构关闭场所前必须公告', actor_ids: ['actor'], entity_ids: ['actor'], valid_at: null, relevance: '模拟限制', quotes: [{ evidence_id: 'source', text: '必须提前公告' }] },
        ];
      }
      saved = { id: 'mock-browser-run', status: failure ? 'failed' : 'succeeded', round: 1, card, state, events: [{ id: 'event-1', stage: 'search', title: '搜索网页', round: 1, status: failure ? 'failed' : 'succeeded', started_at: state.as_of, input: { query: 'Paris manifestations semaine', reason: 'Mock browser fixture' }, output: { results: [] } }], versions: [], annotations: [], error: failure ? '模拟测试：搜索失败' : null };
      const forecast = { id: 'R1P', assessed_at: state.as_of, answer: null, reason: '模拟浏览器测试：没有足够证据，不判断未发生。', fact_ids: [], inquiry_ids: [], limitation_evidence_ids: [], assumptions: [] };
      if (priorAttempts) {
        saved.round = 3;
        saved.events = [
          { id: 'old-1', stage: 'search', title: '此前失败的搜索', round: 1, status: 'failed', started_at: state.as_of, input: {}, output: {} },
          { id: 'old-2', stage: 'review', title: '此前失败的审核', round: 2, status: 'failed', started_at: state.as_of, input: {}, output: {} },
          { id: 'event-3', stage: 'search', title: '搜索网页', round: 3, status: failure ? 'failed' : 'succeeded', started_at: state.as_of, input: { query: 'Paris manifestations semaine' }, output: { results: [] } },
        ];
        saved.versions = [{ round: 1, state }];
        state.reasoning_graph.forecasts.push({ ...forecast, id: 'old-prediction', answer: '发生', reason: '之前保存的旧判断' });
      }
      if (!failure) state.reasoning_graph.forecasts.push(forecast);
      return route.fulfill({ json: saved, headers: { 'Access-Control-Allow-Origin': '*' } });
    }
    const result = path.endsWith('/status') ? { stages: {}, generation_model: 'mock-only', judgment_model: 'mock-only', provider: 'mock', search_provider: 'mock', model_configured: true, search_configured: true, parameters: { search_results: 10, selected_sources: 5, source_chunk_chars: 8000 }, active_runs: [] } : saved;
    return route.fulfill({ json: result, headers: { 'Access-Control-Allow-Origin': '*' } });
  });
  return posts;
}

async function fillTask(page: Page) {
  await page.getByLabel('你想预测什么？').fill('我想知道本周巴黎的游行会不会出现严重打砸抢。');
  await page.getByLabel('从哪一天开始？').fill('2026-11-02');
  await page.getByLabel('一直预测到哪一天？').fill('2026-11-08');
  await page.getByLabel('这次具体关注哪些地方和事情？').fill('巴黎市内，与游行相关的严重破坏');
  await page.getByLabel('出现什么情况，你才认为事情发生了？').fill('多处破坏并影响交通或商业，有可信现场报道。');
}

test('opening, refreshing and filling the form do not launch a run', async ({ page }) => {
  const posts = await mockLab(page);
  await page.goto('/zh-CN/forecast-lab');
  await expect(page.getByRole('button', { name: '确认任务并开始真实搜索' })).toBeEnabled();
  await fillTask(page);
  expect(posts).toEqual([]);
  await page.reload();
  await expect(page.getByRole('button', { name: '确认任务并开始真实搜索' })).toBeEnabled();
  expect(posts).toEqual([]);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test('typed KG displays actor, capability, source and unknown time without treating a place as an actor', async ({ page }) => {
  const posts = await mockLab(page, false, false, true);
  await page.goto('/zh-CN/forecast-lab');
  await fillTask(page);
  await page.getByRole('button', { name: '确认任务并开始真实搜索' }).click();
  await expect(page.getByRole('heading', { name: '知识图 · 参与方、知识与来源' })).toBeVisible();
  await expect(page.getByText('地点及其他对象：模拟地点', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: '查看 模拟机构', exact: true }).click();
  await expect(page.getByTestId('kg-inspector').getByText('能力 · capability', { exact: true })).toBeVisible();
  await expect(page.getByTestId('kg-inspector').getByText('限制 · constraint', { exact: true })).toBeVisible();
  await page.locator('#fact-capability summary').click();
  await expect(page.locator('#fact-capability').getByText('成立时间：未知', { exact: false })).toBeVisible();
  expect(posts).toEqual(['/api/forecast-lab/runs']);
});

test('scenario nodes expose conditions; refresh and graph controls make no business calls', async ({ page }) => {
  const posts = await mockLab(page, false, false, true);
  await page.goto('/zh-CN/forecast-lab');
  await fillTask(page);
  await page.getByRole('button', { name: '确认任务并开始真实搜索' }).click();
  await page.getByRole('button', { name: '复用当前材料生成情景路线' }).click();
  await expect(page.getByRole('heading', { name: '情景图 · 可能的发展路线' })).toBeVisible();
  await expect(page.getByRole('heading', { name: '对原问题的判断' })).toHaveCount(0);
  await page.getByText('可能出现人员聚集', { exact: true }).click();
  await expect(page.getByText('如果公告得到响应', { exact: true })).toBeVisible();
  await expect(page.getByText('模拟：未来事件不是事实', { exact: true })).toBeVisible();
  await page.locator('#scenario-details').getByRole('link', { name: '查看知识 capability 的原文与来源' }).click();
  const knowledge = page.locator('#fact-capability');
  await expect(knowledge).toHaveAttribute('open', '');
  await expect(knowledge.locator('summary')).toBeFocused();
  await expect(knowledge.getByText('source · 模拟来源', { exact: true })).toBeVisible();
  await expect(knowledge.locator('blockquote')).toHaveText('模拟机构有权关闭场所');
  await expect(knowledge.getByRole('link', { name: '打开来源网页' })).toHaveAttribute('href', 'https://example.com/article');
  await knowledge.getByRole('link', { name: '返回情景说明' }).click();
  await expect(page.locator('#scenario-details')).toBeInViewport();
  await expect(page.getByText('如果公告得到响应', { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('heading', { name: '情景图 · 可能的发展路线' })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(posts).toEqual(['/api/forecast-lab/runs', '/api/forecast-lab/runs/mock-browser-run/scenarios']);
});

test('only the user button launches a run; result and actual query remain inspectable', async ({ page }) => {
  const posts = await mockLab(page);
  await page.goto('/zh-CN/forecast-lab');
  await fillTask(page);
  await page.getByRole('button', { name: '确认任务并开始真实搜索' }).click();
  await expect(page.getByRole('status')).toHaveText('已完成');
  await expect(page.getByText('暂不能判断', { exact: true })).toBeVisible();
  await expect(page.getByText('Paris manifestations semaine', { exact: false }).first()).toBeVisible();
  expect(posts).toEqual(['/api/forecast-lab/runs']);
  await page.reload();
  await expect(page.getByRole('status')).toHaveText('已完成');
  expect(posts).toHaveLength(1);
  await page.evaluate(() => localStorage.clear());
  await page.goto('/zh-CN/forecast-lab?run=mock-browser-run');
  await expect(page.getByRole('status')).toHaveText('已完成');
  expect(posts).toHaveLength(1);
  await page.screenshot({ path: '/private/tmp/aivenir-forecast-lab-result.png', fullPage: true });
});

test('failed run stays visible and never retries automatically', async ({ page }) => {
  const posts = await mockLab(page, true);
  await page.goto('/zh-CN/forecast-lab');
  await fillTask(page);
  await page.getByRole('button', { name: '确认任务并开始真实搜索' }).click();
  await expect(page.getByRole('alert').filter({ hasText: '模拟测试：搜索失败' })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('alert').filter({ hasText: '模拟测试：搜索失败' })).toBeVisible();
  expect(posts).toHaveLength(1);
});

for (const failure of [false, true]) {
  test(`only the latest execution is shown and downloaded, failure=${failure}`, async ({ page }) => {
    const posts = await mockLab(page, failure, true);
    await page.goto('/zh-CN/forecast-lab');
    await fillTask(page);
    await page.getByRole('button', { name: '确认任务并开始真实搜索' }).click();
    await expect(page.getByRole('status')).toHaveText(failure ? '运行失败' : '已完成');
    await expect(page.getByText('此前失败的搜索')).toHaveCount(0);
    await expect(page.getByText('此前失败的审核')).toHaveCount(0);
    await expect(page.getByText(/第 \d+ 轮/)).toHaveCount(0);
    await expect(page.getByRole('heading', { name: '历史快照' })).toHaveCount(0);
    await expect(page.getByText('之前保存的旧判断', { exact: true })).not.toBeVisible();
    await expect(page.getByText('步骤 1', { exact: true })).toBeVisible();
    await expect(page.getByText('步骤 2', { exact: true })).toHaveCount(0);
    if (failure) {
      await expect(page.getByText('本次未保存结果。', { exact: false })).toBeVisible();
      await expect(page.getByRole('heading', { name: '对原问题的判断' })).toHaveCount(0);
    }
    const pending = page.waitForEvent('download');
    await page.getByRole('button', { name: '下载本次记录' }).click();
    const file = await (await pending).path();
    const record = JSON.parse(await readFile(file!, 'utf8'));
    expect(record.events.map((e: { id: string }) => e.id)).toEqual(['event-3']);
    expect(record.versions).toBeUndefined();
    if (failure) expect(record.state).toBeNull();
    expect(posts).toHaveLength(1);
  });
}
