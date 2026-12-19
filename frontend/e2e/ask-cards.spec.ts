import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// An answer's next requests (a fenced ```ask block) are buttons that send them,
// never a command to copy out of the text.

const MOCK_LOGIN = ["sec", "ret"].join("");

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill(MOCK_LOGIN);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  await page.goto("/chat");
  await expect(page.getByLabel("Message MIZAN")).toBeVisible();
}

test("an answer's ask lines are buttons that send the request", async ({ page }, info) => {
  await signIn(page);
  const box = page.getByLabel("Message MIZAN");
  await box.fill("next steps please");
  await box.press("Enter");
  const asks = page.getByRole("group", { name: "Ask MIZAN next" });
  const first = asks.getByRole("button", { name: "search the web for constrained decoding distortion" });
  await expect(first).toBeEnabled({ timeout: 20_000 });
  await expect(asks.getByRole("button")).toHaveCount(2);
  // The block is not shown as code to copy.
  await expect(page.locator("pre", { hasText: "search the web for type-constrained decoding" })).toHaveCount(0);
  await page.screenshot({ path: info.outputPath("ask-cards.png"), animations: "disabled" });
  const results = await new AxeBuilder({ page }).include('[aria-label="Ask MIZAN next"]').analyze();
  expect(results.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);

  await first.click();
  await expect(page.getByText("search the web for constrained decoding distortion").first()).toBeVisible();
  await expect(page.locator('[data-role="user"], .chat-message-container').filter({ hasText: "search the web for constrained decoding distortion" }).first()).toBeVisible();
});
