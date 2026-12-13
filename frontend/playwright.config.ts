import { defineConfig, devices } from '@playwright/test';

/**
 * Playwright E2E Test Configuration
 :: Full user process to test End State First mode
 */
export default defineConfig({
  testDir: './e2e/tests',

  // Global timeout settings (considering the call delay for LLM)
  timeout: 60 * 1000, // 60 sec
  expect: {
    timeout: 10 * 1000, // 10 seconds to assert time out.
  },

  // Test Execution Configuration
  fullyParallel: false, // Serial execution to avoid database competition
  workers: 1, // One-way running
  retries: 1, // Tolerance for occasional LLM timeouts; retry once if it fails.

  // Report Configuration
  reporter: [
    ['html', { outputFolder: 'playwright-report' }],
    ['list'], // Console Output
  ],

  // Debug tool for failure
  use: {
    baseURL: 'http://localhost:3000',
    trace: 'retain-on-failure', // Keep track when failure
    screenshot: 'only-on-failure', // Screenshot on failure
    video: 'retain-on-failure', // Keep video on failure

    // Increased navigation timeout (LLM generation may take a longer time)
    navigationTimeout: 90 * 1000, // 90 sec
    actionTimeout: 30 * 1000, // Operation timed out for 30 seconds
  },

  // Test Project Configuration (Chromium only)
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],

  // Optional: Locally developed server configuration
  // webServer: {
  //   command: 'npm run dev',
  //   url: 'http://localhost:3000',
  //   reuseExistingServer: !process.env.CI,
  //   timeout: 120 * 1000,
  // },
});
