import { test, expect } from "@playwright/test";

test("basic test", async () => {
  console.log("Test is running!");
  expect(1 + 1).toBe(2);
});
