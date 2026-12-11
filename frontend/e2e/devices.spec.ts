import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Settings → Devices against the mock API: a pairing code is made, a browser's site is
// removed, a device is removed. Desktop and phone (the Playwright projects).

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  const token = await page.evaluate(() => localStorage.getItem("mizan_token"));
  await page.request.post("/api/e2e/devices/reset", { headers: { Authorization: `Bearer ${token}` } });
}

test("a code pairs a browser, and the page has no serious accessibility problem", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/devices");
  const list = page.getByRole("region", { name: /Your devices/ });
  await expect(list.getByText("Firefox on my laptop")).toBeVisible();
  await expect(list.getByText("Connected now")).toBeVisible();
  await expect(list.getByText("Browser · Firefox")).toBeVisible();
  await expect(list.getByText("Computer · Linux")).toBeVisible();

  const scan = await new AxeBuilder({ page }).include("main").analyze();
  expect(scan.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);

  const browser = page.getByRole("region", { name: "Connect your browser" });
  await expect(browser.getByText("Chrome Web Store: coming soon")).toBeVisible();
  const asked = page.waitForRequest((request) => request.url().endsWith("/api/devices/pair") && request.method() === "POST");
  await browser.getByRole("button", { name: "Make a code for my browser" }).click();
  expect((await asked).postDataJSON()).toEqual({ kind: "browser" });
  await expect(browser.getByTestId("pairing-code")).toHaveText(/^7K3M 9QXR 2V8T 4WJH 6N5P BCDE 0\d$/);
  await expect(browser.getByText(/It works once, for 10 more minutes/)).toBeVisible();
  await expect(browser.getByText(/^https?:\/\/localhost:\d+$/)).toBeVisible();

  // The computer's code links the helper's own page.
  const computer = page.getByRole("region", { name: "Connect your computer" });
  await expect(computer.getByRole("link", { name: "How to install the helper" })).toHaveAttribute("href", /docs\/my-computer\.md$/);
  await computer.getByRole("button", { name: "Make a code for my computer" }).click();
  await expect(computer.getByTestId("pairing-code")).toBeVisible();

  const after = await new AxeBuilder({ page }).include("main").analyze();
  expect(after.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);
});

test("a site and a device can be removed", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/devices");
  const list = page.getByRole("region", { name: /Your devices/ });
  const sites = list.getByRole("list", { name: "Sites allowed in Firefox on my laptop" });
  await expect(sites.getByText("shop.example.org")).toBeVisible();
  const forgotten = page.waitForRequest((request) => request.url().includes("/sites?host=shop.example.org") && request.method() === "DELETE");
  await sites.getByRole("button", { name: "Remove shop.example.org" }).click();
  await forgotten;
  await expect(sites.getByText("shop.example.org")).toHaveCount(0);
  await expect(sites.getByText("example.com")).toBeVisible();

  const row = list.getByRole("listitem").filter({ hasText: "My desktop" });
  await row.getByRole("button", { name: "Remove" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Remove" }).click();
  await expect(list.getByText("My desktop")).toHaveCount(0);
  await expect(list.getByRole("heading", { name: "Your devices (1)" })).toBeVisible();
});
