import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Skill Recorder against the mock API (docs/skill-recorder.md): a run that finished well
// is saved as a skill draft, reviewed step by step on Skills → Drafts, saved, and then
// listed among the person's agent skills.

const RUN = "a".repeat(32);

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  // Desktop and phone share one mock server: each test starts with no drafts and no saved skill.
  const token = await page.evaluate(() => localStorage.getItem("mizan_token"));
  await page.request.post("/api/e2e/skills/reset", { headers: { Authorization: `Bearer ${token}` } });
}

async function noSeriousProblems(page: Page) {
  const scan = await new AxeBuilder({ page }).include("main").analyze();
  expect(scan.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);
}

test("a finished run is saved as a skill after its review", async ({ page }) => {
  await signIn(page);
  await page.goto(`/settings/oversight?run=${RUN}`);
  await expect(page.getByRole("heading", { name: "This run" })).toBeVisible();

  const made = page.waitForRequest((request) => request.url().endsWith("/api/skills/drafts") && request.method() === "POST");
  await page.getByRole("button", { name: "Save as skill" }).click();
  expect((await made).postDataJSON()).toEqual({ run_id: RUN });
  await expect(page).toHaveURL(/\/settings\/skills\?tab=drafts&draft=d{32}/);

  const review = page.getByRole("region", { name: "Review the draft" });
  await expect(review.getByLabel("Name", { exact: true })).toHaveValue("weekly-report");
  // Each step in plain words: an input by name, an earlier result, text written afresh.
  await expect(review.getByText('"weekly report {month}"')).toBeVisible();
  await expect(review.getByText(/the result of step 1: results\[0\]\.url/)).toBeVisible();
  await expect(review.getByText("Written afresh each time")).toBeVisible();
  const write = review.getByRole("listitem").filter({ hasText: "workspace_write" });
  await expect(write.getByText("Asks first")).toBeVisible();
  await expect(write.getByLabel("Ask me first")).toHaveCount(0); // a change always asks
  await noSeriousProblems(page);

  // A name that cannot be a skill's is caught before anything is sent.
  await review.getByLabel("Name", { exact: true }).fill("Weekly Report");
  await expect(review.getByRole("alert")).toContainText("lowercase letters");
  await expect(review.getByRole("button", { name: "Save skill" })).toBeDisabled();
  await review.getByLabel("Name", { exact: true }).fill("march-report");

  const changed = page.waitForRequest((request) => /\/api\/skills\/drafts\/d{32}$/.test(request.url()) && request.method() === "PATCH");
  const saved = page.waitForRequest((request) => request.url().endsWith("/save") && request.method() === "POST");
  await review.getByRole("button", { name: "Save skill" }).click();
  expect((await changed).postDataJSON()).toEqual({ name: "march-report" });
  await saved;

  // Saved: the page moves to Agent skills, where the new skill is listed as the person's own.
  await expect(page).not.toHaveURL(/draft=/);
  const skill = page.getByRole("article").filter({ has: page.getByRole("heading", { name: "march-report" }) });
  await expect(skill).toBeVisible();
  await expect(skill.getByText("user", { exact: true })).toBeVisible();
});

test("the drafts tab says what to do when there are none", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/skills?tab=drafts");
  await expect(page.getByText("No drafts yet.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Open run records" })).toHaveAttribute("href", "/settings/oversight");
  await noSeriousProblems(page);
});

test("a draft is deleted after a confirmation", async ({ page }) => {
  await signIn(page);
  await page.goto(`/settings/oversight?run=${RUN}`);
  await page.getByRole("button", { name: "Save as skill" }).click();
  await expect(page).toHaveURL(/draft=/);
  await page.getByRole("button", { name: "Delete draft" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete draft" }).click();
  await expect(page).not.toHaveURL(/draft=/);
  await expect(page.getByText("No drafts yet.")).toBeVisible();
});
