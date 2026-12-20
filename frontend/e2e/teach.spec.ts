import { expect, test, type Page } from "@playwright/test";

// Teach MIZAN (#113): an administrator whose page failed to load was told
// "Teaching is for administrators". Each failure now says what failed.

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
}

const VIEW = { enabled: true, models: { qasd: ["converse", "quran"] }, languages: {}, batches: [] };
const shot = (name: string) => `${process.env.SHOTS_DIR}/113-${name}-${process.env.SHOTS_TAG}-${test.info().project.name}.png`;

test("a server error on Teach MIZAN is named as one, and Try again loads the page", async ({ page }) => {
  let fail = true;
  await page.route("**/api/tadbir/talim", (route) =>
    fail
      ? route.fulfill({ status: 500, json: { detail: "Internal Server Error" } })
      : route.fulfill({ json: VIEW }),
  );
  await signIn(page);
  await page.goto("/settings/developer/teach");
  const alert = page.getByRole("alert").filter({ hasText: "Teach MIZAN" });
  await expect(alert).toContainText("The server could not load Teach MIZAN (500");
  await expect(page.getByText("Teaching is for administrators")).toHaveCount(0);
  if (process.env.SHOTS_DIR) await page.screenshot({ path: shot("server-error") });

  fail = false;
  await alert.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Batches (0)")).toBeVisible();
});

test("a refused role on Teach MIZAN says so", async ({ page }) => {
  await page.route("**/api/tadbir/talim", (route) =>
    route.fulfill({ status: 403, json: { detail: "Administrator role required" } }),
  );
  await signIn(page);
  await page.goto("/settings/developer/teach");
  await expect(page.getByRole("alert").filter({ hasText: "administrators" })).toContainText("this account is not one");
});
