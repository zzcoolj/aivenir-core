/**
 * E2E Test: Real marking process test
 :: Complete process to verify that user-marked nodes are realistic
 */

import { test, expect } from '@playwright/test';
import {
  createTestProject,
  cleanupTestProjects,
  runSimulation,
  getGraphData,
  markNodeAsReality,
} from '../helpers/api';
import {
  validateGraph,
  getGraphStats,
  GraphNode,
  GraphEdge,
} from '../helpers/graph-validation';

test.describe('Reality Marking UI Flow', () => {
  test.beforeAll(async () => {
    await cleanupTestProjects();
  });

  test.afterAll(async () => {
    await cleanupTestProjects();
  });

  test('should show mark reality dialog when clicking a pending node', async ({ page }) => {
    test.setTimeout(300000);

    // Create projects and run simulations
    const projectId = await createTestProject({
      context: '一家电商公司正在考虑是否推出自有品牌产品。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '电商负责人', leverage: 8, resistance: 3 },
        { name: '供应链经理', leverage: 6, resistance: 5 },
      ],
    });

    await runSimulation(projectId);

    // Fetching graphic data to find a clickable node
    const graphData = await getGraphData(projectId);
    const nodes = graphData.nodes as GraphNode[];

    // Found first pending step
    const pendingStepNode = nodes.find(
      n => n.node_type === 'step' && n.reality_status === 'pending'
    );

    if (!pendingStepNode) {
      console.log('Skipping: no pending step can be marked.');
      return;
    }

    console.log('Node under test:', pendingStepNode.id, pendingStepNode.label);

    // Navigate to Project Page
    await page.goto(`/en-US/project/${projectId}`);
    await page.waitForLoadState('networkidle');

    // Waiting for decision-making tree rendering
    await page.waitForSelector('[data-testid="decision-tree"]', { timeout: 30000 });

    // Waiting for node rendering
    const nodeSelector = `[data-testid="node-step-${pendingStepNode.id}"]`;
    await page.waitForSelector(nodeSelector, { timeout: 10000 });

    // Click Node
    await page.click(nodeSelector);

    // Waiting for the popup frame to appear
    // Note: The first one that appears is NodeDetailPopover, not MarkRealityDialog.
    // You need to click the Mark reality button in the popup box
    await page.waitForTimeout(500); // Waiting for popover rendering

    // Find and click the Mark Reality button
    const markRealityButton = page.getByRole('button', { name: /标记|Mark/i });
    if (await markRealityButton.isVisible()) {
      await markRealityButton.click();

      // Waiting for MarkRealityDialog now.
      await page.waitForSelector('[data-testid="mark-reality-dialog"]', {
        timeout: 5000,
      });

      // Authentication dialogue appearance
      const dialog = page.locator('[data-testid="mark-reality-dialog"]');
      await expect(dialog).toBeVisible();

      console.log('✅ The reality dialog opened.');
    } else {
      console.log('The reality button is hidden. This node may be outside the frontier.');
    }
  });

  test('should update node status after marking as happened via API', async ({ page }) => {
    test.setTimeout(300000);

    // Create projects and run simulations
    const projectId = await createTestProject({
      context: '一家教育公司正在考虑推出在线课程平台。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '教务主任', leverage: 8, resistance: 4 },
        { name: '技术团队', leverage: 7, resistance: 3 },
      ],
    });

    await runSimulation(projectId);

    // Get Graph Data
    const initialGraphData = await getGraphData(projectId);
    const initialNodes = initialGraphData.nodes as GraphNode[];

    console.log('Initial graph:', getGraphStats(initialNodes, initialGraphData.edges as GraphEdge[]));

    // Found a marked pending step node
    const pendingStepNode = initialNodes.find(
      n => n.node_type === 'step' && n.reality_status === 'pending'
    );

    if (!pendingStepNode) {
      console.log('Skipping: no pending step can be marked.');
      return;
    }

    // Mark nodes through API.
    await markNodeAsReality(projectId, pendingStepNode.id, {
      outcome_type: 'expected',
      actual_outcome: 'E2E 测试 - 标记为已发生',
    });

    // Navigate to Project Page
    await page.goto(`/en-US/project/${projectId}`);
    await page.waitForLoadState('networkidle');

    // Waiting for decision-making tree rendering
    await page.waitForSelector('[data-testid="decision-tree"]', { timeout: 30000 });

    // Get updated graphic data
    const updatedGraphData = await getGraphData(projectId);
    const updatedNodes = updatedGraphData.nodes as GraphNode[];

    // Found Marked Nodes
    const markedNode = updatedNodes.find(n => n.id === pendingStepNode.id);

    // Authentication node status to happen
    expect(markedNode).toBeDefined();
    expect(markedNode!.reality_status).toBe('happened');

    console.log('✅ The node was marked as happened.');

    // Validation chart structure is still valid.
    const validationResult = validateGraph(updatedNodes, updatedGraphData.edges as GraphEdge[]);
    expect(validationResult.isValid).toBe(true);

    console.log('✅ Graph structure checks passed.');
  });
});

test.describe('Sibling Node Exclusion', () => {
  test.beforeAll(async () => {
    await cleanupTestProjects();
  });

  test.afterAll(async () => {
    await cleanupTestProjects();
  });

  test('sibling nodes should be excluded after marking one branch', async () => {
    test.setTimeout(300000);

    // Create projects and run simulations
    const projectId = await createTestProject({
      context: '一家咨询公司正在决定是否开设海外分部。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '合伙人', leverage: 9, resistance: 2 },
        { name: '财务总监', leverage: 7, resistance: 6 },
      ],
    });

    await runSimulation(projectId);

    // Fetching Initial Chart Data
    const initialGraphData = await getGraphData(projectId);
    const initialNodes = initialGraphData.nodes as GraphNode[];
    const initialEdges = initialGraphData.edges as GraphEdge[];

    console.log('Initial graph:', getGraphStats(initialNodes, initialEdges));

    // Build Parent-Child Relationship Chart
    const childrenMap = new Map<string, string[]>();
    for (const edge of initialEdges) {
      if (!childrenMap.has(edge.source)) {
        childrenMap.set(edge.source, []);
      }
      childrenMap.get(edge.source)!.push(edge.target);
    }

    // Finds a parent point with multiple child nodes and selects one of the subnode tags
    let targetNode: GraphNode | undefined;
    let siblingNodes: string[] = [];

    for (const [parentId, children] of childrenMap.entries()) {
      if (children.length >= 2) {
        // Found parent node with multiple child nodes
        const pendingChildren = children.filter(childId => {
          const child = initialNodes.find(n => n.id === childId);
          return child && child.node_type === 'step' && child.reality_status === 'pending';
        });

        if (pendingChildren.length >= 2) {
          targetNode = initialNodes.find(n => n.id === pendingChildren[0]);
          siblingNodes = pendingChildren.slice(1);
          break;
        }
      }
    }

    if (!targetNode || siblingNodes.length === 0) {
      console.log('Skipping: no markable node has siblings.');
      return;
    }

    console.log('Node to mark:', targetNode.id, targetNode.label);
    console.log('Sibling nodes:', siblingNodes);

    // Mark Nodes
    await markNodeAsReality(projectId, targetNode.id, {
      outcome_type: 'expected',
      actual_outcome: 'E2E 测试 - 验证兄弟节点排除',
    });

    // Get updated graphic data
    const updatedGraphData = await getGraphData(projectId);
    const updatedNodes = updatedGraphData.nodes as GraphNode[];

    // Check the bro node out.
    let excludedCount = 0;
    for (const siblingId of siblingNodes) {
      const siblingNode = updatedNodes.find(n => n.id === siblingId);
      if (siblingNode && siblingNode.reality_status === 'excluded') {
        excludedCount++;
      }
    }

    console.log(`Excluded ${excludedCount} of ${siblingNodes.length} sibling nodes.`);

    // At least some bro nodes should be ruled out.
    expect(excludedCount).toBeGreaterThan(0);

    console.log('✅ Sibling exclusion checks passed.');
  });
});

test.describe('Reality Marking Graph Integrity', () => {
  test.beforeAll(async () => {
    await cleanupTestProjects();
  });

  test.afterAll(async () => {
    await cleanupTestProjects();
  });

  test('graph should remain valid after multiple markings', async () => {
    test.setTimeout(300000);

    // Create projects and run simulations
    const projectId = await createTestProject({
      context: '一家制药公司正在决定是否进入生物制药领域。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '研发总监', leverage: 9, resistance: 3 },
        { name: '临床团队', leverage: 7, resistance: 4 },
      ],
    });

    await runSimulation(projectId);

    // Fetching Initial Chart Data
    let graphData = await getGraphData(projectId);
    let nodes = graphData.nodes as GraphNode[];
    let edges = graphData.edges as GraphEdge[];

    console.log('Initial graph:', getGraphStats(nodes, edges));

    // Do multiple tags
    const markingsCount = 2;
    for (let i = 0; i < markingsCount; i++) {
      // Found a marked pending step node
      const pendingStepNode = nodes.find(
        n => n.node_type === 'step' && n.reality_status === 'pending'
      );

      if (!pendingStepNode) {
        console.log(`Mark ${i + 1}: no node can be marked.`);
        break;
      }

      console.log(`Mark ${i + 1}: ${pendingStepNode.id} - ${pendingStepNode.label}`);

      // Mark Nodes
      await markNodeAsReality(projectId, pendingStepNode.id, {
        outcome_type: 'expected',
        actual_outcome: `E2E 测试 - 第 ${i + 1} 次标记`,
      });

      // Retrieving chart data
      graphData = await getGraphData(projectId);
      nodes = graphData.nodes as GraphNode[];
      edges = graphData.edges as GraphEdge[];

      console.log(`Graph after mark ${i + 1}:`, getGraphStats(nodes, edges));

      // Authenticate Chart Structure
      const validationResult = validateGraph(nodes, edges);

      if (!validationResult.isValid) {
        console.error(`Validation failed after mark ${i + 1}:`, validationResult.errors);
      }

      expect(validationResult.isValid).toBe(true);
    }

    console.log('✅ The graph remained valid after multiple marks.');
  });

  test('happened nodes should be preserved after operations', async () => {
    test.setTimeout(300000);

    // Create projects and run simulations
    const projectId = await createTestProject({
      context: '一家零售公司正在考虑开设线下体验店。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '零售总监', leverage: 8, resistance: 4 },
        { name: '运营团队', leverage: 6, resistance: 5 },
      ],
    });

    await runSimulation(projectId);

    // Fetching Initial Chart Data
    let graphData = await getGraphData(projectId);
    let nodes = graphData.nodes as GraphNode[];

    // Found a marked node and mark it
    const pendingStepNode = nodes.find(
      n => n.node_type === 'step' && n.reality_status === 'pending'
    );

    if (!pendingStepNode) {
      console.log('Skipping: no node can be marked.');
      return;
    }

    const markedNodeId = pendingStepNode.id;

    // Mark Nodes
    await markNodeAsReality(projectId, markedNodeId, {
      outcome_type: 'expected',
      actual_outcome: 'E2E 测试 - 验证 happened 节点保留',
    });

    // Retrieving chart data
    graphData = await getGraphData(projectId);
    nodes = graphData.nodes as GraphNode[];

    // Verify marked node state to happen
    const markedNode = nodes.find(n => n.id === markedNodeId);
    expect(markedNode).toBeDefined();
    expect(markedNode!.reality_status).toBe('happened');

    // Mark another node.
    const anotherPendingNode = nodes.find(
      n => n.node_type === 'step' && n.reality_status === 'pending'
    );

    if (anotherPendingNode) {
      await markNodeAsReality(projectId, anotherPendingNode.id, {
        outcome_type: 'expected',
        actual_outcome: 'E2E 测试 - 第二次标记',
      });

      // Retrieving chart data
      graphData = await getGraphData(projectId);
      nodes = graphData.nodes as GraphNode[];

      // Verify that the first marked node is still happening
      const firstMarkedNode = nodes.find(n => n.id === markedNodeId);
      expect(firstMarkedNode).toBeDefined();
      expect(firstMarkedNode!.reality_status).toBe('happened');

      console.log('✅ Nodes marked as happened persisted after later operations.');
    }
  });
});
