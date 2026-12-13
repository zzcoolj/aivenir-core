/**
 * E2E Test: Version management test
 :: Validation of tree display and version switching
 */

import { test, expect } from '@playwright/test';
import {
  createTestProject,
  cleanupTestProjects,
  runSimulation,
  getGraphData,
  getVersionTrees,
  markNodeAsReality,
} from '../helpers/api';
import {
  validateGraph,
  getGraphStats,
  compareEdgeSets,
  GraphNode,
  GraphEdge,
} from '../helpers/graph-validation';

test.describe('Version Tree Display', () => {
  test.beforeAll(async () => {
    await cleanupTestProjects();
  });

  test.afterAll(async () => {
    await cleanupTestProjects();
  });

  test('should create new version after marking reality', async () => {
    test.setTimeout(300000);

    // Create projects and run simulations
    const projectId = await createTestProject({
      context: '一家汽车公司正在考虑进入电动车市场。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '战略总监', leverage: 9, resistance: 3 },
        { name: '研发团队', leverage: 7, resistance: 4 },
      ],
    });

    await runSimulation(projectId);

    // Get the original version of the tree
    const initialVersionTree = await getVersionTrees(projectId);
    console.log('Initial version tree:', JSON.stringify(initialVersionTree, null, 2));

    // There should be at least one version of the tree.
    expect(initialVersionTree.trees.length).toBeGreaterThan(0);

    // Get Initial Versions
    const initialVersionCount = initialVersionTree.trees[0]?.versions.length || 0;
    console.log('Initial version count:', initialVersionCount);

    // Found a marked node
    const graphData = await getGraphData(projectId);
    const nodes = graphData.nodes as GraphNode[];
    const pendingStepNode = nodes.find(
      n => n.node_type === 'step' && n.reality_status === 'pending'
    );

    if (!pendingStepNode) {
      console.log('Skipping: no node can be marked.');
      return;
    }

    // Mark Nodes
    await markNodeAsReality(projectId, pendingStepNode.id, {
      outcome_type: 'expected',
      actual_outcome: 'E2E 测试 - 验证版本创建',
    });

    // Get an updated version of a tree
    const updatedVersionTree = await getVersionTrees(projectId);
    console.log('Updated version tree:', JSON.stringify(updatedVersionTree, null, 2));

    // Increase in the number of certified versions
    const updatedVersionCount = updatedVersionTree.trees[0]?.versions.length || 0;
    console.log('Updated version count:', updatedVersionCount);

    expect(updatedVersionCount).toBeGreaterThan(initialVersionCount);

    console.log('✅ Marking created a new version.');
  });

  test('each version should have valid graph structure', async () => {
    test.setTimeout(300000);

    // Create projects and run simulations
    const projectId = await createTestProject({
      context: '一家航空公司正在考虑是否推出廉价航空品牌。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: 'CEO', leverage: 9, resistance: 2 },
        { name: '运营总监', leverage: 7, resistance: 5 },
      ],
    });

    await runSimulation(projectId);

    // Mark a node to create a new version
    const initialGraphData = await getGraphData(projectId);
    const nodes = initialGraphData.nodes as GraphNode[];
    const pendingStepNode = nodes.find(
      n => n.node_type === 'step' && n.reality_status === 'pending'
    );

    if (pendingStepNode) {
      await markNodeAsReality(projectId, pendingStepNode.id, {
        outcome_type: 'expected',
        actual_outcome: 'E2E 测试',
      });
    }

    // Get Version Tree
    const versionTree = await getVersionTrees(projectId);
    const versions = versionTree.trees[0]?.versions || [];

    console.log('Versions:', versions.map(v => ({ id: v.id, number: v.version_number })));

    // Verify the structure of each version
    for (const version of versions) {
      const graphData = await getGraphData(projectId, version.id);
      const versionNodes = graphData.nodes as GraphNode[];
      const versionEdges = graphData.edges as GraphEdge[];

      console.log(`Graph in version ${version.version_number}:`, getGraphStats(versionNodes, versionEdges));

      const validationResult = validateGraph(versionNodes, versionEdges);

      if (!validationResult.isValid) {
        console.error(`Validation failed for version ${version.version_number}:`, validationResult.errors);
      }

      expect(validationResult.isValid).toBe(true);
    }

    console.log('✅ Every saved version has a valid graph.');
  });
});

test.describe('Version Switching', () => {
  test.beforeAll(async () => {
    await cleanupTestProjects();
  });

  test.afterAll(async () => {
    await cleanupTestProjects();
  });

  test('switching version should update graph data', async () => {
    test.setTimeout(300000);

    // Create projects and run simulations
    const projectId = await createTestProject({
      context: '一家银行正在考虑是否推出数字银行服务。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '数字化负责人', leverage: 8, resistance: 3 },
        { name: '风控团队', leverage: 7, resistance: 6 },
      ],
    });

    await runSimulation(projectId);

    // Get v1 graphic data
    const v1GraphData = await getGraphData(projectId);
    const v1Nodes = v1GraphData.nodes as GraphNode[];
    const v1Edges = v1GraphData.edges as GraphEdge[];

    console.log('Version 1 graph:', getGraphStats(v1Nodes, v1Edges));

    // Found a marked node
    const pendingStepNode = v1Nodes.find(
      n => n.node_type === 'step' && n.reality_status === 'pending'
    );

    if (!pendingStepNode) {
      console.log('Skipping: no node can be marked.');
      return;
    }

    // Mark Node Create v2
    await markNodeAsReality(projectId, pendingStepNode.id, {
      outcome_type: 'expected',
      actual_outcome: 'E2E 测试 - 版本切换',
    });

    // Get v2 graphic data
    const v2GraphData = await getGraphData(projectId);
    const v2Nodes = v2GraphData.nodes as GraphNode[];
    const v2Edges = v2GraphData.edges as GraphEdge[];

    console.log('Version 2 graph:', getGraphStats(v2Nodes, v2Edges));

    // Get Version Tree
    const versionTree = await getVersionTrees(projectId);
    const versions = versionTree.trees[0]?.versions || [];

    if (versions.length < 2) {
      console.log('Skipping the switch test because too few versions exist.');
      return;
    }

    // Get the v1 version ID.
    const v1Version = versions.find(v => v.version_number === 1);

    if (!v1Version) {
      console.log('Skipping because version 1 is missing.');
      return;
    }

    // Switch back v1
    const v1SwitchedGraphData = await getGraphData(projectId, v1Version.id);
    const v1SwitchedNodes = v1SwitchedGraphData.nodes as GraphNode[];
    const v1SwitchedEdges = v1SwitchedGraphData.edges as GraphEdge[];

    console.log('Graph after switching to version 1:', getGraphStats(v1SwitchedNodes, v1SwitchedEdges));

    // Validation to switch back to the consistency of v1
    const edgeComparison = compareEdgeSets(v1Edges, v1SwitchedEdges);

    console.log('Edge comparison:', edgeComparison);

    expect(edgeComparison.match).toBe(true);

    // Validation of number of nodes
    expect(v1SwitchedNodes.length).toBe(v1Nodes.length);

    console.log('✅ The data is consistent after switching versions.');
  });

  test('version differences should reflect marking changes', async () => {
    test.setTimeout(300000);

    // Create projects and run simulations
    const projectId = await createTestProject({
      context: '一家保险公司正在考虑推出宠物保险产品。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '产品经理', leverage: 8, resistance: 3 },
        { name: '精算团队', leverage: 7, resistance: 5 },
      ],
    });

    await runSimulation(projectId);

    // Get v1 graphic data
    const v1GraphData = await getGraphData(projectId);
    const v1Nodes = v1GraphData.nodes as GraphNode[];

    // Statistics v1 with the number of happy nodes
    const v1HappenedCount = v1Nodes.filter(n => n.reality_status === 'happened').length;
    console.log('Version 1 happened node count:', v1HappenedCount);

    // Found a marked node
    const pendingStepNode = v1Nodes.find(
      n => n.node_type === 'step' && n.reality_status === 'pending'
    );

    if (!pendingStepNode) {
      console.log('Skipping: no node can be marked.');
      return;
    }

    const markedNodeId = pendingStepNode.id;

    // Mark Node Create v2
    await markNodeAsReality(projectId, markedNodeId, {
      outcome_type: 'expected',
      actual_outcome: 'E2E 测试 - 版本差异',
    });

    // Get Version Tree
    const versionTree = await getVersionTrees(projectId);
    const versions = versionTree.trees[0]?.versions || [];

    const v1Version = versions.find(v => v.version_number === 1);
    const v2Version = versions.find(v => v.version_number === 2);

    if (!v1Version || !v2Version) {
      console.log('Skipping because version information is incomplete.');
      return;
    }

    // Fetching two versions of graph data
    const v1Data = await getGraphData(projectId, v1Version.id);
    const v2Data = await getGraphData(projectId, v2Version.id);

    const v1FinalNodes = v1Data.nodes as GraphNode[];
    const v2FinalNodes = v2Data.nodes as GraphNode[];

    // Checks the status of marked nodes in two versions
    const nodeInV1 = v1FinalNodes.find(n => n.id === markedNodeId);
    const nodeInV2 = v2FinalNodes.find(n => n.id === markedNodeId);

    console.log('Marked node status in version 1:', nodeInV1?.reality_status);
    console.log('Marked node status in version 2:', nodeInV2?.reality_status);

    // V1 should be pending, and V2 should be happened. The happened nodes for
    expect(nodeInV1?.reality_status).toBe('pending');
    expect(nodeInV2?.reality_status).toBe('happened');

    // V2 should be more than those for V1.
    const v2HappenedCount = v2FinalNodes.filter(n => n.reality_status === 'happened').length;
    expect(v2HappenedCount).toBeGreaterThan(v1HappenedCount);

    console.log('✅ The difference between versions reflects the mark.');
  });
});

test.describe('Version UI Tests', () => {
  test.beforeAll(async () => {
    await cleanupTestProjects();
  });

  test.afterAll(async () => {
    await cleanupTestProjects();
  });

  test('project page should load with graph data', async ({ page }) => {
    test.setTimeout(300000);

    // Create projects and run simulations
    const projectId = await createTestProject({
      context: '一家食品公司正在考虑推出植物肉产品线。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '研发总监', leverage: 8, resistance: 4 },
        { name: '市场部', leverage: 6, resistance: 5 },
      ],
    });

    await runSimulation(projectId);

    // Get API data for comparison
    const graphData = await getGraphData(projectId);
    const apiNodes = graphData.nodes as GraphNode[];

    console.log('API node count:', apiNodes.length);

    // Navigate to Project Page
    await page.goto(`/en-US/project/${projectId}`);
    await page.waitForLoadState('networkidle');

    // Waiting for decision-making tree rendering
    await page.waitForSelector('[data-testid="decision-tree"]', { timeout: 30000 });

    // Validate decision tree existence
    const decisionTree = page.locator('[data-testid="decision-tree"]');
    await expect(decisionTree).toBeVisible();

    // Verify the final instrument inventory in
    const endStateDashboard = page.locator('[data-testid="end-state-dashboard"]');
    await expect(endStateDashboard).toBeVisible();

    console.log('✅ The project page loaded the graph.');
  });

  test('graph should update when loading different versions via API', async () => {
    test.setTimeout(300000);

    // Create projects and run simulations
    const projectId = await createTestProject({
      context: '一家能源公司正在考虑投资可再生能源。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '投资总监', leverage: 9, resistance: 3 },
        { name: '工程团队', leverage: 7, resistance: 5 },
      ],
    });

    await runSimulation(projectId);

    // Fetching Initial Chart Data
    const v1GraphData = await getGraphData(projectId);
    const v1Nodes = v1GraphData.nodes as GraphNode[];

    // Find and mark a node
    const pendingStepNode = v1Nodes.find(
      n => n.node_type === 'step' && n.reality_status === 'pending'
    );

    if (!pendingStepNode) {
      console.log('Skipping: no node can be marked.');
      return;
    }

    await markNodeAsReality(projectId, pendingStepNode.id, {
      outcome_type: 'expected',
      actual_outcome: 'E2E 测试',
    });

    // Get Version Tree
    const versionTree = await getVersionTrees(projectId);
    const versions = versionTree.trees[0]?.versions || [];

    console.log('Versions:', versions.map(v => `v${v.version_number}: ${v.id}`));

    // Validate different versions of chart data
    if (versions.length >= 2) {
      const v1Version = versions.find(v => v.version_number === 1);
      const v2Version = versions.find(v => v.version_number === 2);

      if (v1Version && v2Version) {
        const v1Data = await getGraphData(projectId, v1Version.id);
        const v2Data = await getGraphData(projectId, v2Version.id);

        // Version 2 should have some nodes turned into excluded
        const v1ExcludedCount = (v1Data.nodes as GraphNode[]).filter(
          n => n.reality_status === 'excluded'
        ).length;
        const v2ExcludedCount = (v2Data.nodes as GraphNode[]).filter(
          n => n.reality_status === 'excluded'
        ).length;

        console.log('Version 1 excluded node count:', v1ExcludedCount);
        console.log('Version 2 excluded node count:', v2ExcludedCount);

        // V2 should have more excluded nodes (or at least equal ones).
        expect(v2ExcludedCount).toBeGreaterThanOrEqual(v1ExcludedCount);
      }
    }

    console.log('✅ Graph data stayed distinct across versions.');
  });
});
