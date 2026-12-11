import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Share links against the mock API: a person makes a read-only link to a chat, someone
// with no account opens it, the owner sees the view counted, turns the link off, and
// the same link no longer opens. The chat shared is the mock's chat-share, which only this
// spec reads and nothing writes to; links are reset before each test and the chat the
// answer test makes is erased after it, so desktop and phone runs find the same mock.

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

const serious = async (page: Page, include: string, exclude?: string) => {
  const builder = new AxeBuilder({ page }).include(include);
  const scan = await (exclude ? builder.exclude(exclude) : builder).analyze();
  return scan.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
};

// An answer's highlighted code is left out, as in agent-run.spec.ts: Shiki's github-light
// keyword colour on the code background (4.49:1) is an open item of its own, the same in
// the chat, not the share dialog's or the page's UI. Contrast is checked everywhere else.
const CODE = '[data-streamdown="code-block-body"]';

test("a shared chat opens without an account, and stops opening once turned off", async ({ page, browser }) => {
  await signIn(page);
  await page.goto("/library/shared");
  await expect(page.getByText("No shared links yet.")).toBeVisible();
  expect(await serious(page, "main")).toEqual([]);

  // Make a link: choose the chat, see what the link will show, pick how long it lasts.
  await page.getByRole("button", { name: "New link" }).click();
  const picker = page.getByRole("dialog", { name: "Choose a chat to share" });
  await picker.getByLabel("Find a chat by its words").fill("Orchard");
  await picker.getByRole("button", { name: /Orchard lease/ }).click();

  const dialog = page.getByRole("dialog", { name: "Share this chat by link" });
  const preview = dialog.getByRole("region", { name: "What the link shows" });
  await expect(preview.getByText("Summarise the orchard lease terms")).toBeVisible();
  await dialog.getByRole("radio", { name: "30 days" }).click();
  expect(await serious(page, '[role="dialog"]')).toEqual([]);
  const made = page.waitForRequest((request) => request.url().endsWith("/api/shares") && request.method() === "POST");
  await dialog.getByRole("button", { name: "Create link" }).click();
  expect((await made).postDataJSON()).toEqual({ chat_id: "chat-share", expires_in_days: 30 });

  const link = await dialog.getByLabel("Your link").inputValue();
  expect(link).toMatch(/\/s\/[A-Za-z0-9_-]{22}$/);
  await dialog.getByRole("button", { name: "Close" }).first().click();
  await expect(dialog).toHaveCount(0);

  const row = page.getByRole("region", { name: /Your links/ }).getByRole("listitem").filter({ hasText: "Orchard lease" });
  await expect(row).toContainText("0 views");
  await expect(row).toContainText(/Stops opening/);

  // Someone with the link and no account reads the snapshot, outside the app.
  const reader = await browser.newContext({ viewport: page.viewportSize() ?? undefined });
  const stranger = await reader.newPage();
  await stranger.goto(link);
  await expect(stranger.getByRole("heading", { level: 1, name: "Orchard lease" })).toBeVisible();
  await expect(stranger.getByText(/Shared snapshot/)).toBeVisible();
  await expect(stranger.getByRole("article", { name: "Question" })).toContainText("Summarise the orchard lease terms");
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
  await expect(stranger.getByText("Summarise the orchard lease terms")).toHaveCount(0);
  await reader.close();
});

test("a chat's menu shares the chat it is on, preview first", async ({ page }) => {
  await signIn(page);
  await page.goto("/chat/chat-share");
  // The header may show the same words as the chat's title: read the message itself.
  const asked = page.locator(".chat-message-container").getByText("Summarise the orchard lease terms", { exact: true });
  await expect(asked).toBeVisible();
  const options = page.getByRole("button", { name: "Chat options" });
  await options.click();
  await page.getByRole("menuitem", { name: "Share chat" }).click();

  // No chat to pick: the dialog opens on this one, showing what the link would show.
  const dialog = page.getByRole("dialog", { name: "Share this chat by link" });
  const preview = dialog.getByRole("region", { name: "What the link shows" });
  await expect(preview.getByRole("article", { name: "Question" })).toContainText("Summarise the orchard lease terms");
  expect(await serious(page, '[role="dialog"]')).toEqual([]);
  const made = page.waitForRequest((request) => request.url().endsWith("/api/shares") && request.method() === "POST");
  await dialog.getByRole("button", { name: "Create link" }).click();
  expect((await made).postDataJSON()).toEqual({ chat_id: "chat-share", expires_in_days: 7 });
  await expect(dialog.getByLabel("Your link")).toHaveValue(/\/s\/[A-Za-z0-9_-]{22}$/);
  await dialog.getByRole("button", { name: "Close" }).first().click();
  await expect(dialog).toHaveCount(0);
  // Closing leaves the chat as it was, and focus back on the menu's button (the item
  // that opened the dialog is gone with its menu).
  await expect(asked).toBeVisible();
  await expect(options).toBeFocused();
  // Again, with the dialog already loaded, and closed from the keyboard.
  await options.click();
  await page.getByRole("menuitem", { name: "Share chat" }).click();
  await expect(preview.getByRole("article", { name: "Question" })).toContainText("Summarise the orchard lease terms");
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(options).toBeFocused();
});

test("an answer's Share makes a link to that answer and its question only", async ({ page, browser }) => {
  await signIn(page);
  await page.goto("/chat");
  const box = page.getByLabel("Message MIZAN");
  await box.fill("What are sabr and shukr?");
  await box.press("Enter");
  await expect(page.getByRole("button", { name: "Send message" })).toBeVisible({ timeout: 20_000 });
  const chatId = new URL(page.url()).pathname.split("/").pop();
  // Read back from history, as a person returning to the chat sees it: the answer's row
  // has an id of its own, and the app knows it by the id it streamed under.
  await page.reload();
  await expect(page.getByText("Sabr and shukr are two halves of faith.")).toBeVisible();

  const opener = page.getByRole("button", { name: "Share this answer" }).last();
  await opener.click();
  const dialog = page.getByRole("dialog", { name: "Share this answer by link" });
  const preview = dialog.getByRole("region", { name: "What the link shows" });
  await expect(preview.getByText("One answer", { exact: false })).toBeVisible();
  // The answer and the question before it, nothing else of the chat.
  await expect(preview.getByRole("article", { name: "Question" })).toContainText("What are sabr and shukr?");
  await expect(preview.getByRole("article", { name: "Answer" })).toContainText("Sabr and shukr are two halves of faith.");
  await expect(preview.getByRole("article")).toHaveCount(2);
  expect(await serious(page, '[role="dialog"]', CODE)).toEqual([]);
  const made = page.waitForRequest((request) => request.url().endsWith("/api/shares") && request.method() === "POST");
  await dialog.getByRole("button", { name: "Create link" }).click();
  const sent = (await made).postDataJSON();
  expect(sent).toMatchObject({ chat_id: chatId, expires_in_days: 7 });
  expect(sent.message_id).toMatch(/^m-/);
  const link = await dialog.getByLabel("Your link").inputValue();
  await dialog.getByRole("button", { name: "Close" }).first().click();
  await expect(dialog).toHaveCount(0);
  await expect(opener).toBeFocused();

  // The stranger reads the question and the answer, nothing else of the chat.
  const reader = await browser.newContext({ viewport: page.viewportSize() ?? undefined });
  const stranger = await reader.newPage();
  await stranger.goto(link);
  await expect(stranger.getByRole("article", { name: "Question" })).toHaveText(/What are sabr and shukr\?/);
  await expect(stranger.getByRole("article", { name: "Answer" })).toContainText("Sabr and shukr are two halves of faith.");
  await expect(stranger.getByRole("article")).toHaveCount(2);
  expect(await serious(stranger, "body", CODE)).toEqual([]);
  await reader.close();

  // The chat this test made goes, so the phone's run finds the mock as the desktop's did.
  const token = await page.evaluate(() => localStorage.getItem("mizan_token"));
  const erased = await page.request.delete(`/api/chat/${chatId}`, { headers: { Authorization: `Bearer ${token}` } });
  expect(erased.ok()).toBe(true);
});
