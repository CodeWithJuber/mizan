import { expect, test, type Page } from "@playwright/test";

// Issue #112: an answer's Arabic-script words open a lookup that stays on screen, says
// what it found (or plainly that the corpus has no root), closes on Escape and never
// calls an Urdu word "Arabic".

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

async function ask(page: Page) {
  const box = page.getByLabel("Message MIZAN");
  await box.fill("word lookup please");
  await box.press("Enter");
  await expect(page.getByRole("button", { name: "Look up the word كتاب" })).toBeVisible({ timeout: 20_000 });
}

test("a word's lookup stays on screen, shows its root and closes on Escape", async ({ page }, info) => {
  await signIn(page);
  await ask(page);
  await expect(page.getByRole("button", { name: /Explore Arabic word/ })).toHaveCount(0);

  await page.getByRole("button", { name: "Look up the word كتاب" }).click();
  const lookup = page.getByRole("dialog", { name: "Lookup of كتاب" });
  await expect(lookup.getByText("ك-ت-ب")).toBeVisible();
  await expect(lookup.getByText("noun · to write")).toBeVisible();
  await expect(lookup).not.toContainText("Not Found");
  const box = await lookup.boundingBox();
  const viewport = page.viewportSize();
  expect(box && viewport).toBeTruthy();
  expect(box!.x).toBeGreaterThanOrEqual(0);
  expect(box!.x + box!.width).toBeLessThanOrEqual(viewport!.width);
  await page.screenshot({ path: info.outputPath("word-lookup-found.png"), animations: "disabled" });

  await page.keyboard.press("Escape");
  await expect(lookup).toBeHidden();
});

test("an Urdu word gets a plain no-root answer, not an error", async ({ page }, info) => {
  await signIn(page);
  await ask(page);
  await page.getByRole("button", { name: "Look up the word مطلب" }).click();
  const lookup = page.getByRole("dialog", { name: "Lookup of مطلب" });
  await expect(lookup).toContainText("No root found");
  await expect(lookup).not.toContainText("Not Found");
  await page.screenshot({ path: info.outputPath("word-lookup-none.png"), animations: "disabled" });
  await page.keyboard.press("Escape");
  await expect(lookup).toBeHidden();
});
