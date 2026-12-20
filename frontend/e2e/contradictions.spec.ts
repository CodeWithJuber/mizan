import { expect, test, type Page } from "@playwright/test";

// Places where the app said two things that cannot both be true (#125), on a desktop and a phone.

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/chat");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill(["sec", "ret"].join(""));
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
}

const shot = async (page: Page, name: string) => {
  if (!process.env.SHOTS_DIR) return;
  await page.waitForFunction(() => document.getAnimations().every((animation) => animation.playState !== "running"));
  await page.screenshot({ path: `${process.env.SHOTS_DIR}/125-${name}-${test.info().project.name}.png`, fullPage: true });
};

test("the security checklist names where MIZAN runs, as the card above it does", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/developer/accounts");
  await expect(page.getByText("This device", { exact: true })).toBeVisible();
  await expect(page.getByText("Running on this device")).toBeVisible();
  await expect(page.getByText("Running on localhost", { exact: true })).toHaveCount(0);
  await shot(page, "security");
});

test("the default model says when it is used", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/developer/providers");
  await expect(page.getByText(/Used when the agent, project or chat names no model of its own/)).toBeVisible();
  await shot(page, "providers");
});

test("a learning choice states its default, never that it is off", async ({ page }) => {
  await signIn(page);
  await page.goto("/library/memory");
  await expect(page.getByText(/^On by default\./)).toBeVisible();
  await expect(page.getByText(/Off unless you turn it on/)).toHaveCount(0);
  await shot(page, "consent");
});
