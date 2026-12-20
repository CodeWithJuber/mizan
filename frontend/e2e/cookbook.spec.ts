import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// The Cookbook and the local model servers against the mock API: the machine with each
// value's source, the models that fit with copyable commands, a use filter, a pull to
// Ollama with its progress; a vLLM address saved and the models it serves listed.

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
}

// Contrast included: these parts use no colour that fails it.
async function noSeriousProblems(page: Page, part: string) {
  const scan = await new AxeBuilder({ page }).include(part).analyze();
  const serious = scan.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((node) => node.target.join(" ")).join(", ")}`)).toEqual([]);
}

test("the Cookbook shows this machine, the models that fit it and pulls one to Ollama", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/developer/cookbook");
  await expect(page.getByRole("heading", { name: "Cookbook" })).toBeVisible();

  const machine = page.getByRole("region", { name: "This server" });
  await expect(machine.getByText("62.7 GB")).toBeVisible();
  await expect(machine.getByText("set by an administrator")).toBeVisible(); // the GPU override
  await expect(machine.getByText("measured").first()).toBeVisible();

  const models = page.getByRole("region", { name: /Models that fit/ });
  await expect(models.getByText("MIZAN's estimate (catalogue 95bfc5abfa21)")).toBeVisible();
  await expect(models.getByText("example-org/Example-8B-Instruct", { exact: true })).toBeVisible();
  await expect(models.getByText("ollama pull example:8b")).toBeVisible();
  await expect(models.getByText("GPU + RAM")).toBeVisible();
  await expect(models.getByText("8.9 GB of 21.6 GB")).toBeVisible();
  if (process.env.SCREENSHOTS) await page.screenshot({ path: `test-results/cookbook-${test.info().project.name}.png`, fullPage: true });
  await noSeriousProblems(page, "main");

  const pulled = page.waitForRequest((request) => request.url().includes("/api/cookbook/pull"));
  await models.getByRole("button", { name: "Pull to Ollama (example:8b)" }).click();
  expect((await pulled).postDataJSON()).toEqual({ tag: "example:8b" });
  await expect(models.getByRole("button", { name: "Pulled (example:8b)" })).toBeVisible();

  const filtered = page.waitForRequest((request) => request.url().includes("use_case=coding"));
  await models.getByRole("combobox", { name: "Use" }).click();
  await page.getByRole("option", { name: "Coding" }).click();
  await filtered;
  await expect(models.getByText("example-org/Example-Coder-32B", { exact: true })).toBeVisible();
  await expect(models.getByText("example-org/Example-8B-Instruct", { exact: true })).toHaveCount(0);
});

test("a local model server is saved by its address and lists the models it serves", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/developer/providers");
  const servers = page.getByRole("region", { name: "Local model servers" });
  await expect(servers.getByRole("heading", { name: "vLLM" })).toBeVisible();

  await servers.getByLabel("Server address").nth(1).fill("not an address");
  await servers.getByRole("button", { name: "Save" }).nth(1).click();
  await expect(servers.getByText("Expected the server's address")).toBeVisible();

  const saved = page.waitForRequest((request) => request.url().includes("/api/settings/runtime") && request.method() === "PUT");
  await servers.getByLabel("Server address").nth(1).fill("http://127.0.0.1:8000");
  await servers.getByRole("button", { name: "Save" }).nth(1).click();
  expect((await saved).postDataJSON()).toEqual({ values: { VLLM_URL: "http://127.0.0.1:8000" } });
  await expect(servers.getByText("local-model-a")).toBeVisible();
  if (process.env.SCREENSHOTS) await servers.screenshot({ path: `test-results/local-servers-${test.info().project.name}.png` });
  await noSeriousProblems(page, "section[aria-labelledby=local-runtimes]");

  // Cleared, it is off again (the mock keeps one state for both projects).
  await servers.getByLabel("Server address").nth(1).fill("");
  await servers.getByRole("button", { name: "Save" }).nth(1).click();
  await expect(servers.getByText("local-model-a")).toHaveCount(0);
});

test("a saved login is never offered for a model server's key", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/developer/providers");
  const servers = page.getByRole("region", { name: "Local model servers" });
  await expect(servers.getByRole("heading", { name: "llama.cpp" })).toBeVisible();
  // Browsers ignore autocomplete="off" on a password box; "new-password" keeps the saved
  // MIZAN login (and its username, in the address field) out.
  const keys = servers.getByLabel("API key (optional)");
  const count = await keys.count();
  expect(count).toBeGreaterThan(0);
  for (let i = 0; i < count; i++) {
    await expect(keys.nth(i)).toHaveAttribute("autocomplete", "new-password");
    await expect(keys.nth(i)).toHaveAttribute("data-1p-ignore", "true");
  }
  if (process.env.SHOTS_DIR) await page.screenshot({ path: `${process.env.SHOTS_DIR}/117-providers-${process.env.SHOTS_TAG}-${test.info().project.name}.png`, fullPage: false });
});
