import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";

const content = new URL("../content/linear/", import.meta.url);

function load(name: string) {
  return JSON.parse(readFileSync(new URL(`examples/${name}-example.json`, content), "utf8"));
}

const initialization = load("initialization");
const reasoning = load("reasoning");
const watcher = load("watcher");

const flows = [
  ["inputs", "Initialization workflow"],
  ["first-step", "Linear reasoning workflow"],
  ["watcher", "Watcher workflow"],
] as const;

for (const [slug, title] of flows) {
  test(`${title} renders with zoom and a visible failure lane`, async ({ page }) => {
    await page.goto(`/#/linear/${slug}`);
    const diagram = page.getByTestId("wiki-flowchart");
    await expect(diagram).toBeVisible();
    await expect(diagram.locator('[data-flow-node="X"]')).toBeVisible();
    await page.getByRole("button", { name: "Zoom into the workflow" }).click();
    await expect(page.getByLabel("Workflow zoom level")).toHaveText("125%");
    await page.getByRole("button", { name: "Fit width" }).click();
    await expect(page.getByLabel("Workflow zoom level")).toHaveText("100%");
  });
}

test("initialization replays the saved project and can inspect the graph", async ({ page }) => {
  await page.goto("/#/linear/initialization-example");
  const steps = page.getByLabel("Go to replay step");
  await expect(page.locator('[data-flow-node="B"]')).toHaveAttribute("aria-current", "step");
  const count = await steps.locator("option").count();
  await steps.selectOption(String(count - 1));
  await expect(page.locator('[data-flow-node="G"]')).toHaveAttribute("aria-current", "step");
  const graph = page.getByLabel("Current initialization graph");
  await expect(graph.getByText("Atlas maintainers", { exact: true })).toBeVisible();
  expect(initialization.steps.at(-1).output.linear_input).toEqual(initialization.steps[0].output.initialization);
});

test("reasoning shows the recorded graph and links fields to saved values", async ({ page }) => {
  await page.goto("/#/linear/reasoning-example");
  const steps = page.getByLabel("Go to replay step");
  await expect(page.locator('[data-flow-node="A"]').getByRole("button", { name: "Inspect field source_dates" })).toBeVisible();
  const round = reasoning.events.findIndex((event: { node_id: string }) => event.node_id === "I");
  await page.locator('[data-flow-node="I"]').getByRole("button", { name: "Inspect field confirmed_events" }).click();
  await expect(steps).toHaveValue(String(round));
  await expect(page.getByLabel("Recorded field")).toContainText("output.confirmed_events");
  await steps.selectOption(String(reasoning.events.length - 1));
  await expect(page.getByTestId("reasoning-graph")).toHaveAttribute("data-node-count", "2");
  expect(reasoning.initialization).toEqual(initialization.steps[0].output.initialization);
});

for (const [index, scenario] of watcher.cases.entries()) {
  test(`Watcher replays ${scenario.kind} from the same saved graph`, async ({ page }) => {
    await page.goto("/#/linear/watcher-example");
    await page.getByLabel("Watcher case").selectOption(String(index));
    await expect(page.locator('[data-flow-node="A"]')).toHaveAttribute("aria-current", "step");
    const save = scenario.events.findIndex((event: { node_id: string }) => event.node_id === "F");
    await page.getByLabel("Go to Watcher step").selectOption(String(save));
    await expect(page.locator('[data-flow-node="F"]')).toHaveAttribute("aria-current", "step");
    await expect(page.getByTestId("watcher-kg")).toContainText(
      `Current knowledge graph: ${scenario.events[save].knowledge_graph.nodes.length} nodes`,
    );
  });
}

test("replay remains usable on a narrow screen without requesting a provider", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const external: string[] = [];
  page.on("request", request => {
    if (!request.url().startsWith("http://127.0.0.1:3201/")) external.push(request.url());
  });
  await page.goto("/#/linear/watcher-example");
  await page.getByLabel("Watcher case").selectOption("1");
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByLabel("Go to Watcher step")).toHaveValue("1");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(391);
  expect(external).toEqual([]);
});
