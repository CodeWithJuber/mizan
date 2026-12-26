import { expect, test, type Page } from "@playwright/test";
import { openSettingsPage, settingsPages } from "./settings-menu";

// Developer mode (#124): an administrator's Settings and the chat's + menu hold only
// what everyone uses until Developer mode is on (Settings → Appearance); a developer
// page opened by its address keeps its menu.

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) =>
    ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })),
  );
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page
    .getByLabel("Password", { exact: true })
    .fill(["sec", "ret"].join(""));
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
}

const shot = async (page: Page, name: string) => {
  if (!process.env.SHOTS_DIR) return;
  await page.waitForFunction(() =>
    document
      .getAnimations()
      .every((animation) => animation.playState !== "running"),
  );
  await page.screenshot({
    path: `${process.env.SHOTS_DIR}/124-${name}-${test.info().project.name}.png`,
    fullPage: true,
  });
};

test("developer tools stay out of the menus until Developer mode is on", async ({
  page,
}) => {
  await signIn(page);
  await page.goto("/settings/account");
  await expect(page.locator("[data-settings-page]")).toBeVisible();
  expect(await settingsPages(page)).toContain("Spending");
  expect(await settingsPages(page)).not.toContain("System settings");
  await shot(page, "settings-off");

  await page.goto("/chat");
  await page.getByRole("button", { name: "Attach and options" }).click();
  await expect(
    page.getByRole("radiogroup", { name: "Model for the next message" }),
  ).toBeVisible();
  await expect(page.getByRole("switch", { name: "Debug compare" })).toHaveCount(0);
  await page.keyboard.press("Escape");

  await page.goto("/settings/appearance");
  await page.getByRole("switch", { name: "Developer mode" }).click();
  await expect(
    page.getByRole("switch", { name: "Developer mode" }),
  ).toBeChecked();
  await expect.poll(() => settingsPages(page)).toContain("System settings");
  await shot(page, "settings-on");

  await page.goto("/chat");
  await page.getByRole("button", { name: "Attach and options" }).click();
  await expect(page.getByRole("switch", { name: "Debug compare" })).toBeVisible();
});

test("a developer page opened by its address keeps its menu", async ({
  page,
}) => {
  await signIn(page);
  await page.goto("/settings/developer/system");
  await expect(page.locator("[data-settings-page]")).toBeVisible();
  expect(await settingsPages(page)).toContain("System settings");
});

// #114: the menu is taller than the window. It scrolled the whole page instead of itself,
// so a page opened from its end sat above the fold and the pane looked blank.
for (const [link, path] of [
  ["Hooks", "hooks"],
  ["Plugins", "plugins"],
  ["Teach MIZAN", "teach"],
] as const) {
  test(`${link}, at the end of the menu, opens in view`, async ({ page }) => {
    await signIn(page);
    await page.goto("/settings/developer/system");
    await openSettingsPage(page, link);
    await expect(page).toHaveURL(new RegExp(`/settings/developer/${path}$`));
    const box = await page.locator("[data-settings-page]").boundingBox();
    expect(box!.y).toBeGreaterThanOrEqual(0);
    expect(box!.y).toBeLessThan(160);
  });
}

test("a page past the end of the menu's own scroll is shown in the menu when opened by its address", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/developer/hooks");
  if (page.viewportSize()!.width < 768) {
    // On a phone the picker itself names the open page.
    await expect(page.getByRole("combobox", { name: "Settings page" })).toHaveText(/Hooks/);
    return;
  }
  const link = page.getByRole("navigation", { name: "Settings" }).getByRole("link", { name: "Hooks", exact: true });
  await expect(link).toBeInViewport();
  const box = await page.locator("[data-settings-page]").boundingBox();
  expect(box!.y).toBeGreaterThanOrEqual(0);
});
