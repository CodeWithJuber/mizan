import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// The coding workspace, phase 2, against the mock API: a project's settings page
// (FR-005), its defaults and cap shown where the next message runs (FR-006), and the
// history of changes (FR-007).

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
}

/** A new project, then its settings page; returns the project's name. */
async function openSettings(page: Page): Promise<string> {
  const name = `settings-${Date.now().toString(36)}`;
  await page.goto("/code");
  await page.getByLabel("New project name").fill(name);
  await page.getByRole("button", { name: "Create" }).click();
  await expect(page).toHaveURL(/\/code\/ws-/);
  await page.getByRole("link", { name: "Project settings" }).click();
  await expect(page).toHaveURL(/\/code\/ws-[^/]+\/settings$/);
  await expect(page.getByRole("heading", { name: `${name} settings` })).toBeVisible();
  return name;
}

test("defaults and a cap per run are saved and shown where the next message runs", async ({ page }) => {
  await signIn(page);
  await openSettings(page);
  const defaults = page.getByRole("region", { name: "Defaults" });
  await defaults.getByLabel("Effort").selectOption("low");
  await defaults.getByLabel("Permission mode").selectOption("ask");
  await defaults.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Defaults saved")).toBeVisible();

  const budget = page.getByRole("region", { name: "Cost cap per run" });
  await budget.getByLabel("US dollars a run").fill("0.5");
  await budget.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Cost cap saved")).toBeVisible();

  await page.getByRole("link", { name: "Back to the project" }).click();
  if (page.viewportSize()!.width < 768) await page.getByRole("button", { name: "Chat", exact: true }).click();
  const bar = page.getByRole("region", { name: "Session status" });
  await expect(bar.getByRole("button", { name: /^Effort: Low/ })).toBeVisible();
  await expect(bar.getByRole("button", { name: /^Permission mode: Ask first/ })).toBeVisible();
  await expect(bar).toContainText("Cap $0.50 a run");

  // The project's mode is not kept as the browser's choice for other chats.
  expect(await page.evaluate(() => localStorage.getItem("mizan_permission_mode"))).toBeNull();
});

test("a rule is tried before it is saved, and each change is in the history", async ({ page }) => {
  await signIn(page);
  await openSettings(page);
  const rules = page.getByRole("region", { name: "Rules" });
  await expect(rules.getByText("No rules: the permission mode decides every call.")).toBeVisible();
  await rules.getByRole("button", { name: "Add a rule" }).click();
  await rules.getByLabel("Rule 1 effect").selectOption("deny");
  await rules.getByLabel("Rule 1 match").fill("git push*");
  await rules.getByLabel("Command or path to try").fill("git push origin main");
  await rules.getByRole("button", { name: "Try" }).click();
  await expect(rules.getByText("Denied by a rule")).toBeVisible();
  await rules.getByLabel("Command or path to try").fill("npm test");
  await rules.getByRole("button", { name: "Try" }).click();
  await expect(rules.getByText("No rule matches: the permission mode decides")).toBeVisible();
  await rules.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Rules saved")).toBeVisible();

  const history = page.getByRole("list", { name: "Settings changes" });
  await expect(history.getByRole("listitem").first()).toContainText("rules");
});

test("a connector switched off stays off when the rules are saved after it", async ({ page }) => {
  await signIn(page);
  await page.request.post("/api/e2e/connectors/reset", { headers: { Authorization: "Bearer e2e-token" } });
  await openSettings(page);
  // "GitHub" is named "github" in its tools: the switch's deny rule must use that.
  const connectors = page.getByRole("region", { name: "Connectors" });
  await connectors.getByRole("switch", { name: "GitHub" }).click();
  await connectors.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Connectors saved")).toBeVisible();

  const rules = page.getByRole("region", { name: "Rules" });
  await expect(rules.getByText("No rules: the permission mode decides every call.")).toBeVisible();
  await rules.getByLabel("Tool to try").fill("mcp__github__create_issue");
  await rules.getByRole("button", { name: "Try" }).click();
  await expect(rules.getByText("Denied by a rule")).toBeVisible();

  await rules.getByRole("button", { name: "Add a rule" }).click();
  await rules.getByLabel("Rule 1 match").fill("npm publish*");
  await rules.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Rules saved")).toBeVisible();

  await page.reload();
  await expect(page.getByRole("region", { name: "Connectors" }).getByRole("switch", { name: "GitHub" })).not.toBeChecked();
  await expect(page.getByRole("region", { name: "Rules" }).getByLabel("Rule 1 match")).toHaveValue("npm publish*");
  await expect(page.getByRole("region", { name: "Rules" }).getByLabel("Rule 2 match")).toHaveCount(0);
});

test("the instructions file is written with its size against what reaches the agent", async ({ page }) => {
  await signIn(page);
  await openSettings(page);
  const instructions = page.getByRole("region", { name: "Instructions" });
  await expect(instructions.getByText("No instructions file yet")).toBeVisible();
  await instructions.getByLabel("AGENTS.md contents").fill("Run npm test before saying done.\n");
  await expect(instructions.getByText(/^33 of 8,192 bytes$/)).toBeVisible();
  await instructions.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("AGENTS.md saved")).toBeVisible();
});

test("the settings page has no serious accessibility problems", async ({ page }) => {
  await signIn(page);
  await openSettings(page);
  await page.waitForLoadState("networkidle");
  const results = await new AxeBuilder({ page }).disableRules(["color-contrast"]).analyze();
  const serious = results.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
});
