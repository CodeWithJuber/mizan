import { readFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Finished files against the mock API (docs/files.md): a person asks for a slide deck,
// the answer carries a card naming what was made, and each of its forms downloads under
// the name the server gives, with the person's own credentials. The card comes back
// with the chat after a reload.

const TITLE = "Patience in the Quran";

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/chat");
  await expect(page).toHaveURL(/\/login/);
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  await page.goto("/chat");
  await expect(page.getByRole("heading", { name: "Assalamu alaikum" })).toBeVisible();
}

/** Serious axe findings, each with the elements it found them on. */
const serious = (violations: { id: string; impact?: string | null; nodes: { target: unknown[] }[] }[]) =>
  violations
    .filter((v) => v.impact === "critical" || v.impact === "serious")
    .map((v) => `${v.id}: ${v.nodes.map((node) => node.target.join(" ")).join(", ")}`);

test("a slide deck asked for in chat downloads as PowerPoint and as a web page", async ({ page }) => {
  await signIn(page);
  const box = page.getByLabel("Message MIZAN");
  await box.fill("Make a slide deck about patience in the Quran");
  await box.press("Enter");

  const pptx = page.getByRole("button", { name: `Download ${TITLE} as PowerPoint (.pptx)` });
  await expect(pptx).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText(/^Slide deck · \d+ B$/)).toBeVisible();

  const [deck] = await Promise.all([page.waitForEvent("download"), pptx.click()]);
  expect(deck.suggestedFilename()).toBe(`${TITLE}.pptx`);
  const bytes = await readFile(await deck.path());
  expect(bytes.subarray(0, 2).toString("latin1")).toBe("PK");

  const html = page.getByRole("button", { name: `Download ${TITLE} as Web page (.html)` });
  const [web] = await Promise.all([page.waitForEvent("download"), html.click()]);
  expect(web.suggestedFilename()).toBe(`${TITLE}.html`);
  expect(await readFile(await web.path(), "utf8")).toContain(`<h1>${TITLE}</h1>`);

  // The chat with the card in it. The "Artifact ready" toast ChatProvider shows beside it
  // is sonner's rich success colour (4.27:1, under 4.5:1): reported for Toast.tsx, not
  // checked here.
  const results = await new AxeBuilder({ page }).include("main").analyze();
  expect(serious(results.violations)).toEqual([]);

  // The saved answer names the file, so the card is there again after a reload.
  await page.reload();
  await expect(page.getByRole("button", { name: `Download ${TITLE} as PowerPoint (.pptx)` })).toBeVisible({ timeout: 20_000 });
});
