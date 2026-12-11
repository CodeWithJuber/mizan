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

  // The button fades up once the list has loaded (transition-all); a scan mid-fade
  // measures a contrast nobody sees once it settles.
  const remove = dialog.getByRole("button", { name: "Delete 2 old copies" });
  await expect(remove).toHaveCSS("opacity", "1");
  const scan = await new AxeBuilder({ page }).include("[role=dialog]").analyze();
  expect(scan.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([]);

  await remove.click();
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

test("the owner changes a job's project in a dialog; another person's job offers no button", async ({ page }, testInfo) => {
  await signIn(page);
  const token = await page.evaluate(() => localStorage.getItem("mizan_token"));
  // One project of the person's own, named per run (desktop and phone share the server).
  const name = `Parser ${testInfo.project.name}`;
  await page.request.post("/api/workspaces", { data: { name }, headers: { Authorization: `Bearer ${token}` } });
  await page.goto("/automations/schedules");
  await expect(page.getByText("Nightly lint")).toBeVisible();
  await expect(page.getByRole("button", { name: "Change project" })).toHaveCount(1);

  await page.getByRole("button", { name: "Change project" }).click();
  const dialog = page.getByRole("dialog", { name: /Change project · Nightly lint/ });
  await expect(dialog).toBeVisible();
  // The job's project was deleted since: it is named so, and Save waits for a change.
  const select = dialog.getByLabel(/Project/);
  await expect(select.locator("option:checked")).toHaveText("A project that is no longer listed");
  await expect(dialog.getByRole("button", { name: "Save project" })).toBeDisabled();

  const scan = await new AxeBuilder({ page }).include("[role=dialog]").analyze();
  expect(scan.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([]);

  await select.selectOption({ label: name });
  await dialog.getByRole("switch", { name: "Run on a fresh copy" }).click();
  await dialog.getByRole("button", { name: "Save project" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText("Project changed")).toBeVisible();
  await expect(page.getByText(`On ${name}`)).toBeVisible();
});
