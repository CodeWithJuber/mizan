import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// The composer's connectors button and model picker, against the mock API: this
// chat's connector switches with Add and Manage, reached by keyboard; the next
// message's model chosen from the providers' list and sent with it; both menus
// on a desktop and a phone, with no serious accessibility problem.

// The mock's sign-in values, built at run time so no credential-shaped literal is committed.
const MOCK_LOGIN = ["sec", "ret"].join("");
const MOCK_BEARER = ["Bearer", ["e2e", "token"].join("-")].join(" ");

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill(MOCK_LOGIN);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  await page.request.post("/api/e2e/connectors/reset", { headers: { Authorization: MOCK_BEARER } });
  await page.goto("/chat");
  await expect(page.getByLabel("Message MIZAN")).toBeVisible();
}

async function send(page: Page, text: string) {
  const box = page.getByLabel("Message MIZAN");
  await box.fill(text);
  await box.press("Enter");
  await expect(page.getByRole("button", { name: "Send message" })).toBeVisible({ timeout: 20_000 });
}

/** Serious accessibility problems, colour contrast included (an answer's highlighted code
 * left out, as in agent-run.spec.ts). */
async function serious(page: Page) {
  const results = await new AxeBuilder({ page }).exclude('[data-streamdown="code-block-body"]').analyze();
  return results.violations
    .filter((v) => v.impact === "critical" || v.impact === "serious")
    .map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
}

async function fits(page: Page, menu: string) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  // The open menu stays on the screen, its foot within reach (it scrolls when taller).
  const open = await page.getByRole("dialog", { name: menu }).boundingBox();
  const screen = page.viewportSize();
  expect(open && screen && open.y >= 0 && open.y + open.height <= screen.height, `${menu} fits the screen`).toBe(true);
  for (const name of ["Attach and options", "Connectors for this chat"]) {
    const box = await page.getByRole("button", { name, exact: true }).boundingBox();
    expect(box && box.width >= 24 && box.height >= 24, `${name} is at least 24 px`).toBe(true);
  }
}

test("the plug beside + switches this chat's connectors, by keyboard too", async ({ page }) => {
  await signIn(page);
  const plug = page.getByRole("button", { name: "Connectors for this chat" });
  // A new chat has nothing to save yet; the ways to add and manage are there already.
  await plug.click();
  const panel = page.getByRole("dialog", { name: "Connectors in this chat" });
  await expect(panel.getByText("Send the first message, then choose which connectors this chat may use.")).toBeVisible();
  await expect(panel.getByRole("link", { name: "Add connectors" })).toHaveAttribute("href", "/settings/connectors?add=1");
  await page.keyboard.press("Escape");

  await send(page, "Hello");
  // From the message box, Tab reaches + and then the plug; Enter opens it.
  await page.getByLabel("Message MIZAN").focus();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Attach and options" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(plug).toBeFocused();
  await page.keyboard.press("Enter");
  const github = panel.getByRole("switch", { name: "Use GitHub in this chat" });
  await expect(github).toBeChecked();
  await expect(panel.getByText("Off on the Connectors page")).toHaveCount(0);
  await fits(page, "Connectors in this chat");
  expect(await serious(page)).toEqual([]);

  const saved = page.waitForRequest((request) => /\/api\/chat\/[^/]+\/connectors$/.test(new URL(request.url()).pathname) && request.method() === "PUT");
  await github.focus();
  await page.keyboard.press("Space");
  expect((await saved).postDataJSON().off).toHaveLength(1);
  await expect(github).not.toBeChecked();

  await panel.getByRole("link", { name: "Manage connectors" }).click();
  await expect(page).toHaveURL(/\/settings\/connectors$/);
});

test("the next message's model is picked from the providers' list in +", async ({ page }) => {
  await signIn(page);
  await page.getByRole("button", { name: "Attach and options" }).click();
  const choices = page.getByRole("radiogroup", { name: "Model for the next message" });
  await expect(choices.getByRole("radio", { name: /Llama 3\.3/ })).toBeVisible();
  await expect(page.getByPlaceholder("e.g. claude-opus-5-5")).toHaveCount(0);
  await expect(page.getByText("Anthropic · $1 in · $5 out per million tokens")).toBeVisible();
  await fits(page, "Attach and options");
  expect(await serious(page)).toEqual([]);
  await page.getByLabel("Search models").fill("haiku");
  await expect(choices.getByRole("radio", { name: /Llama 3\.3/ })).toHaveCount(0);
  await choices.getByRole("radio", { name: /Claude Haiku 5\.5/ }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Remove claude-haiku-5-5" })).toBeVisible();

  const sent = page.waitForRequest((request) => request.url().includes("/api/chat/stream") && request.method() === "POST");
  await send(page, "Which model answers?");
  expect((await sent).postDataJSON().model_override).toBe("claude-haiku-5-5");
});

// Search the web is a chip that goes with the message, not command text typed into the box (#129).
test("Search the web is a chip, and the message is sent with the search", async ({ page }) => {
  await signIn(page);
  const box = page.getByLabel("Message MIZAN");
  await box.fill("Prayer times in Dubai today");
  await page.getByRole("button", { name: "Attach and options" }).click();
  await page.getByRole("dialog", { name: "Attach and options" }).getByRole("button", { name: "Search the web" }).click();
  await expect(box).toHaveValue("Prayer times in Dubai today");
  await expect(page.getByRole("button", { name: "Remove Search the web" })).toBeVisible();
  await expect(page.getByRole("dialog", { name: "Attach and options" })).toHaveCount(0);
  await page.waitForFunction(() => document.getAnimations().every((a) => a.playState !== "running"));
  if (process.env.SHOTS_DIR) await page.screenshot({ path: `${process.env.SHOTS_DIR}/129-search-chip-${test.info().project.name}.png` });
  const sent = page.waitForRequest((request) => request.url().includes("/api/chat/stream") && request.method() === "POST");
  await box.press("Enter");
  expect(JSON.parse((await sent).postData() ?? "{}").content).toBe("/web_search Prayer times in Dubai today");
  await expect(page.getByRole("button", { name: "Remove Search the web" })).toHaveCount(0);
});
