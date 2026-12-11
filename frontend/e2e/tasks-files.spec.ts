import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Long tasks with a result (docs/tasks-and-files.md), against the mock API:
// - Tasks is the sidebar's fifth place, and its tab row leads to the automations pages
//   and back in one click;
// - the Tasks home groups the person's runs (needs you, working, done), each opening its
//   chat, and its task box starts a chat with the task, sent once;
// - Library → Files lists what agents made and the documents saved, previews a web page
//   in a sandboxed frame, downloads it and opens the chat it came from;
// - a PDF attached in the chat goes with the message and its chip comes back with the
//   chat; a Word file under another name is refused in plain words, before anything runs;
// - any answer, not only a Deep research one, is saved as a document.

async function signIn(page: Page): Promise<string> {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  const token = (await page.evaluate(() => localStorage.getItem("mizan_token"))) ?? "";
  // Each test starts from the mock's own Writing document ("Field notes").
  await page.request.post("/api/e2e/writing/reset", { headers: { Authorization: `Bearer ${token}` } });
  return token;
}

/** Serious axe findings, each with the elements it found them on. */
const serious = (violations: { id: string; impact?: string | null; nodes: { target: unknown[] }[] }[]) =>
  violations
    .filter((v) => v.impact === "critical" || v.impact === "serious")
    .map((v) => `${v.id}: ${v.nodes.map((node) => node.target.join(" ")).join(", ")}`);

const streamPost = (page: Page) =>
  page.waitForRequest((request) => request.url().includes("/api/chat/stream") && request.method() === "POST");

/** Desktop and phone, and the repeats of `--repeat-each`, share one mock server: words of
 * one run name their project and repeat. */
const mine = (words: string) => {
  const { project, repeatEachIndex } = test.info();
  return `${words} (${project.name}${repeatEachIndex ? ` ${repeatEachIndex}` : ""})`;
};

async function attach(page: Page, file: { name: string; mimeType: string; buffer: Buffer }) {
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Attach and options" }).click();
  await page.getByRole("button", { name: "Attach images, documents or audio" }).click();
  await (await chooser).setFiles(file);
}

/** Opens the phone's sidebar drawer; on a desktop the sidebar is always there. */
async function openSidebar(page: Page) {
  if (test.info().project.name !== "desktop") await page.getByRole("button", { name: "Toggle Sidebar" }).first().click();
}

/** The sidebar's Tasks place, lit (desktop: on a phone the drawer closes once a place is picked). */
async function expectTasksLit(page: Page) {
  if (test.info().project.name !== "desktop") return;
  await expect(page.locator('[data-sidebar="menu-button"]', { hasText: /^Tasks$/ })).toHaveAttribute("data-active", "");
}

test("Tasks is a place in the sidebar: one click from the chat, Watchers one more, and back", async ({ page }) => {
  await signIn(page);
  await page.goto("/chat");
  await openSidebar(page);
  await page.getByRole("link", { name: "Tasks", exact: true }).click();
  await expect(page).toHaveURL(/\/tasks$/);
  await expect(page.getByRole("heading", { level: 1, name: "Tasks", exact: true })).toBeVisible();
  await expectTasksLit(page);

  // One row of tabs the automations pages share; the mock signs in an administrator, so
  // their pages are in it too, none of them called Tasks.
  const tabs = page.getByRole("navigation", { name: "Tasks pages" });
  await expect(tabs.getByRole("link")).toHaveText(["Tasks", "Watchers", "Calendar", "Schedules", "Background jobs", "Queue"]);
  await expect(tabs.getByRole("link", { name: "Tasks", exact: true })).toHaveAttribute("aria-current", "page");
  // Each tab a target of at least 24 px; the row wraps rather than scrolls, and the page
  // never scrolls sideways.
  for (const box of await tabs.getByRole("link").evaluateAll((links) => links.map((link) => link.getBoundingClientRect()))) {
    expect(box.height).toBeGreaterThanOrEqual(24);
    expect(box.width).toBeGreaterThanOrEqual(24);
  }
  expect(await tabs.evaluate((row) => row.scrollWidth <= row.clientWidth)).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  // The tabs are reached from the keyboard, with a visible ring.
  await tabs.getByRole("link", { name: "Watchers" }).focus();
  await page.keyboard.press("Tab");
  await page.keyboard.press("Shift+Tab");
  await expect(tabs.getByRole("link", { name: "Watchers" })).toBeFocused();
  expect(
    await tabs.getByRole("link", { name: "Watchers" }).evaluate((link) => getComputedStyle(link).boxShadow),
  ).not.toBe("none");
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    // Tabs and links ease their colours (transition-colors): scan once the switch has
    // settled, or axe reads a colour half way between the two schemes.
    // (The transitions start at the next frame, so wait for it before waiting on them.)
    await page.evaluate(async () => {
      await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
      await Promise.all(document.getAnimations().map((animation) => animation.finished.catch(() => null)));
    });
    const scan = await new AxeBuilder({ page }).analyze();
    expect(serious(scan.violations), scheme).toEqual([]);
  }
  await page.emulateMedia({ colorScheme: "light" });

  await tabs.getByRole("link", { name: "Watchers" }).click();
  await expect(page).toHaveURL(/\/automations\/watchers$/);
  await expect(tabs.getByRole("link", { name: "Watchers" })).toHaveAttribute("aria-current", "page");
  await expectTasksLit(page);
  const scan = await new AxeBuilder({ page }).include("header").analyze();
  expect(serious(scan.violations)).toEqual([]);

  await tabs.getByRole("link", { name: "Tasks", exact: true }).click();
  await expect(page).toHaveURL(/\/tasks$/);
  await expect(page.getByLabel("What should MIZAN do?")).toBeVisible();
});

test("the Tasks home groups runs by what they need and opens their chats", async ({ page }) => {
  await signIn(page);
  await page.goto("/chat");
  await openSidebar(page);
  await page.getByRole("link", { name: "Tasks", exact: true }).click();
  await expect(page).toHaveURL(/\/tasks$/);
  await expect(page.getByRole("heading", { name: "Tasks", exact: true })).toBeVisible();
  await expectTasksLit(page);

  const needsYou = page.getByRole("region", { name: /^Needs you/ });
  await expect(needsYou.getByRole("link")).toHaveCount(1);
  await expect(needsYou.getByRole("link", { name: /Deploy the landing page/ })).toHaveAttribute("href", "/chat/chat-r1");
  // A run waiting on its sub-agent and a quiet one are still working; the sub-agent is
  // part of its caller's run, and a run that ended is not live.
  const working = page.getByRole("region", { name: /^Working/ });
  await expect(working.getByRole("link")).toHaveCount(2);
  await expect(working).toContainText("Request r2");
  await expect(working).toContainText("Request r4");
  const done = page.getByRole("region", { name: /^Done/ });
  await expect(done.getByRole("link", { name: /Fix the login test/ })).toContainText("Finished");
  await expect(done.getByRole("link", { name: /Invoices/ })).toHaveAttribute("href", "/chat/chat-cut");

  const scan = await new AxeBuilder({ page }).analyze();
  expect(serious(scan.violations)).toEqual([]);

  await done.getByRole("link", { name: /Invoices/ }).click();
  await expect(page).toHaveURL(/\/chat\/chat-cut$/);
  await expect(page.getByRole("main").getByText("Check the three invoices")).toBeVisible();
});

test("the task box starts a chat with the task, sent once", async ({ page }) => {
  await signIn(page);
  await page.goto("/tasks");
  await expect(page.getByRole("button", { name: "Start" })).toBeDisabled();
  let streams = 0;
  page.on("request", (request) => {
    if (request.url().includes("/api/chat/stream") && request.method() === "POST") streams += 1;
  });
  const task = mine("Plan a week of meals");
  await page.getByLabel("What should MIZAN do?").fill(task);
  await page.getByRole("button", { name: "Start" }).click();
  await expect(page).toHaveURL(/\/chat\/[^/?]+$/);
  // The chat's heading takes the task as its title; the thread holds it once, as one message.
  await expect(page.getByRole("main").locator(".chat-message-container").getByText(task, { exact: true })).toHaveCount(1);
  await expect(page.getByRole("button", { name: "Send message" })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("main").locator(".chat-message-container").getByText(task, { exact: true })).toHaveCount(1);
  expect(streams).toBe(1);

  // The chat is listed as done, and opens again from the Tasks home.
  const chat = page.url();
  await page.goto("/tasks");
  const row = page.getByRole("region", { name: /^Done/ }).getByRole("link", { name: new RegExp(task.replace(/[()]/g, "\\$&")) });
  await expect(row).toBeVisible();
  await row.click();
  await expect(page).toHaveURL(chat);
});

test("the Tasks home with nothing to show names the next step", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/chat/sessions/list**", (route) => route.fulfill({ json: { sessions: [], next_offset: null } }));
  await page.route("**/api/standup", (route) => route.fulfill({ json: { now: 0, live: [], counts: {}, recent: [] } }));
  await page.goto("/tasks");
  await expect(page.getByText("No tasks yet. Describe one above and press Start.")).toBeVisible();
  await expect(page.getByLabel("What should MIZAN do?")).toBeVisible();
  const scan = await new AxeBuilder({ page }).analyze();
  expect(serious(scan.violations)).toEqual([]);
});

test("Files previews a web page in a sandboxed frame, downloads it and opens its chat", async ({ page }) => {
  const token = await signIn(page);
  const title = mine("Hello page");
  const made = await page.request.post("/api/artifacts/", {
    headers: { Authorization: `Bearer ${token}` },
    data: { session_id: "chat-cut", title, kind: "html", content: "<h1>Hello from the files page</h1>" },
  });
  expect(made.ok()).toBe(true);

  await page.goto("/library/files");
  const list = page.getByRole("list", { name: "Your files" });
  await expect(list.getByRole("button", { name: /Field notes/ })).toContainText("Saved document");
  await list.getByRole("button", { name: new RegExp(title.replace(/[()]/g, "\\$&")) }).click();
  const preview = page.getByRole("region", { name: title });
  await expect(preview).toContainText("Web page");
  const frame = preview.locator("iframe");
  await expect(frame).toHaveAttribute("title", title);
  // An opaque origin: the page's scripts cannot reach MIZAN's session.
  expect(await frame.getAttribute("sandbox")).not.toContain("allow-same-origin");
  await expect(preview.frameLocator("iframe").getByRole("heading", { name: "Hello from the files page" })).toBeVisible();

  const scan = await new AxeBuilder({ page }).analyze();
  expect(serious(scan.violations)).toEqual([]);

  const download = page.waitForEvent("download");
  await preview.getByRole("button", { name: "Download" }).click();
  expect((await download).suggestedFilename()).toBe(`${title.replace(/[^a-zA-Z0-9_.-]/g, "_")}.html`);

  await preview.getByRole("link", { name: "Open the chat it came from" }).click();
  await expect(page).toHaveURL(/\/chat\/chat-cut$/);
  await expect(page.getByRole("main").getByText("Check the three invoices")).toBeVisible();
});

test("a PDF goes with the message and its chip comes back with the chat", async ({ page }) => {
  await signIn(page);
  await page.goto("/chat");
  const pdf = Buffer.from("%PDF-1.4\n% notes from the meeting\n");
  await attach(page, { name: "notes.pdf", mimeType: "application/pdf", buffer: pdf });
  await expect(page.getByRole("button", { name: "Remove notes.pdf" })).toBeVisible();

  const sent = streamPost(page);
  const box = page.getByLabel("Message MIZAN");
  await box.fill(mine("Summarise the attached notes"));
  await box.press("Enter");
  const body = (await sent).postDataJSON();
  expect(body.documents).toEqual([{ name: "notes.pdf", data: pdf.toString("base64") }]);
  await expect(page.getByRole("button", { name: "Send message" })).toBeVisible({ timeout: 20_000 });
  const chips = page.getByRole("main").getByRole("list", { name: "Attached documents" });
  await expect(chips.getByRole("listitem")).toHaveCount(1);
  await expect(chips.getByRole("listitem")).toContainText("notes.pdf");

  // The message keeps only the document's id, name and kind: the chip comes back with them.
  await page.reload();
  await expect(chips.getByRole("listitem")).toHaveCount(1);
  await expect(chips.getByRole("listitem")).toContainText("notes.pdf");
  await expect(chips.getByRole("listitem")).toContainText("PDF");
});

test("a Word file under another name is refused in plain words before anything runs", async ({ page }) => {
  await signIn(page);
  await page.goto("/chat");
  // A .docx is a ZIP: its bytes say so whatever the name.
  await attach(page, { name: "report.txt", mimeType: "text/plain", buffer: Buffer.from("PK\u0003\u0004word/document.xml") });
  const sent = streamPost(page);
  const box = page.getByLabel("Message MIZAN");
  await box.fill(mine("What does the report say"));
  await box.press("Enter");
  expect((await (await sent).response())?.status()).toBe(415);
  await expect(page.getByRole("alert").filter({ hasText: "report.txt is a Word file" })).toHaveText(
    "report.txt is a Word file, and MIZAN cannot read those yet. Save it as PDF, or paste its text into the message.",
  );
  await expect(page.getByText("Not started — no model execution was started for this message.")).toBeVisible();
});

test("a Word file chosen by its name is refused in the composer", async ({ page }) => {
  await signIn(page);
  await page.goto("/chat");
  await attach(page, {
    name: "plan.docx",
    mimeType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    buffer: Buffer.from("PK\u0003\u0004"),
  });
  await expect(page.getByText("MIZAN cannot read plan.docx yet")).toBeVisible();
  await expect(page.getByRole("button", { name: "Remove plan.docx" })).toHaveCount(0);
});

test("any answer is saved as a document", async ({ page }) => {
  await signIn(page);
  await page.goto("/chat");
  const question = mine("Tell me about sabr");
  const box = page.getByLabel("Message MIZAN");
  await box.fill(question);
  await box.press("Enter");
  await expect(page.getByRole("button", { name: "Send message" })).toBeVisible({ timeout: 20_000 });

  await page.getByRole("button", { name: "Save as document" }).click();
  await expect(page.getByText("Saved as a document")).toBeVisible();
  await page.getByRole("button", { name: "Open" }).click();
  await expect(page).toHaveURL(/\/library\/writing\/w+\d+$/);
  await expect(page.getByLabel("Title")).toHaveValue(question);
});
