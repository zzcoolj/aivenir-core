/**
 * E2E Test: Side consistency test
 :: Validation of the integrity and correctness of the chart structure
 */

import { test, expect } from '@playwright/test';
import {
  createTestProject,
  cleanupTestProjects,
  runSimulation,
  getGraphData,
  markNodeAsReality,
  regenerateFromReality,
} from '../helpers/api';
import {
  validateGraph,
  validateEdgeReferences,
  validateReachability,
  validateNoDuplicateEdges,
  getGraphStats,
  GraphNode,
  GraphEdge,
} from '../helpers/graph-validation';

test.describe('Edge Consistency Tests', () => {
  // Clean up old test data before all tests
  test.beforeAll(async () => {
    await cleanupTestProjects();
  });

  // Clean up after all tests
  test.afterAll(async () => {
    await cleanupTestProjects();
  });

  test('API edges should have valid source and target references', async () => {
    // Set a longer timeout because the LLM call may be slow.
    test.setTimeout(300000); // 5 min

    // Create projects and run simulations
    const projectId = await createTestProject({
      context: '一家科技初创公司正在寻求 A 轮融资，有 10 名员工，产品已上线。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '创始人', leverage: 9, resistance: 2 },
        { name: '投资人', leverage: 7, resistance: 4 },
      ],
    });

    // Run simulation
    const result = await runSimulation(projectId);
    expect(result.success).toBe(true);

    // Get Graph Data
    const graphData = await getGraphData(projectId);
    const nodes = graphData.nodes as GraphNode[];
    const edges = graphData.edges as GraphEdge[];

    console.log('Graph data:', getGraphStats(nodes, edges));

    // Authentication Edge Reference
    const validationResult = validateEdgeReferences(nodes, edges);

    console.log('Edge reference check:', validationResult);

    expect(validationResult.isValid).toBe(true);
    if (!validationResult.isValid) {
      console.error('Validation errors:', validationResult.errors);
    }
  });

  test('all nodes should be reachable from initial node', async () => {
    test.setTimeout(300000);

    const projectId = await createTestProject({
      context: '一家电商公司正在考虑是否进入海外市场。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: 'CEO', leverage: 9, resistance: 2 },
        { name: '海外团队', leverage: 6, resistance: 5 },
      ],
    });

    await runSimulation(projectId);

    const graphData = await getGraphData(projectId);
    const nodes = graphData.nodes as GraphNode[];
    const edges = graphData.edges as GraphEdge[];

    console.log('Graph statistics:', getGraphStats(nodes, edges));

    const validationResult = validateReachability(nodes, edges);

    console.log('Reachability check:', validationResult);

    expect(validationResult.isValid).toBe(true);
    if (!validationResult.isValid) {
      console.error('Unreachable nodes:', validationResult.errors);
    }
  });

  test('no duplicate edges should exist', async () => {
    test.setTimeout(300000);

    const projectId = await createTestProject({
      context: '一家制造公司正在考虑自动化升级。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '工厂经理', leverage: 7, resistance: 4 },
        { name: '工会代表', leverage: 5, resistance: 8 },
      ],
    });

    await runSimulation(projectId);

    const graphData = await getGraphData(projectId);
    const edges = graphData.edges as GraphEdge[];

    const validationResult = validateNoDuplicateEdges(edges);

    console.log('Duplicate edge check:', validationResult);

    expect(validationResult.isValid).toBe(true);
    if (!validationResult.isValid) {
      console.error('Duplicate edges:', validationResult.errors);
    }
  });

  test('comprehensive graph validation', async () => {
    test.setTimeout(300000);

    const projectId = await createTestProject({
      context: '一家 SaaS 公司正在决定是否进行重大产品重构。团队有 20 人，MRR 为 $100k。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '产品经理', leverage: 8, resistance: 3 },
        { name: '工程团队', leverage: 7, resistance: 5 },
        { name: '客户成功', leverage: 6, resistance: 4 },
      ],
    });

    await runSimulation(projectId);

    const graphData = await getGraphData(projectId);
    const nodes = graphData.nodes as GraphNode[];
    const edges = graphData.edges as GraphEdge[];

    console.log('Full graph statistics:', getGraphStats(nodes, edges));

    // Run Integrated Validation
    const validationResult = validateGraph(nodes, edges);

    console.log('Combined validation results:', validationResult);

    // Check for serious errors
    expect(validationResult.isValid).toBe(true);

    // Print warning (without prejudice to test pass)
    if (validationResult.warnings.length > 0) {
      console.warn('Warnings:', validationResult.warnings);
    }

    if (!validationResult.isValid) {
      console.error('Validation errors:', validationResult.errors);
    }
  });
});

test.describe('Edge Consistency After Operations', () => {
  test.beforeAll(async () => {
    await cleanupTestProjects();
  });

  test.afterAll(async () => {
    await cleanupTestProjects();
  });

  test('edges should remain valid after marking reality', async () => {
    test.setTimeout(300000);

    // Create projects and run simulations
    const projectId = await createTestProject({
      context: '一家游戏公司正在决定下一款游戏的类型。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '创意总监', leverage: 8, resistance: 3 },
        { name: '市场部', leverage: 6, resistance: 5 },
      ],
    });

    await runSimulation(projectId);

    // Fetching Initial Chart Data
    const initialGraphData = await getGraphData(projectId);
    const initialNodes = initialGraphData.nodes as GraphNode[];
    const initialEdges = initialGraphData.edges as GraphEdge[];

    console.log('Graph before marking:', getGraphStats(initialNodes, initialEdges));

    // Found a marked pending step node
    const pendingStepNode = initialNodes.find(
      n => n.node_type === 'step' && n.reality_status === 'pending'
    );

    if (!pendingStepNode) {
      console.log('Skipping: no pending step can be marked.');
      return;
    }

    console.log('Node to mark:', pendingStepNode.id, pendingStepNode.label);

    // Mark as reality
    await markNodeAsReality(projectId, pendingStepNode.id, {
      outcome_type: 'expected',
      actual_outcome: 'E2E 测试标记',
      user_notes: '用于测试边一致性',
    });

    // Get the marked chart data
    const afterMarkGraphData = await getGraphData(projectId);
    const afterMarkNodes = afterMarkGraphData.nodes as GraphNode[];
    const afterMarkEdges = afterMarkGraphData.edges as GraphEdge[];

    console.log('Graph after marking:', getGraphStats(afterMarkNodes, afterMarkEdges));

    // Validation chart structure is still valid.
    const validationResult = validateGraph(afterMarkNodes, afterMarkEdges);

    console.log('Validation after marking:', validationResult);

    expect(validationResult.isValid).toBe(true);
    if (!validationResult.isValid) {
      console.error('Validation errors after marking:', validationResult.errors);
    }
  });

  test('edges should remain valid after regeneration', async () => {
    test.setTimeout(600000); // 10 min because it includes regeneration

    // Create projects and run simulations
    const projectId = await createTestProject({
      context: '一家物流公司正在考虑使用无人机配送。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '运营总监', leverage: 8, resistance: 4 },
        { name: '技术负责人', leverage: 7, resistance: 3 },
      ],
    });

    await runSimulation(projectId);

    // Fetching Initial Chart Data
    const initialGraphData = await getGraphData(projectId);
    const initialNodes = initialGraphData.nodes as GraphNode[];

    console.log('Graph before regeneration:', getGraphStats(initialNodes, initialGraphData.edges as GraphEdge[]));

    // Found a marked pending step node
    const pendingStepNode = initialNodes.find(
      n => n.node_type === 'step' && n.reality_status === 'pending'
    );

    if (!pendingStepNode) {
      console.log('Skipping: no pending step can be marked.');
      return;
    }

    // Mark as reality
    await markNodeAsReality(projectId, pendingStepNode.id, {
      outcome_type: 'different',
      actual_outcome: 'E2E 测试标记 - 不同结果',
      user_notes: '用于测试重新生成后边一致性',
      new_facts: ['发现新情况', '市场变化'],
    });

    // Execute regeneration (path mode)
    const regenResult = await regenerateFromReality(projectId, 'paths');

    console.log('Regeneration result:', regenResult);

    expect(regenResult.success).toBe(true);

    // Fetching regenerated graphic data
    const afterRegenGraphData = await getGraphData(projectId);
    const afterRegenNodes = afterRegenGraphData.nodes as GraphNode[];
    const afterRegenEdges = afterRegenGraphData.edges as GraphEdge[];

    console.log('Graph after regeneration:', getGraphStats(afterRegenNodes, afterRegenEdges));

    // Validation chart structure is still valid.
    const validationResult = validateGraph(afterRegenNodes, afterRegenEdges);

    console.log('Validation after regeneration:', validationResult);

    expect(validationResult.isValid).toBe(true);
    if (!validationResult.isValid) {
      console.error('Validation errors after regeneration:', validationResult.errors);
    }
  });
});

test.describe('UI Graph Rendering Tests', () => {
  test.beforeAll(async () => {
    await cleanupTestProjects();
  });

  test.afterAll(async () => {
    await cleanupTestProjects();
  });

  test('rendered nodes count should match API nodes count', async ({ page }) => {
    test.setTimeout(300000);

    // Create projects and run simulations
    const projectId = await createTestProject({
      context: '一家金融科技公司正在考虑推出新的支付产品。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '产品负责人', leverage: 8, resistance: 3 },
        { name: '合规团队', leverage: 6, resistance: 7 },
      ],
    });

    await runSimulation(projectId);

    // Get API data
    const graphData = await getGraphData(projectId);
    const apiNodes = graphData.nodes as GraphNode[];
    const apiEdges = graphData.edges as GraphEdge[];

    console.log('Graph returned by the API:', getGraphStats(apiNodes, apiEdges));

    // Navigate to Project Page
    await page.goto(`/en-US/project/${projectId}`);
    await page.waitForLoadState('networkidle');

    // Waiting for decision-making tree rendering
    await page.waitForSelector('[data-testid="decision-tree"]', {
      timeout: 30000,
    });

    // Number of statistically rendered nodes
    const initialNodes = await page.locator('[data-testid^="node-initial-"]').count();
    const stepNodes = await page.locator('[data-testid^="node-step-"]').count();
    const endNodes = await page.locator('[data-testid^="node-end-"]').count();
    const keyDecisionNodes = await page.locator('[data-testid^="node-key-decision-"]').count();

    const renderedNodesCount = initialNodes + stepNodes + endNodes + keyDecisionNodes;

    console.log('Rendered node counts:', {
      initialNodes,
      stepNodes,
      endNodes,
      keyDecisionNodes,
      total: renderedNodesCount,
    });

    console.log('API node count:', apiNodes.length);

    // The number of nodes verified by rendering is consistent with the number returned by API.
    expect(renderedNodesCount).toBe(apiNodes.length);
  });

  test('decision tree should render all end states', async ({ page }) => {
    test.setTimeout(300000);

    const projectId = await createTestProject({
      context: '一家餐饮连锁店正在考虑数字化转型。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '总经理', leverage: 9, resistance: 2 },
        { name: '门店经理', leverage: 5, resistance: 6 },
      ],
    });

    await runSimulation(projectId);

    // Get API data
    const graphData = await getGraphData(projectId);
    const apiNodes = graphData.nodes as GraphNode[];
    const apiEndStates = apiNodes.filter(n => n.node_type === 'end_state');

    console.log('API end-state count:', apiEndStates.length);

    // Navigate to Project Page
    await page.goto(`/en-US/project/${projectId}`);
    await page.waitForLoadState('networkidle');

    // Waiting for decision-making tree rendering
    await page.waitForSelector('[data-testid="decision-tree"]', {
      timeout: 30000,
    });

    // Number of final nodes for statistical rendering
    const renderedEndNodes = await page.locator('[data-testid^="node-end-"]').count();

    console.log('Rendered end-state node count:', renderedEndNodes);

    // Check that all finals are being rendered.
    expect(renderedEndNodes).toBe(apiEndStates.length);
  });

  test('end state dashboard should display all active end states', async ({ page }) => {
    test.setTimeout(300000);

    const projectId = await createTestProject({
      context: '一家媒体公司正在考虑订阅制转型。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '内容总监', leverage: 8, resistance: 3 },
        { name: '销售团队', leverage: 6, resistance: 5 },
      ],
    });

    await runSimulation(projectId);

    // Get API data
    const graphData = await getGraphData(projectId);
    const apiEndStates = graphData.end_states || [];
    const activeEndStates = apiEndStates.filter((es: any) => es.probability > 0);

    console.log('Active end-state count:', activeEndStates.length);

    // Navigate to Project Page
    await page.goto(`/en-US/project/${projectId}`);
    await page.waitForLoadState('networkidle');

    // Waiting for final dashboard rendering
    await page.waitForSelector('[data-testid="end-state-dashboard"]', {
      timeout: 30000,
    });

    // Number of final cards that are statistically rendered
    const renderedEndStateCards = await page.locator('[data-testid^="end-state-card-"]').count();

    console.log('Rendered end-state card count:', renderedEndStateCards);

    // Check that all active endings have the corresponding cards.
    expect(renderedEndStateCards).toBe(activeEndStates.length);
  });
});
