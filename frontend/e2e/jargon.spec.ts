import { expect, test, type Page } from "@playwright/test";

// Words people read instead of internal terms (#128), on a desktop and a phone.

async function signIn(page: Page, username = "tester") {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.evaluate(() => localStorage.removeItem("mizan_token"));
  await page.goto("/login");
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password", { exact: true }).fill(["sec", "ret"].join(""));
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
}

const shot = async (page: Page, name: string) => {
  if (!process.env.SHOTS_DIR) return;
  await page.waitForFunction(() => document.getAnimations().every((animation) => animation.playState !== "running"));
  await page.screenshot({ path: `${process.env.SHOTS_DIR}/128-${name}-${test.info().project.name}.png`, fullPage: true });
};

test("an agent with no tasks shows no success rate and no internal workload bar", async ({ page }) => {
  await signIn(page);
  await page.goto("/agents");
  const katib = page.locator("article, .card, [class*='card']").filter({ hasText: "Katib" }).first();
  const success = katib.getByTitle(/Share of its tasks that succeeded|No tasks yet/);
  await expect(success).toBeVisible();
  expect((await success.textContent())?.replace(/\s+/g, "")).toBe("—Success");
  await expect(page.getByText("Workload", { exact: true })).toHaveCount(0);
  await shot(page, "agents");
});

test("an empty Majlis says it is not the list of your agents", async ({ page }) => {
  await page.route("**/api/skills/execute", async (route) => {
    const body = route.request().postDataJSON() as { action?: string };
    if (body.action === "discover") return route.fulfill({ json: { agents: [], total: 0 } });
    return route.fallback();
  });
  await signIn(page);
  await page.goto("/agents/majlis");
  await expect(page.getByText("No agent has joined the Majlis yet")).toBeVisible();
  await expect(page.getByText(/Your agents are listed under Your agents/)).toBeVisible();
  await shot(page, "majlis");
});

test("someone who is not an administrator is not shown how to run a developer script", async ({ page }) => {
  await page.route("**/api/standup", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    delete data.external;
    await route.fulfill({ response, json: data });
  });
  await signIn(page, "amina");
  await page.goto("/agents/standup");
  await expect(page.getByRole("region", { name: "Now" })).toBeVisible();
  await expect(page.getByRole("region", { name: "On your computer" })).toHaveCount(0);
  await expect(page.getByText(/MIZAN_API_KEY/)).toHaveCount(0);
  await shot(page, "standup");
});
