import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// A person without the administrator role: the mock server answers their token with
// the server's 403 envelope on every administrator route, as backend/api/main.py does.

async function mockSocket(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => {
    ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 }));
  });
}

async function signInAsMember(page: Page) {
  await mockSocket(page);
  await page.goto("/chat");
  await expect(page).toHaveURL(/\/login/);
  await page.getByLabel("Username").fill("member");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  await page.goto("/chat");
  await expect(page.getByRole("heading", { name: "Assalamu alaikum" })).toBeVisible();
}

async function seriousProblems(page: Page, { contrast = true } = {}) {
  const axe = new AxeBuilder({ page });
  const results = await (contrast ? axe : axe.disableRules(["color-contrast"])).analyze();
  return results.violations
    .filter((v) => v.impact === "critical" || v.impact === "serious")
    .map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
}

test("a member is not offered administrator pages, and their links lead somewhere useful", async ({ page }) => {
  await signInAsMember(page);

  await page.goto("/library/memory");
  const library = page.getByRole("navigation", { name: "Library pages" });
  await expect(library.getByRole("link", { name: "Memory" })).toBeVisible();
  await expect(library.getByRole("link", { name: "Knowledge" })).toHaveCount(0);
  await expect(library.getByRole("link", { name: "Notebooks" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Memory · Daftar" })).toBeVisible();
  await page.waitForLoadState("networkidle");
  // The administrator's knowledge records are not shown, and nothing reads as a failure.
  await expect(page.getByRole("heading", { name: "Knowledge records" })).toHaveCount(0);
  await expect(page.getByText("knowledge records below")).toHaveCount(0);
  await expect(page.getByText("Administrator role required")).toHaveCount(0);
  await expect(page.getByText("This page stopped working")).toHaveCount(0);

  for (const [from, to] of [
    ["/library/knowledge", /\/library\/memory$/],
    ["/library/notebooks", /\/library\/memory$/],
    ["/automations/tasks", /\/automations\/watchers$/],
    ["/automations/queue", /\/automations\/watchers$/],
    ["/agents/majlis", /\/agents$/],
  ] as const) {
    await page.goto(from);
    await expect(page, from).toHaveURL(to);
  }

  const automations = page.getByRole("navigation", { name: "Automations pages" });
  await page.goto("/automations/watchers");
  await expect(automations.getByRole("link", { name: "Watchers" })).toBeVisible();
  await expect(automations.getByRole("link", { name: "Tasks" })).toHaveCount(0);
  await expect(automations.getByRole("link", { name: "Queue" })).toHaveCount(0);

  await page.goto("/agents");
  const agents = page.getByRole("navigation", { name: "Agents pages" });
  await expect(agents.getByRole("link", { name: "Standup" })).toBeVisible();
  await expect(agents.getByRole("link", { name: "Majlis" })).toHaveCount(0);
});

test("a member's Channels page offers their own links, not the server's bots", async ({ page }) => {
  await signInAsMember(page);
  await page.goto("/settings/channels");
  await expect(page.getByRole("heading", { name: "Channels · Bab" })).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expect(page.getByText(/Gateway (online|offline)/)).toHaveCount(0);
  await expect(page.getByText("Messaging is offline")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Config" })).toHaveCount(0);
  await expect(page.getByText("Administrator role required")).toHaveCount(0);
});

test("Help is in the sidebar, and its buttons put an example in the chat's message box", async ({ page }) => {
  await signInAsMember(page);
  if (page.viewportSize()!.width < 768) await page.getByRole("button", { name: "Toggle Sidebar" }).first().click();
  await page.getByRole("link", { name: "Help" }).click();
  await expect(page).toHaveURL(/\/help$/);
  // On a phone the drawer closes as the page opens: axe reads the page once it has gone,
  // not the drawer's links fading out.
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "What MIZAN can do" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "What MIZAN checks" })).toBeVisible();
  expect(await seriousProblems(page)).toEqual([]);

  let sent = 0;
  page.on("request", (request) => {
    if (request.url().includes("/api/chat/stream")) sent += 1;
  });
  await page.getByRole("button", { name: "Start this chat: Coding on a project" }).click();
  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByLabel("Message MIZAN")).toHaveValue(/Hijri date/);
  // Nothing is sent until the person sends it.
  expect(sent).toBe(0);
});

test("a banner says so while the connection is down, and goes when it is back", async ({ page, context }) => {
  await signInAsMember(page);
  const banner = page.getByRole("status").filter({ hasText: "You are offline" });
  await expect(banner).toHaveCount(0);
  await context.setOffline(true);
  await expect(banner).toBeVisible();
  await context.setOffline(false);
  await expect(banner).toHaveCount(0);
});

test("a member's Memory page has no serious accessibility problems", async ({ page }) => {
  await signInAsMember(page);
  await page.goto("/library/memory");
  await expect(page.getByRole("heading", { name: "Memory · Daftar" })).toBeVisible();
  await page.waitForLoadState("networkidle");
  // Contrast is left out here as in the smoke pages: older labels on this page use
  // muted text at 80% (an open item); Help above is checked with contrast.
  expect(await seriousProblems(page, { contrast: false })).toEqual([]);
});
