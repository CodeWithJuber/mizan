import { expect, test, type Page } from "@playwright/test";

// Small fixes from the UI audit's polish bundle (#131), on a desktop and a phone.

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/chat");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill(["sec", "ret"].join(""));
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
}

const phone = () => test.info().project.name === "mobile";
const shot = async (page: Page, name: string) => {
  if (!process.env.SHOTS_DIR) return;
  await page.waitForFunction(() => document.getAnimations().every((animation) => animation.playState !== "running"));
  await page.screenshot({ path: `${process.env.SHOTS_DIR}/131-${name}-${test.info().project.name}.png` });
};

test("the chat search has a clear button, and the account menu reads its role as a word", async ({ page }) => {
  await signIn(page);
  await page.goto("/chat");
  if (phone()) await page.getByRole("button", { name: "Toggle Sidebar" }).first().click();
  const search = page.getByRole("textbox", { name: "Search chats" }).last();
  await search.fill("orchard");
  await shot(page, "search");
  await page.getByRole("button", { name: "Clear search" }).last().click();
  await expect(search).toHaveValue("");
  await search.fill("orchard");
  await search.press("Escape");
  await expect(search).toHaveValue("");

  await page.getByRole("button", { name: /Account and theme|tester/ }).last().click();
  const label = page.getByRole("menu").getByText("tester", { exact: false }).first();
  expect((await label.textContent())?.replace(/\s+/g, " ").trim()).toBe("tester · administrator");
});

test("a watcher around a prayer waits for a city before it can be saved", async ({ page }) => {
  await signIn(page);
  await page.goto("/automations/watchers");
  await expect(page.getByRole("button", { name: "Save watcher" })).toBeDisabled();
  await expect(page.getByText("Set your city above first: a watcher around a prayer needs its times.")).toBeVisible();
  await shot(page, "watcher-city");
});

test("an agent's counts read with a space between number and word", async ({ page }) => {
  await signIn(page);
  await page.goto("/agents");
  const tasks = page.getByTitle("Tasks it has done").first();
  await expect(tasks).toBeVisible();
  await shot(page, "agent-counts");
  expect((await tasks.textContent())?.trim()).toMatch(/^\d+ Tasks$/);
});
