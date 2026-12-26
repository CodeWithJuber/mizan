import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// The coding workspace, phase 1, against the mock API:
// - the coding home starts a session on a project and lists it (FR-001);
// - a project's Sessions menu switches chats and starts a new one (FR-002);
// - the status bar shows the model, context, cost and verification, and sends a
//   chosen effort with the next message only (FR-003), and a model picked from the list;
// - an answer lists its model calls and opens its run record (FR-004).

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
}

const phone = (page: Page) => page.viewportSize()!.width < 768;

/** On a phone the project view shows one side at a time. */
async function showChat(page: Page) {
  if (phone(page)) await page.getByRole("button", { name: "Chat", exact: true }).click();
}

/** Ask first is the default: allow the file the reply asks to write. */
async function allowEdit(page: Page) {
  await page.getByRole("alert").filter({ hasText: "Write src/Todo.jsx" }).getByRole("button", { name: "Allow", exact: true }).click();
}

/** Starts a session from the coding home on a new project; returns the project's name. */
async function startFromHome(page: Page, task: string): Promise<string> {
  const name = `home-${Date.now().toString(36)}`;
  await page.goto("/code");
  await page.getByLabel("What should MIZAN build?").fill(task);
  await page.getByLabel("Project", { exact: true }).selectOption({ label: "New project…" });
  await page.getByLabel("New project's name").fill(name);
  await page.getByRole("button", { name: "Start" }).click();
  await expect(page).toHaveURL(/\/code\/ws-/);
  await expect(page.getByRole("heading", { name })).toBeVisible();
  await showChat(page);
  await allowEdit(page);
  await expect(page.getByText("Built the todo app")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("button", { name: "Send message" })).toBeVisible({ timeout: 20_000 });
  return name;
}

test("the coding home starts a session on a new project and lists it", async ({ page }) => {
  await signIn(page);
  await page.goto("/code");
  await expect(page.getByRole("heading", { name: "Code", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Your coding sessions" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Start" })).toBeDisabled();

  let streams = 0;
  page.on("request", (request) => {
    if (request.url().includes("/api/chat/stream") && request.method() === "POST") streams += 1;
  });
  const name = await startFromHome(page, "Add a dark mode toggle");
  // The task was sent once, as the chat's first message, and "new" left the URL.
  expect(streams).toBe(1);
  await expect(page.getByRole("main").getByText("Add a dark mode toggle")).toHaveCount(1);
  await expect(page).not.toHaveURL(/new=1/);

  await page.goto("/code");
  const recent = page.getByRole("region", { name: /Recent/ });
  const row = recent.getByRole("link").filter({ hasText: "Add a dark mode toggle" }).first();
  await expect(row).toContainText(name);
  await expect(row).toContainText("Idle");
  await row.click();
  await expect(page).toHaveURL(/\/code\/ws-[^?]+\?chat=/);
  await expect(page.getByRole("heading", { name })).toBeVisible();
});

test("the status bar shows the run and sends a chosen effort with the next message only", async ({ page }) => {
  await signIn(page);
  await startFromHome(page, "Build a todo app in React");
  const bar = page.getByRole("region", { name: "Session status" });
  await expect(bar).toContainText("Context 34% · 68.0k of 200.0k");
  await expect(bar).toContainText("This chat ~$0.0006 · Today $4.20 left");
  await expect(bar).toContainText("Verified · 12 passed");

  await bar.getByRole("button", { name: /^Effort:/ }).click();
  await page.getByRole("menuitemradio", { name: "Max" }).click();
  await page.keyboard.press("Escape");
  await expect(bar.getByRole("button", { name: /^Effort: Max/ })).toBeVisible();

  const sent = page.waitForRequest((request) => request.url().includes("/api/chat/stream") && request.method() === "POST");
  const box = page.getByLabel("Message MIZAN");
  await box.fill("Now add a dark mode toggle");
  await box.press("Enter");
  expect((await sent).postDataJSON().effort).toBe("max");
  await allowEdit(page);
  await expect(page.getByRole("button", { name: "Send message" })).toBeVisible({ timeout: 20_000 });
  // For the next message only, as a model chosen for one message is.
  await expect(bar.getByRole("button", { name: /^Effort: default/ })).toBeVisible();
});

test("the status bar's model picker lists the models and sends the chosen one", async ({ page }) => {
  await signIn(page);
  await startFromHome(page, "Build a todo app with a model picked");
  const bar = page.getByRole("region", { name: "Session status" });
  await bar.getByRole("button", { name: /^Model:/ }).click();
  const choices = page.getByRole("radiogroup", { name: "Model for the next message" });
  await expect(choices.getByRole("radio", { name: /Llama 3\.3/ })).toBeVisible();
  await expect(page.getByText("Anthropic · $1 in · $5 out per million tokens")).toBeVisible();
  await page.getByLabel("Search models").fill("haiku");
  await expect(choices.getByRole("radio", { name: /Llama 3\.3/ })).toHaveCount(0);
  await choices.getByRole("radio", { name: /Claude Haiku 5\.5/ }).click();
  await page.keyboard.press("Escape");
  await expect(bar.getByRole("button", { name: /^Model: claude-haiku-5-5/ })).toBeVisible();

  const sent = page.waitForRequest((request) => request.url().includes("/api/chat/stream") && request.method() === "POST");
  const box = page.getByLabel("Message MIZAN");
  await box.fill("Now add a counter");
  await box.press("Enter");
  expect((await sent).postDataJSON().model_override).toBe("claude-haiku-5-5");
});

test("the Sessions menu starts a new session and switches back", async ({ page }) => {
  await signIn(page);
  await startFromHome(page, "Build a todo app with a counter");
  const first = new URL(page.url()).searchParams.get("chat");

  await page.getByRole("button", { name: "Sessions of this project" }).click();
  await page.getByRole("menuitem", { name: "New session" }).click();
  // The thread is empty (the sidebar's chat list still names the earlier chat).
  await expect(page.getByRole("main").getByText("Build a todo app with a counter")).toHaveCount(0);

  await page.getByRole("button", { name: "Sessions of this project" }).click();
  await page.getByRole("menuitem").filter({ hasText: "Build a todo app with a counter" }).click();
  await expect(page).toHaveURL(/\?chat=/);
  if (first) expect(new URL(page.url()).searchParams.get("chat")).toBe(first);
  await expect(page.getByText("Built the todo app")).toBeVisible();
});

test("an answer lists its model calls and opens its run record", async ({ page }) => {
  await signIn(page);
  await startFromHome(page, "Build a todo app with tests");
  await page.getByTitle("Show sources and checks").last().click();
  const calls = page.getByRole("list", { name: "Model calls" });
  await expect(calls.getByRole("listitem")).toHaveCount(2);
  // The cached prompt counts as input: 4 + 6,000 + 900, never "4 in" (#127).
  await expect(calls.getByRole("listitem").first()).toContainText("6.9k in / 20 out");
  await expect(page.getByText("13.8k in / 60 out", { exact: false }).first()).toBeVisible();
  if (process.env.SHOTS_DIR) {
    await page.screenshot({ path: `${process.env.SHOTS_DIR}/127-calls-${test.info().project.name}.png`, fullPage: true });
  }
  // Who did the work: a smaller model tried first, and the agent's own model took over.
  await expect(page.getByText("Teacher called · claude-haiku-5-5")).toBeVisible();
  await expect(page.getByText(/qwen3:4b, a smaller model, tried first, but its work failed MIZAN's checks/)).toBeVisible();
  if (process.env.SHOTS_DIR) {
    await page.screenshot({ path: `${process.env.SHOTS_DIR}/who-answered-${test.info().project.name}.png` });
  }
  // Why a line from another chat was used (#126).
  await expect(page.getByText("recalled for: tests, todo")).toBeVisible();
  if (process.env.SHOTS_DIR) {
    await page.getByText("recalled for: tests, todo").scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${process.env.SHOTS_DIR}/126-recalled-${test.info().project.name}.png` });
  }
  await page.getByRole("link", { name: "Open this run's record" }).click();
  await expect(page).toHaveURL(new RegExp(`/settings/oversight\\?run=${"a".repeat(32)}`));
  await expect(page.getByRole("heading", { name: "This run" })).toBeVisible();
});

test("the coding home has no serious accessibility problems", async ({ page }) => {
  await signIn(page);
  await page.goto("/code");
  await expect(page.getByRole("heading", { name: "Your coding sessions" })).toBeVisible();
  await page.waitForLoadState("networkidle");
  // Colour contrast included.
  const results = await new AxeBuilder({ page }).analyze();
  const serious = results.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
});
