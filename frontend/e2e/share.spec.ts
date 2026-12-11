import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Share links against the mock API: a person makes a read-only link to a chat, someone
// with no account opens it, the owner sees the view counted, turns the link off, and
// the same link no longer opens.

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  // Each test starts with no links (desktop and phone share one mock server).
  const token = await page.evaluate(() => localStorage.getItem("mizan_token"));
  await page.request.post("/api/e2e/shares/reset", { headers: { Authorization: `Bearer ${token}` } });
}

const serious = async (page: Page, include: string) => {
  const scan = await new AxeBuilder({ page }).include(include).analyze();
  return scan.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
};

test("a shared chat opens without an account, and stops opening once turned off", async ({ page, browser }) => {
  await signIn(page);
  await page.goto("/library/shared");
  await expect(page.getByText("No shared links yet.")).toBeVisible();
  expect(await serious(page, "main")).toEqual([]);

  // Make a link: choose the chat, see what the link will show, pick how long it lasts.
  await page.getByRole("button", { name: "New link" }).click();
  const picker = page.getByRole("dialog", { name: "Choose a chat to share" });
  await picker.getByLabel("Find a chat by its words").fill("Invoices");
  await picker.getByRole("button", { name: /Invoices/ }).click();

  const dialog = page.getByRole("dialog", { name: "Share this chat by link" });
  const preview = dialog.getByRole("region", { name: "What the link shows" });
  await expect(preview.getByText("Check the three invoices")).toBeVisible();
  await dialog.getByRole("radio", { name: "30 days" }).click();
  expect(await serious(page, '[role="dialog"]')).toEqual([]);
  const made = page.waitForRequest((request) => request.url().endsWith("/api/shares") && request.method() === "POST");
  await dialog.getByRole("button", { name: "Create link" }).click();
  expect((await made).postDataJSON()).toEqual({ chat_id: "chat-cut", expires_in_days: 30 });

  const link = await dialog.getByLabel("Your link").inputValue();
  expect(link).toMatch(/\/s\/[A-Za-z0-9_-]{22}$/);
  await dialog.getByRole("button", { name: "Close" }).first().click();
  await expect(dialog).toHaveCount(0);

  const row = page.getByRole("region", { name: /Your links/ }).getByRole("listitem").filter({ hasText: "Invoices" });
  await expect(row).toContainText("0 views");
  await expect(row).toContainText(/Stops opening/);

  // Someone with the link and no account reads the snapshot, outside the app.
  const reader = await browser.newContext({ viewport: page.viewportSize() ?? undefined });
  const stranger = await reader.newPage();
  await stranger.goto(link);
  await expect(stranger.getByRole("heading", { level: 1, name: "Invoices" })).toBeVisible();
  await expect(stranger.getByText(/Shared snapshot/)).toBeVisible();
  await expect(stranger.getByRole("article", { name: "Question" })).toContainText("Check the three invoices");
  await expect(stranger.getByRole("link", { name: "Made with MIZAN" })).toBeVisible();
  // No app around it: no sidebar, no composer, nothing of anyone's chats.
  await expect(stranger.getByRole("navigation")).toHaveCount(0);
  await expect(stranger.getByRole("textbox")).toHaveCount(0);
  expect(await stranger.evaluate(() => localStorage.getItem("mizan_token"))).toBeNull();
  expect(await serious(stranger, "body")).toEqual([]);

  // The owner sees the view counted, then turns the link off.
  await page.reload();
  await expect(row).toContainText("1 view");
  await row.getByRole("button", { name: "Turn off" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Turn off" }).click();
  await expect(page.getByText("No shared links yet.")).toBeVisible();

  // The same link no longer opens, and says so plainly.
  await stranger.reload();
  await expect(stranger.getByText(/This link does not open/)).toBeVisible();
  await expect(stranger.getByText("Check the three invoices")).toHaveCount(0);
  await reader.close();
});
