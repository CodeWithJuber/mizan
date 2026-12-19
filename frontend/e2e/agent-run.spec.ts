import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// An agentic run people can follow and steer, against the mock API: the steps open
// while it works, a still "Waiting for your approval" when it asks, an approval card
// that says what, where and whether it can be undone, honest endings (Stopped by you,
// Failed) with what a stopped run had changed and Rewind, the mode always shown, a
// plan carried out by one of three choices, and messages waiting for the run.

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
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

const done = (page: Page) => expect(page.getByRole("button", { name: "Send message" })).toBeVisible({ timeout: 20_000 });

async function chooseMode(page: Page, title: RegExp) {
  await page.getByRole("button", { name: "Attach and options" }).click();
  await page.getByRole("radio", { name: title }).click();
  await page.keyboard.press("Escape");
}

/** Serious accessibility problems, colour contrast included. An answer's highlighted code
 * is left out: Shiki's github-light token colours on the code background (keyword 4.1:1)
 * are an open item of their own, not this run's UI. */
async function serious(page: Page) {
  const results = await new AxeBuilder({ page }).exclude('[data-streamdown="code-block-body"]').analyze();
  return results.violations
    .filter((v) => v.impact === "critical" || v.impact === "serious")
    .map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
}

test("the mode is always shown, the default Ask first included", async ({ page }) => {
  await signIn(page);
  await expect(page.getByRole("button", { name: "Ask first", exact: true })).toBeVisible();
  // The default has nothing to remove.
  await expect(page.getByRole("button", { name: "Remove Ask first" })).toHaveCount(0);
});

test("Full auto is for the chat it was picked in: a new chat starts in Ask first", async ({ page }) => {
  await signIn(page);
  await chooseMode(page, /^Full auto/);
  await expect(page.getByRole("button", { name: "Full auto", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "New chat" }).first().click();
  await expect(page.getByRole("button", { name: "Ask first", exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "Ask first", exact: true })).toBeVisible();
});

test("while it asks, the run waits with a still icon and the card can stop it", async ({ page }) => {
  await signIn(page);
  await send(page, "approve a file write");
  const live = page.getByRole("region", { name: "MIZAN is working" });
  await expect(live.getByRole("button", { name: /^Waiting for your approval/ })).toBeVisible();
  // Never the busy spinner while it waits for the person.
  await expect(live.locator(".animate-spin")).toHaveCount(0);
  const card = page.getByRole("alert").filter({ hasText: "Write index.html" });
  await expect(card.getByRole("button", { name: "Allow", exact: true })).toBeVisible();
  await expect(card.getByRole("button", { name: "Deny", exact: true })).toBeVisible();
  await card.getByText("Exact parameters").click();
  await expect(card.getByText('"path": "index.html"')).toBeVisible();
  expect(await serious(page)).toEqual([]);

  await card.getByRole("button", { name: "Stop the run" }).click();
  await done(page);
  await expect(page.getByRole("button", { name: /^Stopped by you/ })).toBeVisible();
  // A Stop the person confirmed is not followed by a "no run was found" box.
  await expect(page.getByText(/No run is going in this chat|No active run was found/)).toHaveCount(0);
});

test("a project change says where it acts and that Rewind can undo it; Deny is one click", async ({ page }) => {
  await signIn(page);
  await chooseMode(page, /^Ask first/);
  await send(page, "Build a todo app in React");
  const card = page.getByRole("alert").filter({ hasText: "Write src/Todo.jsx" });
  await expect(card.getByText(/In the project todo-app/)).toBeVisible();
  await expect(card.getByText(/You can undo this/)).toBeVisible();
  await expect(card.getByText("New file")).toBeVisible();
  // The run says which project it made, with a link that opens it beside this chat.
  await expect(page.getByText("Created project todo-app")).toBeVisible();
  await expect(page.getByRole("link", { name: "Open todo-app" })).toHaveAttribute("href", /\/code\/ws-[^?]+\?chat=session_/);
  expect(await serious(page)).toEqual([]);

  await card.getByRole("button", { name: "Deny", exact: true }).click();
  await done(page);
  await expect(page.getByText("Nothing was changed: the edit was declined.")).toBeVisible();
});

test("a chat whose run waits is marked in the sidebar; a phone opens its project on the Chat tab", async ({ page }, info) => {
  await signIn(page);
  await chooseMode(page, /^Ask first/);
  await send(page, "Build a todo app in React");
  await expect(page.getByRole("alert").filter({ hasText: "Write src/Todo.jsx" })).toBeVisible();
  if (info.project.name === "mobile") {
    // The project opens on its Chat tab while the run works, so the waiting card is in view.
    await page.getByRole("link", { name: "Open todo-app" }).click();
    await expect(page).toHaveURL(/\/code\/ws-/);
    await expect(page.getByRole("button", { name: "Chat", pressed: true })).toBeVisible();
    await expect(page.getByRole("alert").filter({ hasText: "Write src/Todo.jsx" })).toBeVisible();
  } else {
    // Standup (polled) says the run needs the person; the marker is words with a still icon.
    const row = page.locator('[data-sidebar="sidebar"] a[aria-current="page"][title="Build a todo app in React"]');
    await expect(row).toContainText("Needs you", { timeout: 15_000 });
    await expect(row.locator(".animate-spin")).toHaveCount(0);
  }
  await page.getByRole("button", { name: "Allow", exact: true }).click();
  await done(page);
});

test("Stop lists what the run had already changed, and Rewind is offered", async ({ page }) => {
  await signIn(page);
  await send(page, "slow change please");
  await expect(page.locator(".prose").last()).toContainText("Sabr and shukr", { timeout: 15_000 });
  // Esc stops the run, as the button does.
  await page.getByLabel("Message MIZAN").press("Escape");
  await done(page);
  await expect(page.getByText(/Stopped by you · received text kept/)).toBeVisible();
  await expect(page.getByText(/It had already changed notes\.md and run 1 command\./)).toBeVisible();
  // Never a check mark beside a run that did not finish.
  await expect(page.getByRole("button", { name: /^Done/ })).toHaveCount(0);
  expect(await serious(page)).toEqual([]);

  await page.getByRole("button", { name: "Rewind these changes" }).click();
  await expect(page.getByRole("alertdialog")).toContainText("notes.md");
});

test("a failed run ends Failed, never Done", async ({ page }) => {
  await signIn(page);
  await send(page, "fail this run");
  await done(page);
  await expect(page.getByRole("button", { name: /^Failed/ })).toBeVisible();
  await expect(page.getByRole("alert").filter({ hasText: "The model provider did not answer" })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Done/ })).toHaveCount(0);
});

test("a plan in any chat is carried out by a choice that names its mode", async ({ page }) => {
  await signIn(page);
  await chooseMode(page, /^Plan/);
  await send(page, "Plan a week of study for me");
  await done(page);
  const plan = page.getByRole("region", { name: "Approve the plan" });
  await expect(plan.getByRole("button", { name: /^Approve and auto-accept edits · Auto edits/ })).toBeVisible();
  await expect(plan.getByRole("button", { name: /^Keep planning · Plan/ })).toBeVisible();
  expect(await serious(page)).toEqual([]);

  await plan.getByRole("button", { name: /^Keep planning/ }).click();
  await expect(page.getByLabel("Message MIZAN")).toBeFocused();
  await expect(page.getByRole("button", { name: "Plan", exact: true })).toBeVisible();

  await plan.getByRole("button", { name: /^Approve and ask before each change · Ask first/ }).click();
  // Ask first: the change waits for the person.
  await expect(page.getByRole("alert").filter({ hasText: "Write src/Todo.jsx" })).toBeVisible();
  // The chip names the chosen mode (a plain label while the run works).
  await expect(page.getByText("Ask first", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Allow", exact: true }).click();
  await expect(page.getByText("Carried out the approved plan")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("region", { name: "Approve the plan" })).toHaveCount(0);
});

test("a message sent while the run works is listed, and can be taken back", async ({ page }) => {
  await signIn(page);
  await send(page, "slow answer please");
  await expect(page.locator(".prose").last()).toContainText("Sabr and shukr", { timeout: 15_000 });
  // The hint says what Enter does now, on a phone too.
  await expect(page.getByText(/Enter adds your words to the run that is working/)).toBeVisible();
  await send(page, "and add a summary");
  await expect(page.getByText("1 message waits for this run")).toBeVisible();
  await page.getByRole("button", { name: 'Remove the waiting message "and add a summary"' }).click();
  await expect(page.getByText("1 message waits for this run")).toHaveCount(0);
  await page.getByRole("button", { name: "Stop", exact: true }).click();
  await done(page);
  // The removed message was never sent.
  await expect(page.getByText("and add a summary")).toHaveCount(0);
});
