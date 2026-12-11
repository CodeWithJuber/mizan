import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  // Each test starts from the mock's own connectors (desktop and phone share one mock server).
  await page.request.post("/api/e2e/connectors/reset", { headers: { Authorization: "Bearer e2e-token" } });
}

test("Add connector opens on presets, and a preset fills the form", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/connectors");
  await expect(page.getByRole("heading", { name: "GitHub" })).toBeVisible();
  await page.getByRole("button", { name: "Add connector", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Add a connector" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Presets" })).toHaveAttribute("aria-selected", "true");
  const presets = page.getByRole("list", { name: "Presets" });
  await expect(presets.getByRole("heading", { name: "Notion" })).toBeVisible();
  await expect(presets.getByText("Official").first()).toBeVisible();
  await page.getByRole("button", { name: "Set up Notion" }).click();
  await expect(page.getByRole("tab", { name: "Custom" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByLabel("Name", { exact: true })).toHaveValue("Notion");
  await expect(page.getByLabel("Server URL", { exact: true })).toHaveValue("https://mcp.notion.com/mcp");
  await page.getByRole("button", { name: "Add connector", exact: true }).click();
  await expect(page.getByRole("article", { name: "Notion" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Add a connector" })).toHaveCount(0);
});

test("a held tool shows what changed and can be trusted", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/connectors");
  const github = page.getByRole("article", { name: "GitHub" });
  await expect(github.getByText("What changed", { exact: true })).toBeVisible();
  await github.getByRole("button", { name: "Trust it as it is now" }).click();
  await expect(github.getByText("What changed", { exact: true })).toHaveCount(0);
  await expect(github.getByText("3 of 3 tools usable")).toBeVisible();
});

test("registry entries that can't run here say why", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/connectors");
  await page.getByRole("button", { name: "Add connector", exact: true }).click();
  await page.getByRole("tab", { name: "Registry" }).click();
  const results = page.getByRole("list", { name: "Registry results" });
  await expect(results.getByRole("heading", { name: "Weather" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add Containers as a local server (oci)" })).toBeDisabled();
  await expect(results.getByText("Container images can't run in the sandbox runner.")).toBeVisible();
  await page.getByRole("button", { name: "Add Weather as a local server (npm)" }).click();
  await expect(page.getByLabel("Command", { exact: true })).toHaveValue("npx");
  await expect(page.getByLabel("Arguments", { exact: true })).toHaveValue("-y @acme/weather-mcp@1.2.0");
});

test("the connectors page has no serious accessibility problems and fits a phone", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/connectors");
  await expect(page.getByRole("heading", { name: "GitHub" })).toBeVisible();
  await page.getByRole("button", { name: "Add connector", exact: true }).click();
  await expect(page.getByRole("list", { name: "Presets" }).getByRole("heading", { name: "Notion" })).toBeVisible();
  const results = await new AxeBuilder({ page }).disableRules(["color-contrast"]).analyze();
  const serious = results.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
  const overflow = await page.evaluate(() => {
    const body = document.querySelector(".page-body");
    return body ? body.scrollWidth - body.clientWidth : 0;
  });
  expect(overflow).toBeLessThanOrEqual(0);
});

test("an outside AG-UI agent is added with headers, never OAuth", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/connectors");
  await page.getByRole("button", { name: "Add connector", exact: true }).click();
  await page.getByRole("tab", { name: "Custom" }).click();
  await page.getByLabel("Type", { exact: true }).selectOption("agui");
  await expect(page.getByText("MIZAN's agents get one tool that sends this agent a message")).toBeVisible();
  await expect(page.getByText("Advanced: timeouts")).toBeVisible();
  await page.getByText("Advanced: timeouts").click();
  await expect(page.getByText("OAuth client", { exact: true })).toHaveCount(0);
  await page.getByLabel("Name", { exact: true }).fill("Travel");
  await page.getByLabel("Server URL", { exact: true }).fill("https://agent.example/run");
  if (process.env.SCREENSHOTS) await page.screenshot({ path: `test-results/agui-form-${test.info().project.name}.png`, fullPage: true });
  await page.getByRole("button", { name: "Add connector", exact: true }).click();
  const card = page.getByRole("article", { name: "Travel" });
  await expect(card.getByText("Outside agent · AG-UI")).toBeVisible();
});

test("one search finds your connectors, apps to add and registry servers", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/connectors");
  const github = page.getByRole("article", { name: "GitHub" });
  // Each card says in plain words what the app lets MIZAN do.
  await expect(github.getByText(/Lets MIZAN look things up/)).toBeVisible();

  const search = page.getByLabel("Search your connectors and apps");
  await search.fill("git");
  await expect(github).toBeVisible();
  await expect(page.getByRole("article", { name: "Filesystem" })).toHaveCount(0);

  await search.fill("weather");
  await expect(page.getByRole("list", { name: "Registry results" }).getByRole("heading", { name: "Weather" })).toBeVisible();

  await search.fill("slack");
  await expect(page.getByText("No connector of yours matches “slack”.")).toBeVisible();
  await expect(page.getByText("The registry has no server for “slack”.")).toBeVisible();
  const apps = page.getByRole("list", { name: "Apps you can add" });
  await expect(apps.getByRole("heading", { name: "Slack" })).toBeVisible();
  await expect(apps.getByText("Needs a client you make first")).toBeVisible();
  await page.getByRole("button", { name: "Set up Slack" }).click();
  await expect(page.getByLabel("Name", { exact: true })).toHaveValue("Slack");
  await expect(page.getByText(/Create an internal Slack app/)).toBeVisible();
  await expect(page.getByText(/\/api\/connectors\/oauth\/callback/)).toBeVisible();
});

test("an API is added from its OpenAPI document and read again", async ({ page }) => {
  await signIn(page);
  // The chat's "Add connectors" link opens the add panel.
  await page.goto("/settings/connectors?add=1");
  await expect(page.getByRole("heading", { name: "Add a connector" })).toBeVisible();
  await page.getByRole("tab", { name: "API (OpenAPI)" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Pets");
  await page.getByLabel("Document address").fill("https://api.example.com/openapi.json");
  await expect(page.getByLabel("API address (optional)")).toBeVisible();
  await page.getByRole("button", { name: "Add API" }).click();
  // Nothing to connect: its operations are its tools at once.
  await expect(page.getByText("Each operation is a tool now: reads run when needed, changes ask you first.")).toBeVisible();

  const pets = page.getByRole("article", { name: "Pets" });
  await expect(pets.getByRole("button", { name: "Disconnect Pets" })).toHaveCount(0);
  await expect(pets.getByText(/From Pet store 1\.0 at https:\/\/api\.example\.com\/openapi\.json/)).toBeVisible();
  await pets.getByRole("button", { name: "Read Pets's document again" }).click();
  await expect(pets.getByText("1 changed (held until you trust it) · 1 new")).toBeVisible();
  // The changed operation is held until it is trusted, like any changed tool.
  await expect(pets.getByText("What changed", { exact: true })).toBeVisible();
});

test("the search results and the API form have no serious accessibility problems and fit a phone", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/connectors?add=1");
  await page.getByRole("tab", { name: "API (OpenAPI)" }).click();
  await page.getByLabel("Search your connectors and apps").fill("slack");
  await expect(page.getByRole("list", { name: "Apps you can add" }).getByRole("heading", { name: "Slack" })).toBeVisible();
  await expect(page.getByLabel("Document address")).toBeVisible();
  const results = await new AxeBuilder({ page }).analyze();
  const serious = results.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
  const overflow = await page.evaluate(() => {
    const body = document.querySelector(".page-body");
    return body ? body.scrollWidth - body.clientWidth : 0;
  });
  expect(overflow).toBeLessThanOrEqual(0);
});
