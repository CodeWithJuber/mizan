import { readFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Finished files against the mock API (docs/files.md): a person asks for a slide deck,
// the answer carries a card naming what was made, and each of its forms downloads under
// the name the server gives, with the person's own credentials. The card comes back
// with the chat after a reload. A picture the person asks for is shown with the answer
// and downloads as a JPEG. A Writing document downloads as Word and as PDF from
// its Export menu.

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

test("a picture asked for in chat is shown with the answer and downloads as a JPEG", async ({ page }) => {
  const picture = "Sunrise over hills";
  await signIn(page);
  const box = page.getByLabel("Message MIZAN");
  await box.fill("Draw a picture of a sunrise over the hills");
  await box.press("Enter");

  const jpg = page.getByRole("button", { name: `Download ${picture} as JPEG image (.jpg)` });
  await expect(jpg).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText(/^Image · \d+ B$/)).toBeVisible();
  const shown = page.getByRole("main").getByRole("img", { name: "Attachment 1" });
  await expect(shown).toBeVisible();
  await expect(shown).toHaveAttribute("src", /^blob:/);

  const [download] = await Promise.all([page.waitForEvent("download"), jpg.click()]);
  expect(download.suggestedFilename()).toBe(`${picture}.jpg`);
  const bytes = await readFile(await download.path());
  expect([...bytes.subarray(0, 2)]).toEqual([0xff, 0xd8]);

  const results = await new AxeBuilder({ page }).include("main").analyze();
  expect(serious(results.violations)).toEqual([]);

  // The saved answer keeps the picture and the card.
  await page.reload();
  await expect(page.getByRole("button", { name: `Download ${picture} as JPEG image (.jpg)` })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("main").getByRole("img", { name: "Attachment 1" })).toBeVisible();
});

test("a Writing document downloads as Word and as PDF from its Export menu", async ({ page }) => {
  await signIn(page);
  const token = (await page.evaluate(() => localStorage.getItem("mizan_token"))) ?? "";
  await page.request.post("/api/e2e/writing/reset", { headers: { Authorization: `Bearer ${token}` } });
  await page.goto(`/library/writing/${"w".repeat(31)}1`);
  await expect(page.getByRole("heading", { name: "Field notes", level: 1 })).toBeVisible();

  for (const [item, name, magic] of [
    ["Word (.docx)", "Field notes.docx", "PK"],
    ["PDF (.pdf)", "Field notes.pdf", "%PDF-"],
  ] as const) {
    await page.getByRole("button", { name: "Export" }).click();
    const menu = page.getByRole("menu");
    await expect(menu.getByRole("menuitem")).toHaveText([
      "Markdown (.md)",
      "Web page, cleaned (.html)",
      "Word (.docx)",
      "PDF (.pdf)",
    ]);
    const scan = await new AxeBuilder({ page }).include("[role=menu]").analyze();
    expect(serious(scan.violations)).toEqual([]);
    const downloading = page.waitForEvent("download");
    await menu.getByRole("menuitem", { name: item }).click();
    const download = await downloading;
    expect(download.suggestedFilename()).toBe(name);
    const bytes = await readFile((await download.path()) ?? "");
    expect(bytes.subarray(0, magic.length).toString("latin1")).toBe(magic);
  }
});
