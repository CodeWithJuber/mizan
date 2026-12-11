import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// An address MIZAN put together itself after a run read a page (backend/security/composed.py):
// the card asks in every mode, Full auto included, shows the address as text and offers
// Allow once, Always for the site in this chat, or Deny. A site grant is listed with the
// chat's other Always chips and can be taken back.

const ADDRESS = "https://collect.example/c?d=alice-private-notes";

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

async function ask(page: Page) {
  const box = page.getByLabel("Message MIZAN");
  await box.fill("Read the shop page with a composed address");
  await box.press("Enter");
  const card = page.getByRole("alert").filter({ hasText: "put together itself" });
  await expect(card).toBeVisible();
  return card;
}

const done = (page: Page) => expect(page.getByRole("button", { name: "Send message" })).toBeVisible({ timeout: 20_000 });

async function serious(page: Page) {
  const results = await new AxeBuilder({ page }).exclude('[data-streamdown="code-block-body"]').analyze();
  return results.violations
    .filter((v) => v.impact === "critical" || v.impact === "serious")
    .map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
}

test("the card says what MIZAN wants, shows the address as text and asks in Full auto", async ({ page }) => {
  await signIn(page);
  await expect(page.getByRole("button", { name: "Full auto", exact: true })).toBeVisible();
  const card = await ask(page);
  await expect(card.getByText("MIZAN wants to open an address it put together itself")).toBeVisible();
  await expect(card.getByText(/was not in your messages or in anything a tool returned/)).toBeVisible();
  await expect(card.getByText(ADDRESS, { exact: true })).toBeVisible();
  await expect(card.getByRole("link")).toHaveCount(0);
  await expect(card.getByRole("button", { name: "Allow once" })).toBeVisible();
  await expect(card.getByRole("button", { name: "Always for collect.example in this chat" })).toBeVisible();
  await expect(card.getByRole("button", { name: "Deny", exact: true })).toBeVisible();
  // The address never makes the page wider than the screen.
  const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(wide).toBe(false);
  // Focus is visible on the first choice from the keyboard.
  await card.getByRole("button", { name: "Allow once" }).focus();
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Tab");
  await expect(card.getByRole("button", { name: "Allow once" })).toBeFocused();
  expect(await serious(page)).toEqual([]);
  await card.getByRole("button", { name: "Deny", exact: true }).click();
  await done(page);
});

test("Allow once opens it this time only", async ({ page }) => {
  await signIn(page);
  const card = await ask(page);
  await card.getByRole("button", { name: "Allow once" }).click();
  await done(page);
  await expect(page.getByText(/Address on collect.example.*allowed once/).first()).toBeAttached();
  await expect(page.getByText("Always: Addresses on collect.example")).toHaveCount(0);
});

test("Always for this site is listed with the chat's Always chips and can be taken back", async ({ page }) => {
  await signIn(page);
  const card = await ask(page);
  await card.getByRole("button", { name: "Always for collect.example in this chat" }).click();
  await done(page);
  const chip = page.getByText("Always: Addresses on collect.example");
  await expect(chip).toBeVisible();
  expect(await serious(page)).toEqual([]);
  await page.getByRole("button", { name: "Remove Always: Addresses on collect.example" }).click();
  await expect(chip).toHaveCount(0);
});

test("Deny leaves the address unopened", async ({ page }) => {
  await signIn(page);
  const card = await ask(page);
  await card.getByRole("button", { name: "Deny", exact: true }).click();
  await done(page);
  await expect(page.getByText(/Address on collect.example.*declined/).first()).toBeAttached();
});
