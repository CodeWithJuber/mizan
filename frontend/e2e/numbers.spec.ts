import { expect, test, type Page } from "@playwright/test";

// Numbers people can trust (#120): Oversight names a run's agent, never its id; the
// Spending chart's axis labels are each different; one model call reads "1 call".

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
    path: `${process.env.SHOTS_DIR}/120-${name}-${test.info().project.name}.png`,
    fullPage: true,
  });
};

test("Oversight names the agent of each run, not its id", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/oversight");
  const run = page.getByRole("button", { name: /Fix the login test/ });
  await expect(run).toContainText("Coder · 7 steps");
  await expect(page.getByText(/7f3e9c1a/)).toHaveCount(0);
  await shot(page, "oversight");
});

test("the Spending chart's axis labels differ and one call reads 1 call", async ({
  page,
}) => {
  const today = new Date().toISOString().slice(0, 10);
  const day = (back: number) =>
    new Date(Date.now() - back * 86_400_000).toISOString().slice(0, 10);
  await page.route("**/api/iqtisad", (route) =>
    route.fulfill({
      json: {
        day: today,
        month: today.slice(0, 7),
        spent_usd: { day: 0.0175, month: 0.0285 },
        limits_usd: { day: null, month: null },
        own_limits_usd: { day: null, month: null },
        remaining_usd: { day: null, month: null },
        renews_at: {
          day: `${today}T23:59:00+04:00`,
          month: `${today}T23:59:00+04:00`,
        },
        history: [
          { day: day(1), cost_usd: 0.011, calls: 3 },
          { day: today, cost_usd: 0.0175, calls: 1 },
        ],
        by_model: [
          {
            model: "openrouter/free",
            cost_usd: 0.0175,
            calls: 1,
            estimated_calls: 0,
          },
        ],
        unpriced: "refuse",
      },
    }),
  );
  await signIn(page);
  await page.goto("/settings/spending");
  await expect(page.getByText("1 call", { exact: true })).toBeVisible();
  const tickLabels = page.getByRole("img", { name: /Model spend per day/ }).locator("text").filter({ hasText: "$" });
  await expect(tickLabels.first()).toBeVisible();
  const ticks = await tickLabels.allTextContents();
  expect(ticks.length).toBeGreaterThan(2);
  expect(new Set(ticks).size).toBe(ticks.length);
  await shot(page, "spending");
});
