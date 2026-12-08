import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// "Delete old copies" on a job that runs on a fresh copy of a project each time
// (docs/automation.md), against the mock API: three copies, the newest kept, one in use
// by a run and so left. Only the job's owner sees the button.

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  // Desktop and phone share one mock server: each test starts from its own state.
  const token = await page.evaluate(() => localStorage.getItem("mizan_token"));
  await page.request.post("/api/e2e/automation/reset", { headers: { Authorization: `Bearer ${token}` } });
}

test("a fresh-copy job's old copies are listed, then deleted but the newest", async ({ page }) => {
  await signIn(page);
  await page.goto("/automations/schedules");
  await expect(page.getByText("Nightly lint")).toBeVisible();
  // Someone else's job (an administrator sees it) offers no such button.
  await expect(page.getByRole("button", { name: "Delete old copies" })).toHaveCount(1);

  await page.getByRole("button", { name: "Delete old copies" }).click();
  const dialog = page.getByRole("dialog", { name: /Delete old copies · Nightly lint/ });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("heading", { name: "To delete (2)" })).toBeVisible();
  await expect(dialog.getByText("App (job 2026-12-05 02:00 UTC)")).toBeVisible();
  await expect(dialog.getByRole("heading", { name: "Kept" })).toBeVisible();
  await expect(dialog.getByText("App (job 2026-12-07 02:00 UTC)")).toBeVisible();

  const scan = await new AxeBuilder({ page }).include("[role=dialog]").analyze();
  expect(scan.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([]);

  await dialog.getByRole("button", { name: "Delete 2 old copies" }).click();
  await expect(dialog).toBeHidden();
  // One went, one is in use by a run: the toast says which and what to do next.
  await expect(page.getByText("Deleted 1 old copy")).toBeVisible();
  await expect(page.getByText(/1 copy is in use by a run and was left\. Try again once it ends\./)).toBeVisible();

  // Opened again: the copy in use is still there, so one remains to delete.
  await page.getByRole("button", { name: "Delete old copies" }).click();
  await expect(page.getByRole("dialog").getByRole("heading", { name: "To delete (1)" })).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("dialog")).toBeHidden();
});
