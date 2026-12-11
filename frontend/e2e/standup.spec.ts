import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Standup against the mock API: one tile per run status, a sub-agent under its caller,
// "Answer in the chat" for the run that needs you, recent runs, and the admin view.

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
}

test("the standup shows each run's status, its sub-agents and what needs you", async ({ page }) => {
  await signIn(page);
  await page.goto("/agents/standup");
  await expect(page.getByRole("heading", { name: "Standup", level: 1 })).toBeVisible();
  const now = page.getByRole("region", { name: "Now" });
  await expect(now.getByText("Deploy the landing page")).toBeVisible();
  await expect(now.getByText("Needs you")).toBeVisible();
  const answer = now.getByRole("link", { name: "Answer in the chat" });
  await expect(answer).toHaveAttribute("href", "/chat/chat-r1");
  await expect(now.getByText("Waiting on a sub-agent")).toBeVisible();
  const subs = now.getByRole("list", { name: "Sub-agents of Lead" });
  await expect(subs.getByText("Explorer")).toBeVisible();
  await expect(subs.getByText("CHANGELOG.md", { exact: false })).toBeVisible();
  await expect(now.getByText(/No progress for/)).toBeVisible();
  await expect(page.getByText(/1 needs you · .*1 stalled/).first()).toBeVisible();
  await expect(page.getByRole("region", { name: "Earlier today (12 hours)" }).getByText("Fix the login test")).toBeVisible();

  const computer = page.getByRole("region", { name: "On your computer" });
  await expect(computer.getByText("laptop · reported", { exact: false })).toBeVisible();
  await expect(computer.getByText("Claude Code")).toBeVisible();
  await expect(computer.getByText("AskUserQuestion")).toBeVisible();
  await expect(computer.getByText("2 sub-agents, 1 working")).toBeVisible();

  const everyone = page.getByRole("region", { name: "Everyone (administrators)" });
  await expect(everyone.getByText("for tester").first()).toBeVisible();
  await expect(everyone.getByText("Deploy the landing page")).toHaveCount(0); // no words

  const scan = await new AxeBuilder({ page }).include("main").analyze();
  expect(scan.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);
});

test("a run replays step by step with the moments worth a look", async ({ page }) => {
  await signIn(page);
  await page.goto("/agents/standup");
  const recent = page.getByRole("region", { name: "Earlier today (12 hours)" });
  await recent.getByRole("button", { name: /Fix the login test/ }).click();
  const moments = recent.getByRole("list", { name: "Moments worth a look" });
  await expect(moments.getByRole("button", { name: /workspace_run failed 3 times in a row/ })).toBeVisible();
  await expect(moments.getByRole("button", { name: /workspace_write denied/ })).toBeVisible();
  await expect(moments.getByRole("button", { name: /Waited 1m 30s/ })).toBeVisible();
  await recent.getByLabel("Playback speed").selectOption("8");
  await recent.getByRole("button", { name: "Play" }).click();
  await expect(recent.getByText(/Step \d of 6/)).toBeVisible();
  await expect(recent.getByText("The login test passes now.")).toBeVisible({ timeout: 15_000 });
  await expect(recent.getByRole("button", { name: "Play" })).toBeVisible(); // played to the end
});

test("an interrupted run is continued from its chat only when the person says so", async ({ page }) => {
  await signIn(page);
  await page.goto(`/chat/chat-resume?continue=${"e".repeat(32)}`);
  const banner = page.getByRole("region", { name: "Interrupted run" });
  await expect(banner).toContainText("Check the three invoices");
  await expect(banner).toContainText("after 1 tool call");
  const sent = page.waitForRequest((request) => request.url().includes("/api/chat/stream") && request.method() === "POST");
  await banner.getByRole("button", { name: "Continue the run" }).click();
  const body = (await sent).postDataJSON();
  expect(body.continue_run).toBe("e".repeat(32));
  expect(body.content).toBe("Check the three invoices");
  await expect(banner).toHaveCount(0);
});
