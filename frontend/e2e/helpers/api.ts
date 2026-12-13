/**
 * E2E Test API auxiliary function
 * Provides test data creation, cleanup, and API call encapsulation
 */

import axios, { AxiosInstance } from 'axios';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api';

// Create axios instance for testing
const testClient: AxiosInstance = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 120000, // 2 minutes timeout (considering LLM call)
});

// ============================================================================
// Testing project management
// ============================================================================

/**
 :: Create testing projects
 :: Project name with time stamp to facilitate identification and clean-up
 */
export async function createTestProject(options: {
  name?: string;
  context: string;
  reasoning_mode: 'end_state_first' | 'linear';
  stakeholders: Array<{
    name: string;
    leverage: number;
    resistance: number;
    relationship?: number;
    hidden_agenda?: string;
  }>;
}): Promise<string> {
  const timestamp = new Date().toISOString().replace(/[:.]/g, '-');
  const projectName = options.name || `E2E Test - ${timestamp}`;

  const response = await testClient.post('/projects', {
    name: projectName,
    context: options.context,
    reasoning_mode: options.reasoning_mode,
    stakeholders: options.stakeholders.map(s => ({
      ...s,
      relationship: s.relationship ?? 5,
      hidden_agenda: s.hidden_agenda ?? '',
    })),
  });

  return response.data.id;
}

/**
 :: Clean-up of testing projects
 * Delete all projects that start with "E2E Test"
 */
export async function cleanupTestProjects(): Promise<number> {
  try {
    const response = await testClient.get('/projects');
    const projects = response.data as Array<{ id: string; name: string }>;

    const testProjects = projects.filter(p => p.name.startsWith('E2E Test'));

    for (const project of testProjects) {
      await testClient.delete(`/projects/${project.id}`);
    }

    return testProjects.length;
  } catch (error) {
    console.error('Failed to remove test projects:', error);
    return 0;
  }
}

/**
 :: Clean-up of older test data over 24 hours
 */
export async function cleanupOldTestData(): Promise<number> {
  try {
    const response = await testClient.get('/projects');
    const projects = response.data as Array<{
      id: string;
      name: string;
      created_at: string;
    }>;

    const oneDayAgo = new Date(Date.now() - 24 * 60 * 60 * 1000);
    const oldTestProjects = projects.filter(
      p =>
        p.name.startsWith('E2E Test') &&
        new Date(p.created_at) < oneDayAgo
    );

    for (const project of oldTestProjects) {
      await testClient.delete(`/projects/${project.id}`);
    }

    return oldTestProjects.length;
  } catch (error) {
    console.error('Failed to remove old test data:', error);
    return 0;
  }
}

// ============================================================================
// Simulation and data acquisition
// ============================================================================

/**
 :: Run simulations and wait for completion
 :: Return the simulation results
 */
export async function runSimulation(projectId: string): Promise<{
  success: boolean;
  version_id?: string;
  end_states_count: number;
}> {
  const response = await testClient.post(
    `/projects/${projectId}/simulate`,
    {},
    {
      timeout: 600000, // 10 minutes timeout (LLM generation may be slower)
    }
  );

  return response.data;
}

/**
 :: Rounding of inquiries pending completion of simulations
 :: Checking the analogue until data or timeout is available
 */
export async function waitForSimulation(
  projectId: string,
  options: {
    maxAttempts?: number;
    interval?: number;
  } = {}
): Promise<boolean> {
  const { maxAttempts = 60, interval = 2000 } = options;

  for (let i = 0; i < maxAttempts; i++) {
    try {
      const response = await testClient.get(
        `/projects/${projectId}/simulation/status`
      );

      if (response.data.has_simulation && response.data.nodes_count > 0) {
        return true;
      }
    } catch (error) {
      console.warn(`Simulation status check failed (attempt ${i + 1}/${maxAttempts}):`, error);
    }

    await new Promise(resolve => setTimeout(resolve, interval));
  }

  return false;
}

/**
 :: Get a final list
 */
export async function getEndStates(projectId: string): Promise<
  Array<{
    id: string;
    label: string;
    description: string;
    probability: number;
    desirability?: number;
    key_indicators?: string[];
  }>
> {
  const response = await testClient.get(`/projects/${projectId}/end-states`);
  return response.data.end_states || [];
}

/**
 :: Access to graphic data
 */
export async function getGraphData(
  projectId: string,
  versionId?: string
): Promise<{
  nodes: any[];
  edges: any[];
  current_version_id?: string;
  end_states?: any[];
  reasoning_mode?: string;
}> {
  const params = versionId ? { version_id: versionId } : {};
  const response = await testClient.get(`/projects/${projectId}/paths`, {
    params,
  });

  return {
    nodes: response.data.nodes || [],
    edges: response.data.edges || [],
    current_version_id: response.data.current_version_id,
    end_states: response.data.end_states,
    reasoning_mode: response.data.reasoning_mode,
  };
}

/**
 :: Getting version of the tree
 */
export async function getVersionTrees(projectId: string): Promise<{
  trees: Array<{
    tree_id: string;
    tree_number: number;
    versions: Array<{
      id: string;
      version_number: number;
      label?: string;
      source: string;
      created_at: string;
    }>;
  }>;
}> {
  const response = await testClient.get(`/projects/${projectId}/versions`);
  return response.data;
}

// ============================================================================
// Test Data Setup Helpers
// ============================================================================

/**
 :: Create and run complete projects for the final priority model
 * Return to the ID project and related data.
 */
export async function setupEndStateProject(options?: {
  context?: string;
  stakeholders?: Array<{
    name: string;
    leverage: number;
    resistance: number;
  }>;
}): Promise<{
  projectId: string;
  endStates: any[];
  nodes: any[];
  edges: any[];
}> {
  const projectId = await createTestProject({
    context:
      options?.context ||
      '一家 SaaS 初创公司正在寻求 A 轮融资，目前有 500 个付费用户，MRR 为 $50k。团队有 15 人，产品功能基本成型但需要扩展。',
    reasoning_mode: 'end_state_first',
    stakeholders: options?.stakeholders || [
      { name: '投资人', leverage: 8, resistance: 3, relationship: 7 },
      { name: '创始团队', leverage: 9, resistance: 2, relationship: 9 },
      { name: '早期用户', leverage: 6, resistance: 5, relationship: 8 },
    ],
  });

  // Run simulation
  await runSimulation(projectId);

  // Waiting for the simulation to be completed
  const success = await waitForSimulation(projectId, {
    maxAttempts: 90,
    interval: 2000,
  });

  if (!success) {
    throw new Error('The simulation timed out or failed.');
  }

  // Getting data
  const endStates = await getEndStates(projectId);
  const graphData = await getGraphData(projectId);

  return {
    projectId,
    endStates,
    nodes: graphData.nodes,
    edges: graphData.edges,
  };
}

/**
 :: Create projects with multiple versions
 * For testing version switching
 */
export async function setupProjectWithMultipleVersions(): Promise<{
  projectId: string;
  versions: Array<{ id: string; version_number: number; source: string }>;
}> {
  // Create projects and run simulations (v1)
  const { projectId, nodes } = await setupEndStateProject();

  // Mark a node as a reality (create v2)
  const pendingNode = nodes.find(n => n.reality_status === 'pending' && n.node_type === 'step');

  if (pendingNode) {
    await testClient.post(
      `/projects/${projectId}/nodes/${pendingNode.id}/mark-reality`,
      {
        outcome_type: 'expected',
        actual_outcome: 'E2E test marker',
        user_notes: '测试用标记',
      }
    );
  }

  // Get Version List
  const versionData = await getVersionTrees(projectId);
  const versions = versionData.trees[0]?.versions || [];

  return {
    projectId,
    versions: versions.map(v => ({
      id: v.id,
      version_number: v.version_number,
      source: v.source,
    })),
  };
}

// ============================================================================
// Reality Marking Helpers
// ============================================================================

/**
 :: Mark nodes as a reality
 */
export async function markNodeAsReality(
  projectId: string,
  nodeId: string,
  data: {
    outcome_type: 'better' | 'expected' | 'worse' | 'different';
    actual_outcome?: string;
    user_notes?: string;
    new_facts?: string[];
  }
): Promise<{
  success: boolean;
  excluded_nodes_count: number;
  new_version_id?: string;
}> {
  const response = await testClient.post(
    `/projects/${projectId}/nodes/${nodeId}/mark-reality`,
    data
  );
  return response.data;
}

/**
 :: Regeneration of forecasts
 */
export async function regenerateFromReality(
  projectId: string,
  mode: 'none' | 'probability' | 'paths' | 'full'
): Promise<{
  success: boolean;
  new_version_id?: string;
  updated_end_states_count?: number;
}> {
  const response = await testClient.post(
    `/projects/${projectId}/regenerate-from-reality`,
    { mode },
    {
      timeout: 300000, // 5 min
    }
  );
  return response.data;
}
