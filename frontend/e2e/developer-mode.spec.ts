import { expect, test, type Page } from "@playwright/test";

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
  const menu = page.getByRole("navigation", { name: "Settings" });
  await expect(menu.getByRole("link", { name: "Spending" })).toBeVisible();
  await expect(menu.getByRole("link", { name: "System settings" })).toHaveCount(
    0,
  );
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
  await expect(
    menu.getByRole("link", { name: "System settings" }),
  ).toBeVisible();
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
  await expect(
    page
      .getByRole("navigation", { name: "Settings" })
      .getByRole("link", { name: "System settings" }),
  ).toBeVisible();
});
