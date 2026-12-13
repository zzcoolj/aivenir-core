import { defineConfig } from '@playwright/test';
import inputs from './input-flow.config';

// API interception throughout. Use a separate port to preserve the user's viewer.
export default defineConfig({
  ...inputs,
  testMatch: ['kg-reasoning.spec.ts', 'knowledge-graph.spec.ts', 'project-inputs.spec.ts', 'runtime-settings.spec.ts'],
  outputDir: '../test-results/kg-reasoning',
  use: { ...inputs.use, baseURL: 'http://127.0.0.1:3101' },
  webServer: {
    command: 'npm run start -- --hostname 127.0.0.1 --port 3101',
    url: 'http://127.0.0.1:3101', reuseExistingServer: false, timeout: 30000,
  },
});
