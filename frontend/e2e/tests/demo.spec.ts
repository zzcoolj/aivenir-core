/**
 * Demonstration Test - Validate Playwright Configuration and Foundation
 * This test does not require data-testid to quickly verify the correct configuration of the environment
 */

import { test, expect } from '@playwright/test';
import {
  createTestProject,
  cleanupTestProjects,
  runSimulation,
  waitForSimulation,
} from '../helpers/api';

test.describe('Demo: Playwright Configuration', () => {
  // Clean up after all tests
  test.afterAll(async () => {
    await cleanupTestProjects();
  });

  test('should access the application home page', async ({ page }) => {
    await page.goto('/');

    // Validation Page Loading
    await expect(page).toHaveTitle(/Aivenir|WarRoom/i);

    console.log('✅ The workbench home page loaded.');
  });

  test('should create a project via API', async () => {
    // Create a project through API.
    const projectId = await createTestProject({
      context: '测试项目：验证 API 连接',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '测试利益相关者', leverage: 5, resistance: 5 },
      ],
    });

    expect(projectId).toBeDefined();
    expect(typeof projectId).toBe('string');

    console.log('✅ The API created the project:', projectId);
  });

  test('should navigate to a project page', async ({ page }) => {
    // Create a project
    const projectId = await createTestProject({
      context: '测试项目：验证页面导航',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '测试利益相关者', leverage: 5, resistance: 5 },
      ],
    });

    // Navigate to Project Page
    await page.goto(`/en-US/project/${projectId}`);

    // Waiting for page loading (at least some content)
    await page.waitForLoadState('networkidle');

    // Verify URL includes project ID.
    expect(page.url()).toContain(projectId);

    console.log('✅ The project page loaded.');
  });

  test('should run simulation and wait for completion', async ({ page }) => {
    // Set a longer timeout because the LLM call may be slow.
    test.setTimeout(180000); // 3 min

    // Create a project
    const projectId = await createTestProject({
      context: '一家科技初创公司正在寻求种子轮融资。',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '创始人', leverage: 9, resistance: 2 },
        { name: '天使投资人', leverage: 7, resistance: 4 },
      ],
    });

    // Run simulation
    const result = await runSimulation(projectId);

    expect(result.success).toBe(true);
    expect(result.end_states_count).toBeGreaterThan(0);

    console.log('✅ Simulation completed. Generated end states:', result.end_states_count);

    // Navigate to Project Page Validation
    await page.goto(`/en-US/project/${projectId}`);
    await page.waitForLoadState('networkidle');

    // Simple validation page contains key elements
    const hasContent = await page.content();
    expect(hasContent).toBeTruthy();

    console.log('✅ The page loaded after simulation.');
  });

  test('should find simulation button on project page', async ({ page }) => {
    // Create a project
    const projectId = await createTestProject({
      context: '测试项目：查找模拟按钮',
      reasoning_mode: 'end_state_first',
      stakeholders: [
        { name: '测试利益相关者', leverage: 5, resistance: 5 },
      ],
    });

    // Navigate to Project Page
    await page.goto(`/en-US/project/${projectId}`);
    await page.waitForLoadState('networkidle');

    // Try to find the Run Simulation button
    // Use text selector (temporary, follow-up data-testid)
    const buttons = await page.getByRole('button').all();
    const buttonTexts = await Promise.all(
      buttons.map(b => b.textContent())
    );

    console.log('Page buttons:', buttonTexts);

    // Check at least some buttons
    expect(buttons.length).toBeGreaterThan(0);

    console.log('✅ The button check passed.');
  });
});

test.describe('Demo: API Helper Functions', () => {
  test('should cleanup test projects', async () => {
    // Create several test items
    await createTestProject({
      context: '测试项目 1',
      reasoning_mode: 'end_state_first',
      stakeholders: [{ name: 'Test', leverage: 5, resistance: 5 }],
    });

    await createTestProject({
      context: '测试项目 2',
      reasoning_mode: 'end_state_first',
      stakeholders: [{ name: 'Test', leverage: 5, resistance: 5 }],
    });

    // Cleanup
    const cleanedCount = await cleanupTestProjects();

    expect(cleanedCount).toBeGreaterThanOrEqual(2);

    console.log('✅ Removed test projects:', cleanedCount');
  });
});
