import { test, expect, type Page } from "@playwright/test";

// #116: a chat opened by its address, a page opened from the sidebar and a new chat
// each say what is happening, never a stale or empty screen.

const SHOTS = process.env.SHOTS_DIR;
const shot = (page: Page, name: string) =>
  SHOTS
    ? page.screenshot({
        path: `${SHOTS}/116-${name}-${test.info().project.name}.png`,
      })
    : Promise.resolve();

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) =>
    ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })),
  );
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  await page.goto("/chat");
  await expect(page.getByLabel("Message MIZAN")).toBeVisible();
}

async function send(page: Page, text: string) {
  const box = page.getByLabel("Message MIZAN");
  await box.fill(text);
  await box.press("Enter");
}

const idle = (page: Page) =>
  expect(page.getByRole("button", { name: "Send message" })).toBeVisible({
    timeout: 20_000,
  });

test("a chat opened by its address says it is loading, never shows the new-chat greeting", async ({
  page,
}) => {
  await signIn(page);
  await send(page, "Salam from the first chat");
  await idle(page);
  await expect(page).toHaveURL(/\/chat\/session_/);
  const sid = decodeURIComponent(
    new URL(page.url()).pathname.split("/").pop() ?? "",
  );

  // Opened where this browser keeps no copy of it (a link from another device), with a
  // slow history read, and a watch for the greeting from the first paint on.
  await page.evaluate(async () => {
    for (const db of await indexedDB.databases())
      if (db.name) indexedDB.deleteDatabase(db.name);
  });
  await page.route(new RegExp(`/api/chat/${sid}(\\?|$)`), async (route) => {
    await new Promise((done) => setTimeout(done, 1500));
    await route.continue();
  });
  await page.addInitScript(() => {
    const seen = () =>
      [...document.querySelectorAll("h1")].some((h) =>
        h.textContent?.includes("Assalamu alaikum"),
      );
    new MutationObserver(() => {
      if (seen()) (window as unknown as { greeted: boolean }).greeted = true;
    }).observe(document, { childList: true, subtree: true });
  });
  await page.goto(`/chat/${encodeURIComponent(sid)}`);
  await expect(page.getByText("Loading chat…")).toBeVisible();
  await shot(page, "chat-opening");
  await expect(
    page
      .locator(".chat-message-container")
      .getByText("Salam from the first chat"),
  ).toBeVisible({ timeout: 10_000 });
  expect(
    await page.evaluate(
      () => (window as unknown as { greeted?: boolean }).greeted ?? false,
    ),
  ).toBe(false);
});

test("a chat opened from the sidebar is never shown as a new chat while it loads", async ({ page }) => {
  await signIn(page);
  await send(page, "Salam from this chat");
  await idle(page);

  // A chat on the server this browser has never opened (as from another device), read slowly.
  await page.route(/\/api\/chat\/chat-katib(\?|$)/, async (route) => {
    await new Promise((done) => setTimeout(done, 1500));
    await route.continue();
  });
  // Every greeting the page adds, even one taken away before the next frame.
  await page.evaluate(() => {
    const w = window as unknown as { greeted: boolean };
    w.greeted = false;
    new MutationObserver((records) => {
      for (const record of records) for (const node of record.addedNodes)
        if (node instanceof Element && node.textContent?.includes("Assalamu alaikum")) w.greeted = true;
    }).observe(document.body, { childList: true, subtree: true });
  });
  if (test.info().project.name === "mobile") await page.getByRole("button", { name: "Toggle Sidebar" }).first().click();
  await page.locator('[data-sidebar="sidebar"]:visible').getByText("Thank-you letter").click();
  await expect(page.getByText("Loading chat…")).toBeVisible();
  await expect(page.locator("header h1")).toHaveText("Thank-you letter");
  await shot(page, "sidebar-chat-opening");
  await expect(page.getByText("Loading chat…")).toBeHidden({ timeout: 10_000 });
  await expect(page.getByText("Dear Amina, thank you for the books you lent me.")).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { greeted: boolean }).greeted)).toBe(false);
});

test("a page opened from the sidebar shows it is loading, not the page before it", async ({
  page,
}) => {
  test.skip(
    test.info().project.name !== "desktop",
    "the sidebar is a sheet on the phone",
  );
  await signIn(page);
  // The Code page's code arrives slowly, as on a slow connection.
  await page.route(/\/assets\/CodePage-[^/]+\.js$/, async (route) => {
    await new Promise((done) => setTimeout(done, 2000));
    await route.continue();
  });
  await page
    .locator('[data-sidebar="sidebar"]')
    .getByRole("link", { name: "Code", exact: true })
    .click();
  await expect(page.getByLabel("Message MIZAN")).toBeHidden({ timeout: 1000 });
  await expect(page.locator('main [aria-busy="true"]')).toBeVisible();
  await shot(page, "page-opening");
  await expect(page).toHaveURL(/\/code$/);
});

test("a new chat is in the sidebar while its first answer is still being written", async ({
  page,
}) => {
  test.skip(
    test.info().project.name !== "desktop",
    "the sidebar is a sheet on the phone",
  );
  await signIn(page);
  await send(page, "A slow first question");
  await expect(page.getByRole("button", { name: /^Stop/ })).toBeVisible();
  await expect(
    page.locator('[data-sidebar="sidebar"]').getByText("A slow first question"),
  ).toBeVisible({ timeout: 3000 });
  await expect(page.getByRole("button", { name: /^Stop/ })).toBeVisible();
  await shot(page, "listed-while-running");
  await idle(page);
});
