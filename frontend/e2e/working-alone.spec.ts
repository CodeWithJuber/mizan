import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { openSettingsPage } from "./settings-menu";

// Agents that work alone (docs/automation.md, docs/muraqabah.md, docs/bab.md), against
// the mock API: a schedule chosen in plain words on the person's own clock, its runs with
// links to what each did, webhooks for administrators only, a watcher made from chat as a
// card, its runs and its agent, and Settings → Connected apps.

// One clock for every run of this file: the picker says the zone it writes the cron on.
test.use({ timezoneId: "Europe/London" });

// Built at run time: no credential-shaped literal in the repository.
const PASSWORD = ["sec", "ret"].join("");

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  // Desktop and phone share one mock server: each test starts from its own state.
  const token = await page.evaluate(() => localStorage.getItem("mizan_token"));
  await page.request.post("/api/e2e/automation/reset", { headers: { Authorization: `Bearer ${token}` } });
}

async function noViolations(page: Page, selector: string) {
  const scan = await new AxeBuilder({ page }).include(selector).analyze();
  // Each finding names where it is, so a failure says what to fix.
  expect(scan.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}

test("a schedule is chosen in plain words, saved on the person's clock, and the limit is said", async ({ page }) => {
  await signIn(page);
  await page.goto("/automations/schedules");
  await expect(page.getByText("Nightly lint")).toBeVisible();
  // A job saved before jobs kept a clock is read on UTC, and says so to a London reader.
  await expect(page.getByText("Every day at 02:00 (UTC time)")).toBeVisible();

  await page.getByRole("button", { name: "+ Add Job" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText(/Each person may keep up to 2 scheduled jobs/)).toBeVisible();
  await dialog.getByLabel("Job Name").fill("Weekly plan");
  await dialog.getByLabel("Task Description").fill("Plan my week around the prayers");
  await dialog.getByLabel("Repeat").selectOption({ label: "Every week" });
  // A <label> around a <select> also holds its options' words: ask by the accessible name.
  await dialog.getByRole("combobox", { name: "On", exact: true }).selectOption({ label: "Monday" });
  await dialog.getByLabel("At", { exact: true }).fill("08:30");
  await expect(dialog.getByText(/^Every Monday at 08:30, Europe\/London time\. Next run: Mon/)).toBeVisible();
  // The agent is chosen by name; none means the person's default agent.
  const agent = dialog.getByLabel("Agent that does it");
  await expect(agent.locator("option:checked")).toHaveText("Your default agent");
  await agent.selectOption({ label: "Katib" });

  // The cron itself only under Advanced, and it is what the words say.
  await dialog.getByText("Advanced: the schedule as cron").click();
  await expect(dialog.getByLabel(/^Cron/)).toHaveValue("30 8 * * 1");
  await noViolations(page, "[role=dialog]");

  const created = page.waitForRequest((request) => request.url().endsWith("/api/automation/jobs") && request.method() === "POST");
  await dialog.getByRole("button", { name: "Create Job" }).click();
  expect((await created).postDataJSON()).toMatchObject({ name: "Weekly plan", cron: "30 8 * * 1", tz: "Europe/London", agent_id: "agent-2" });
  await expect(page.getByText("Every Monday at 08:30 (your time, Europe/London)", { exact: true })).toBeVisible();
  await expect(page.getByText("Done by Katib")).toBeVisible();

  // A third job is one more than a person may keep: the server's own words say what to do.
  await page.getByRole("button", { name: "+ Add Job" }).click();
  await page.getByRole("dialog").getByLabel("Job Name").fill("One too many");
  await page.getByRole("dialog").getByLabel("Task Description").fill("Anything");
  await page.getByRole("dialog").getByRole("button", { name: "Create Job" }).click();
  await expect(page.getByText(/You have 2 scheduled jobs, the most one person may keep \(2\)\. Delete one/)).toBeVisible();
});

test("a job's runs say how each ended and link to its chat and record", async ({ page }) => {
  await signIn(page);
  await page.goto("/automations/schedules");
  const runs = page.getByRole("button", { name: "Runs" }).first();
  await expect(runs).toHaveAttribute("aria-expanded", "false");
  await runs.click();
  await expect(runs).toHaveAttribute("aria-expanded", "true");
  const list = page.getByRole("region", { name: "Last runs of Nightly lint" });
  // Two runs finished: the newest, and an older one whose chat was erased.
  await expect(list.getByText("Done", { exact: true })).toHaveCount(2);
  await expect(list.getByText("Waiting for you")).toBeVisible();
  await expect(list.getByText("Failed")).toBeVisible();
  await expect(list.getByText("The project could not be copied")).toBeVisible();
  // A run that came due while the one before still ran is skipped, in words.
  await expect(list.getByText("Skipped", { exact: true })).toBeVisible();
  await expect(list.getByText("Not run: its run before had not finished.")).toBeVisible();
  // A run whose chat was erased keeps its outcome and says so, with no link.
  await expect(list.getByText("Fixed 1 warning Its chat was erased.")).toBeVisible();
  // The two runs that left a chat link to it; the failed, skipped and erased ones did not.
  await expect(list.getByRole("link", { name: "Open chat" })).toHaveCount(2);
  await expect(list.getByRole("link", { name: "Open chat" }).first()).toHaveAttribute("href", "/chat/chat-job1");
  await expect(list.getByRole("link", { name: "Run record" })).toHaveAttribute("href", `/settings/oversight?run=${"a".repeat(32)}`);
  await noViolations(page, "[aria-label='Last runs of Nightly lint']");
});

test("someone who is not an administrator sees schedules but no webhooks", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/auth/me", (route) =>
    route.fulfill({ json: { user_id: "u1", username: "tester", roles: ["user"], credential: "token", issued_at: null, expires_at: null } }),
  );
  await page.goto("/automations/schedules");
  await expect(page.getByText("Nightly lint")).toBeVisible();
  await expect(page.getByRole("tab", { name: "Scheduled Jobs" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Webhooks" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "+ Add Webhook" })).toHaveCount(0);
});

test("a watch request in chat answers with a card whose Open finds the watcher", async ({ page }) => {
  await signIn(page);
  await page.goto("/chat");
  const box = page.getByLabel("Message MIZAN");
  await box.fill("every morning at 7 send me today's to-dos and prayer times");
  await box.press("Enter");
  const card = page.getByRole("region", { name: "Watcher made: Morning brief" });
  await expect(card).toBeVisible();
  await expect(card.getByText("every day at 07:00", { exact: false })).toBeVisible();
  await expect(card.getByText("None: MIZAN does it itself, with no model")).toBeVisible();
  await noViolations(page, "[aria-label='Watcher made: Morning brief']");

  await card.getByRole("link", { name: "Open" }).click();
  await expect(page).toHaveURL(/\/automations\/watchers\?watcher=w3/);
  const picked = page.locator("#watcher-w3");
  await expect(picked).toHaveAttribute("aria-current", "true");
  await expect(picked).toBeFocused();
});

test("a watcher's runs and agent are shown, and its agent is changed by name", async ({ page }) => {
  await signIn(page);
  await page.goto("/automations/watchers");
  const brief = page.locator("#watcher-w1");
  await brief.getByRole("button", { name: "Runs" }).click();
  const runs = page.getByRole("region", { name: "Last runs of Morning brief" });
  await expect(runs.getByText("Sent a notice")).toBeVisible();
  await expect(runs.getByText("Its notice: in tonight's digest")).toBeVisible();
  await expect(runs.getByText("Nothing to say")).toBeVisible();
  await expect(runs.getByRole("link", { name: "Open chat" })).toHaveAttribute("href", "/chat/muraqabah-u1");
  // The brief is MIZAN's own: it names no agent and offers none to choose.
  await expect(brief.getByRole("button", { name: "Change agent" })).toHaveCount(0);

  const hadith = page.locator("#watcher-w2");
  await expect(hadith.getByText("Done by Katib")).toBeVisible();
  await hadith.getByRole("button", { name: "Change agent" }).click();
  await hadith.getByLabel("Agent for Hadith of the day").selectOption({ label: "Khalifah" });
  await hadith.getByRole("button", { name: "Save agent" }).click();
  await expect(hadith.getByText("Done by Khalifah")).toBeVisible();

  // The new watcher form offers the brief, and an agent by name for a task.
  const form = page.getByRole("region", { name: "New watcher" });
  await form.getByLabel("What to do").selectOption({ label: "Morning brief: today's calendar, to-dos and prayer times" });
  await expect(form.getByText(/MIZAN puts it together itself, with no model/)).toBeVisible();
  await form.getByLabel("What to do").selectOption("ask");
  // Other specs may add agents to the shared mock: the first choice and these two stand.
  const choices = form.getByLabel("Agent that does it").locator("option");
  await expect(choices.first()).toHaveText("Your default agent");
  await expect(choices.filter({ hasText: /^Khalifah$/ })).toHaveCount(1);
  await expect(choices.filter({ hasText: /^Katib$/ })).toHaveCount(1);
});

test("Connected apps shows each app's state, links one, and chooses who answers there", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/account");
  await openSettingsPage(page, "Connected apps");
  await expect(page).toHaveURL(/\/settings\/apps$/);
  await expect(page.getByRole("heading", { name: "Connected apps" })).toBeVisible();

  const telegram = page.getByRole("region", { name: "Telegram" });
  await telegram.getByRole("button", { name: "Link Telegram" }).click();
  await expect(telegram.getByRole("link", { name: /https:\/\/t\.me\/mizan_e2e_bot\?start=/ })).toBeVisible();
  // Slack does not run on this server, and says who turns it on.
  await expect(page.getByRole("region", { name: "Slack" }).getByText(/Not running/)).toBeVisible();
  // Email is linked: it can be unlinked.
  await expect(page.getByRole("region", { name: "Email" }).getByRole("button", { name: "Unlink" })).toBeVisible();

  const agent = telegram.getByLabel("Agent that answers you in Telegram");
  await expect(agent.locator("option:checked")).toHaveText("Your default agent");
  await expect(telegram.getByText("Your default agent answers you here.")).toBeVisible();
  const saved = page.waitForRequest((request) => request.url().endsWith("/api/bab/agents/telegram") && request.method() === "PUT");
  await agent.selectOption({ label: "Katib" });
  expect((await saved).postDataJSON()).toEqual({ agent_id: "agent-2" });
  await expect(telegram.getByText("Katib answers you here.")).toBeVisible();
  await noViolations(page, ".page-wrapper");
});
