import { defineConfig } from '@playwright/test';

// API calls are intercepted by project-inputs.spec.ts; no backend or LLM is used.
export default defineConfig({
  testDir: './tests',
  testMatch: 'project-inputs.spec.ts',
  timeout: 45000,
  workers: 1,
  retries: 0,
  reporter: 'list',
  outputDir: '../test-results/input-flow',
  use: {
    baseURL: 'http://127.0.0.1:3100',
    browserName: 'chromium',
    launchOptions: { channel: 'chrome' },
  },
  webServer: {
    command: 'npm run start -- --hostname 127.0.0.1 --port 3100',
    url: 'http://127.0.0.1:3100',
    reuseExistingServer: false,
    timeout: 30000,
  },
});
