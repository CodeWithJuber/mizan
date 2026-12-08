import { expect, test, type Page, type Request } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Writing (docs/writing.md) against the mock API: a document is typed in and saved with
// If-Match; a save from another tab is a conflict the person settles; an AI rewrite is a
// diff until Accept; an ayah comes from MIZAN's source and reads right to left; an earlier
// version comes back; a Deep research answer is saved as a document from the chat.

const DOC = `${"w".repeat(31)}1`; // the mock's starting document, "Field notes"
const AYAH = "قُلْ هُوَ ٱللَّهُ أَحَدٌ"; // 112:1 as the mock's Quran source gives it

async function signIn(page: Page): Promise<string> {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  // Each test starts from the mock's own document (desktop and phone share one mock server).
  const token = (await page.evaluate(() => localStorage.getItem("mizan_token"))) ?? "";
  await page.request.post("/api/e2e/writing/reset", { headers: { Authorization: `Bearer ${token}` } });
  return token;
}

const auth = (token: string) => ({ headers: { Authorization: `Bearer ${token}` } });

/** Serious axe findings, each with the elements it found them on. */
const serious = (violations: { id: string; impact?: string | null; nodes: { target: unknown[] }[] }[]) =>
  violations
    .filter((v) => v.impact === "critical" || v.impact === "serious")
    .map((v) => `${v.id}: ${v.nodes.map((node) => node.target.join(" ")).join(", ")}`);

/** The next save of the document, or the next one whose body holds `words`. */
const nextSave = (page: Page, words?: string): Promise<Request> =>
  page.waitForRequest(
    (request) =>
      request.method() === "PATCH" &&
      request.url().includes(`/api/writing/${DOC}`) &&
      (!words || (request.postData() ?? "").includes(words)),
  );

test("typing saves with If-Match; a save from another tab is settled by reload or keep yours", async ({ page }) => {
  const token = await signIn(page);
  await page.goto("/library/writing");
  const list = page.getByRole("region", { name: /Your documents/ });
  await list.getByRole("link", { name: /Field notes/ }).click();
  await expect(page).toHaveURL(new RegExp(`/library/writing/${DOC}$`));

  const editor = page.getByRole("textbox", { name: "Document text" });
  const status = page.locator("output");
  await expect(editor).toContainText("The results was good.");
  await expect(page.getByRole("heading", { name: "Field notes", level: 1 })).toBeVisible();
  await expect(status).toHaveText("Saved");

  const scan = await new AxeBuilder({ page }).include("main").analyze();
  expect(serious(scan.violations)).toEqual([]);

  // A pause after typing saves, naming the version the words were typed on.
  const opened = (await (await page.request.get(`/api/writing/${DOC}`, auth(token))).json()).updated;
  const first = nextSave(page);
  await editor.getByText("The results was good.").click();
  await page.keyboard.press("End");
  await page.keyboard.type(" Then it rained.");
  await expect(status).toHaveText("Unsaved changes");
  const saved = await first;
  expect(saved.headers()["if-match"]).toBe(opened);
  expect(saved.postDataJSON().markdown).toContain("The results was good. Then it rained.");
  await expect(status).toHaveText("Saved");

  // Another tab saves: the next save is refused, the words stay, and Keep mine saves over it.
  const theirs = (await (await page.request.post(`/api/e2e/writing/${DOC}/touch`, auth(token))).json()).updated;
  await page.keyboard.type(" Mine.");
  const conflict = page.getByRole("alert").filter({ hasText: "Edited elsewhere: reload or keep yours" });
  await expect(conflict).toBeVisible();
  await expect(editor).toContainText("Then it rained. Mine.");
  const again = nextSave(page);
  await conflict.getByRole("button", { name: "Keep mine" }).click();
  const kept = await again;
  expect(kept.headers()["if-match"]).toBe(theirs);
  expect(kept.postDataJSON().markdown).toContain("Then it rained. Mine.");
  await expect(status).toHaveText("Saved");
  await expect(conflict).toHaveCount(0);

  // An earlier version comes back, and the text it replaces is kept as one.
  await page.getByRole("button", { name: "Versions" }).click();
  const sheet = page.getByRole("dialog", { name: "Versions" });
  const oldest = sheet.getByRole("listitem").filter({ hasNotText: "rained" });
  await expect(oldest).toHaveCount(1);
  await oldest.getByRole("button", { name: /^Restore the version of / }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Restore" }).click();
  await expect(sheet).toHaveCount(0); // closed, so the restored text is in view
  await expect(editor).not.toContainText("Mine.");
  await expect(editor).toContainText("The results was good.");
  const versions = (await (await page.request.get(`/api/writing/${DOC}/versions`, auth(token))).json()).versions;
  expect(versions[0].preview).toContain("Mine.");
});

test("an AI rewrite is a diff until Accept, and an ayah is quoted from MIZAN's source right to left", async ({ page }) => {
  await signIn(page);
  await page.goto(`/library/writing/${DOC}`);
  const editor = page.getByRole("textbox", { name: "Document text" });
  await expect(editor).toContainText("The results was good.");

  // The selection, with the text around it, goes to the server; nothing changes yet.
  await editor.getByText("The results was good.").click({ clickCount: 3 });
  const asked = page.waitForRequest((request) => request.url().endsWith(`/api/writing/${DOC}/assist`));
  // The menu over the selection (the toolbar's "Ask MIZAN" menu holds the same actions).
  await page.getByRole("group", { name: "Ask MIZAN about the selection" }).getByRole("button", { name: "Rewrite" }).click();
  const body = (await asked).postDataJSON();
  expect(body).toMatchObject({ action: "rewrite", selection: "The results was good." });
  expect(body.before).toContain("Field notes");

  const card = page.getByRole("region", { name: "Suggestion" });
  await expect(card.locator("del")).toContainText("was");
  await expect(card.locator("ins")).toContainText("were");
  await expect(card.getByText("in place of the passage")).toBeVisible();
  await expect(editor).toContainText("The results was good.");

  const scan = await new AxeBuilder({ page }).include("main").analyze();
  expect(serious(scan.violations)).toEqual([]);

  const rewritten = nextSave(page, "The results were good.");
  await card.getByRole("button", { name: "Accept" }).click();
  await expect(editor).toContainText("The results were good.");
  await expect(card).toHaveCount(0);
  await rewritten;

  // An ayah: a reference MIZAN cannot read is named; 112:1 is quoted as the source gives it.
  await page.getByRole("button", { name: "Insert an ayah" }).click();
  const dialog = page.getByRole("dialog", { name: "Insert an ayah" });
  await dialog.getByLabel("Surah and ayah").fill("the one about patience");
  await dialog.getByRole("button", { name: "Insert", exact: true }).click();
  await expect(dialog.getByText(/MIZAN could not read a surah and ayah/)).toBeVisible();
  const quoted = nextSave(page, AYAH);
  await dialog.getByLabel("Surah and ayah").fill("112:1");
  await dialog.getByRole("button", { name: "Insert", exact: true }).click();
  await expect(dialog).toHaveCount(0);

  const ayah = editor.locator("blockquote p").filter({ hasText: AYAH });
  await expect(ayah).toBeVisible();
  expect(await ayah.evaluate((node) => node.matches(":dir(rtl)"))).toBe(true);
  expect(await ayah.evaluate((node) => getComputedStyle(node).fontFamily)).toContain("Amiri");
  // The editor writes the ayah back word for word.
  expect((await quoted).postDataJSON().markdown).toContain(`> ${AYAH} ﴿1﴾`);
});

test("a Deep research answer is saved as a document and opens in the editor", async ({ page }) => {
  await signIn(page);
  await page.goto("/chat");
  await expect(page.getByRole("heading", { name: "Assalamu alaikum" })).toBeVisible();
  await page.getByRole("button", { name: "Attach and options" }).click();
  await page.getByRole("switch", { name: "Deep research" }).click();
  await page.getByRole("checkbox", { name: /I confirm this request/ }).check();
  await page.keyboard.press("Escape");
  const box = page.getByLabel("Message MIZAN");
  await box.fill("Compare heat pumps and gas boilers for a cold climate");
  await box.press("Enter");
  await expect(page.getByRole("button", { name: "Send message" })).toBeVisible({ timeout: 20_000 });

  await page.getByRole("button", { name: "Save as document" }).click();
  await expect(page.getByText("Saved as a document")).toBeVisible();
  await page.getByRole("button", { name: "Open" }).click();
  await expect(page).toHaveURL(/\/library\/writing\/w+\d+$/);
  await expect(page.getByLabel("Title")).toHaveValue("Compare heat pumps and gas boilers for a cold climate");
  const editor = page.getByRole("textbox", { name: "Document text" });
  await expect(editor).toContainText("a heat pump costs less to run than a gas boiler");
  await expect(editor.getByRole("heading", { name: "Sources" })).toBeVisible();
  await expect(editor.getByRole("link", { name: "Heat pump running costs" })).toHaveAttribute("href", "https://energy.example.org/heat-pump-running-costs");
  await expect(page.getByRole("link", { name: "a chat answer" })).toHaveAttribute("href", /^\/chat\//);
});
