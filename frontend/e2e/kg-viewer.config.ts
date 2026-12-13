import { defineConfig } from '@playwright/test';
import inputs from './input-flow.config';

// Read-only viewer tests and both input boundaries; all API calls are intercepted.
export default defineConfig({
  ...inputs,
  testMatch: ['knowledge-graph.spec.ts', 'project-inputs.spec.ts'],
  outputDir: '../test-results/kg-viewer',
});
