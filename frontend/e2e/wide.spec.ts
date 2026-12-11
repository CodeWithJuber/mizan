import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Wide research against the mock API (docs/wide-research.md): a table is planned from the
// person's words, checked on the card (items, columns, cost), started, followed live, a
// failed row retried and the table exported; Start is refused with the numbers when the
// estimate is over the money left; items a search found are marked, and Stop stops.

const REQUEST = "Find the founders and funding of these companies:\n- Stripe\n- Plaid\n- Ghost Co";

async function signIn(page: Page, wide: { left?: number; hold?: boolean; sourcesMissing?: boolean; scriptureColumn?: boolean } = {}) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  // Desktop and phone share one mock server: each test starts with no runs.
  const token = await page.evaluate(() => localStorage.getItem("mizan_token"));
  await page.request.post("/api/e2e/wide/reset", { headers: { Authorization: `Bearer ${token}` }, data: wide });
}

async function noSeriousViolations(page: Page) {
  const scan = await new AxeBuilder({ page }).include("main").analyze();
  expect(scan.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);
}

async function plan(page: Page, request: string) {
  await page.goto("/research/wide");
  await page.getByLabel("What to find, and for which items").fill(request);
  await page.getByRole("button", { name: "Plan the table" }).click();
  await expect(page).toHaveURL(/run=/);
  return page.getByRole("region", { name: "Wide research plan" });
}

test("a table is planned, checked, started, followed live, retried and exported", async ({ page }) => {
  await signIn(page);
  await page.goto("/research/wide");
  await expect(page.getByRole("heading", { name: "Research", level: 1 })).toBeVisible();
  await expect(page.getByText("No runs yet.")).toBeVisible();
  await noSeriousViolations(page);

  const card = await plan(page, REQUEST);
  for (const name of ["Stripe", "Plaid", "Ghost Co"]) await expect(card.getByRole("listitem").filter({ hasText: name })).toBeVisible();
  await expect(card.getByText("About $0.15 (3 items × $0.05), a guess from what earlier rows cost. This run never costs more than $2.00: it stops there, even if the guess was low. No spending limit of yours applies; this cap does.")).toBeVisible();
  await expect(card.getByText(/found by a search/)).toHaveCount(0); // the person named every item

  // A column added on the card is saved before Start.
  await card.getByRole("button", { name: "Add a column" }).click();
  await card.getByLabel("Column 3 name").fill("Website");
  await card.getByLabel("Column 3 type").selectOption("url");
  await expect(card.getByRole("button", { name: "Start: 3 rows" })).toBeDisabled();
  const saved = page.waitForRequest((r) => r.url().includes("/api/wide/") && r.method() === "PATCH");
  await card.getByRole("button", { name: "Save the columns" }).click();
  expect((await saved).postDataJSON().columns.map((c: { name: string }) => c.name)).toEqual(["Founders", "Funding", "Website"]);
  await noSeriousViolations(page);

  await card.getByRole("button", { name: "Start: 3 rows" }).click();
  const table = page.getByRole("region", { name: "Wide research table" });
  await expect(table.getByText("2 of 3 rows done")).toBeVisible();
  await expect(table.getByText("1 failed")).toBeVisible();
  const stripe = table.getByRole("row", { name: /Stripe/ });
  await expect(stripe.getByText("The founders of Stripe")).toBeVisible();
  await expect(stripe.getByRole("link", { name: /stripe\.example/ })).toHaveAttribute("href", "https://stripe.example/about");
  await expect(stripe.getByText("not found").first()).toBeVisible(); // no source, no value
  await expect(table.getByRole("row", { name: /Ghost Co/ }).getByText("The helper could not finish this item.")).toBeVisible();
  await noSeriousViolations(page);

  await table.getByRole("button", { name: "Retry 1 row" }).click();
  await expect(table.getByText("3 of 3 rows done")).toBeVisible();
  await expect(table.getByText("Finished")).toBeVisible();

  const download = page.waitForEvent("download");
  await table.getByRole("button", { name: "Export CSV" }).click();
  expect((await download).suggestedFilename()).toMatch(/^wide-research-[0-9a-f]{8}\.csv$/);

  // The run is listed with what it found.
  await page.getByRole("link", { name: "All runs" }).click();
  await expect(page.getByRole("link", { name: /Find the founders and funding/ })).toContainText("3 of 3 rows done");
});

test("Start is refused, with the numbers, when the estimate is over the money left", async ({ page }) => {
  await signIn(page, { left: 0.1 });
  const card = await plan(page, REQUEST);
  await expect(card.getByText(/\$0\.10 left/)).toBeVisible();
  await expect(card.getByText(/Start will be refused/)).toBeVisible();
  await card.getByRole("button", { name: "Start: 3 rows" }).click();
  const refusal = card.getByRole("alert");
  await expect(refusal).toContainText("$0.15");
  await expect(refusal).toContainText("$0.10");
  await expect(page.getByRole("region", { name: "Wide research table" })).toHaveCount(0);
  await noSeriousViolations(page);
});

test("the card says before Start that the Quran and hadith sources are not loaded", async ({ page }) => {
  await signIn(page, { sourcesMissing: true });
  const card = await plan(page, REQUEST);
  await expect(card.getByText(/Quran and hadith sources are not loaded/)).toBeVisible();
  await noSeriousViolations(page);
});

test("the card names the column that reads as scripture before Start", async ({ page }) => {
  await signIn(page, { scriptureColumn: true });
  const card = await plan(page, REQUEST);
  await expect(card.getByText(/reads as scripture or about the deen.*Rename the column/)).toBeVisible();
  await noSeriousViolations(page);
});

test("items a search found are marked before Start, and Stop stops the run", async ({ page }) => {
  await signIn(page, { hold: true });
  const card = await plan(page, "Find the founders of the top payment firms");
  await expect(card.getByText("2 items were found by a search, not named by you: check them before you start.")).toBeVisible();
  await expect(card.getByRole("listitem").filter({ hasText: "Adyen" })).toContainText("found");

  await card.getByRole("button", { name: "Start: 2 rows" }).click();
  const table = page.getByRole("region", { name: "Wide research table" });
  await expect(table.getByText("You can close this tab")).toBeVisible();
  await expect(table.getByText("Working", { exact: true }).first()).toBeVisible();
  await table.getByRole("button", { name: "Stop" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Stop" }).click();
  await expect(table.getByText("Stopped by you")).toBeVisible();
  await expect(table.getByText("2 skipped")).toBeVisible();
  await expect(table.getByRole("button", { name: "Retry 2 rows" })).toBeVisible();
});
