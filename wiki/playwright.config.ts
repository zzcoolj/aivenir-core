import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests", workers: 1, retries: 0, timeout: 45000,
  use: { baseURL: "http://127.0.0.1:3201", browserName: "chromium", launchOptions: process.env.CI ? {} : { channel: "chrome" } },
  webServer: { command: "python3 tests/serve.py", url: "http://127.0.0.1:3201", reuseExistingServer: false },
});
