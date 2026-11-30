import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Documents against the mock API: an invoice whose total does not add up waits for
// review; a correction is checked again; an upload is read; a document is deleted.

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  // Each test starts from the mock's own documents (desktop and phone share one mock server).
  const token = await page.evaluate(() => localStorage.getItem("mizan_token"));
  await page.request.post("/api/e2e/documents/reset", { headers: { Authorization: `Bearer ${token}` } });
}

test("a document that does not add up waits for review, and a correction is checked again", async ({ page }) => {
  await signIn(page);
  await page.goto("/library/documents");
  const list = page.getByRole("region", { name: /Your documents/ });
  await expect(list.getByText("Needs your review")).toBeVisible();
  await list.getByRole("button", { name: /invoice-acme\.pdf/ }).click();
  await expect(page).toHaveURL(/doc=/);

  const detail = page.getByRole("region", { name: "The document" });
  await expect(detail.getByText("Read from: “Total AED 520.00”")).toBeVisible();
  await expect(detail.getByText("subtotal + tax = total")).toBeVisible();
  await expect(detail.getByText(/total says 520/)).toBeVisible();

  const scan = await new AxeBuilder({ page }).include("main").analyze();
  expect(scan.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);

  await detail.getByLabel("Total", { exact: true }).fill("525");
  const sent = page.waitForRequest((request) => request.url().includes("/api/documents/") && request.method() === "PATCH");
  await detail.getByRole("button", { name: "Check my corrections" }).click();
  const body = (await sent).postDataJSON();
  expect(body.fields.total).toEqual({ value: "525", quote: "Total AED 520.00" }); // the quote is not changed
  // The sum adds up now, but 525 is not in the quoted words: it still waits for the person.
  await expect(detail.getByRole("listitem").filter({ hasText: "subtotal + tax = total" })).toContainText("Passed");
  await expect(detail.getByRole("listitem").filter({ hasText: "total is in the document" })).toContainText("Failed");
  await expect(detail.getByText("Needs your review")).toBeVisible();

  await detail.getByRole("button", { name: "Confirm these fields" }).click();
  await expect(detail.getByText("Confirmed by you")).toBeVisible();
  await expect(detail.getByRole("button", { name: /^Confirm/ })).toHaveCount(0);
});

test("an uploaded invoice is read, and a document can be deleted", async ({ page }) => {
  await signIn(page);
  await page.goto("/library/documents");
  await page.getByLabel("Upload an invoice").setInputFiles({ name: "uploaded.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 test") });
  await expect(page).toHaveURL(/doc=/);
  const detail = page.getByRole("region", { name: "The document" });
  await expect(detail.getByRole("heading", { name: "uploaded.pdf" })).toBeVisible();
  await expect(detail.getByText("Needs your review")).toBeVisible();

  await detail.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete" }).click();
  await expect(page).not.toHaveURL(/doc=/);
  await expect(page.getByRole("region", { name: /Your documents/ }).getByText("uploaded.pdf")).toHaveCount(0);
});
