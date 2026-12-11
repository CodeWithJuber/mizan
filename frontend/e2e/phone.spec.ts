import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Settings → Phone against the mock API (docs/phone.md): a name, a phone linked by a
// texted code, contacts, and every text and call with its cost; and a text asked in a
// chat that names the number, the words and the cost, sent only once allowed.

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  // Each test starts from the mock's own phone (desktop and phone share one mock server).
  const token = await page.evaluate(() => localStorage.getItem("mizan_token"));
  await page.request.post("/api/e2e/phone/reset", { headers: { Authorization: `Bearer ${token}` } });
}

async function noSeriousViolations(page: Page, scope: string) {
  const scan = await new AxeBuilder({ page }).include(scope).analyze();
  expect(scan.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);
}

test("a phone is linked by a texted code, and every text and call is listed with its cost", async ({ page }) => {
  await signIn(page);
  // Reached from the settings menu, on a phone too (the menu scrolls sideways there).
  await page.goto("/settings/account");
  await page.getByRole("navigation", { name: "Settings" }).getByRole("link", { name: "Phone", exact: true }).click();
  await expect(page).toHaveURL(/\/settings\/phone$/);
  await expect(page.getByRole("heading", { name: "Phone", exact: true })).toBeVisible();
  await expect(page.getByText(/A text costs \$0\.0083 a part/)).toBeVisible();
  await noSeriousViolations(page, "main");

  // The name every text is signed with.
  const named = page.getByRole("region", { name: "Your name" });
  await expect(named.getByText(/Texts and calls wait until you save it/)).toBeVisible();
  await named.getByLabel("Name on your texts and calls").fill("Alice Khan");
  await named.getByRole("button", { name: "Save name" }).click();
  await expect(named.getByText(/“- Alice Khan, sent with MIZAN\. Reply STOP to opt out\.”/)).toBeVisible();
  await expect(named.getByText(/wait until you save it/)).toHaveCount(0);

  // Linking: the code is typed by the person; a wrong one says so.
  const link = page.getByRole("region", { name: "Your phone" });
  await link.getByLabel("Your phone number").fill("+44 7700 900999");
  await link.getByRole("button", { name: "Text me a code" }).click();
  await expect(link.getByText(/A code was texted to \+44 ••• ••• 999/)).toBeVisible();
  const box = link.getByLabel("6-digit code");
  await box.fill("0".repeat(6));
  await link.getByRole("button", { name: "Link this phone" }).click();
  await expect(link.getByRole("alert")).toHaveText("That code is not right: check the text and try again");
  await box.fill(String(100_000 + Math.floor(Math.random() * 800_000)));
  await link.getByRole("button", { name: "Link this phone" }).click();
  await expect(link.getByText("+44 7700 900999")).toBeVisible();
  await expect(link.getByText(/never starts a text, a call or any other action by itself/)).toBeVisible();

  // The code's text is listed with its cost, never the code.
  const texts = page.getByRole("region", { name: /^Texts/ });
  const codeRow = texts.getByRole("listitem").filter({ hasText: "Link code" });
  await expect(codeRow).toContainText("The code itself is not kept.");
  await expect(codeRow).toContainText("$0.0083");
  await expect(texts.getByRole("listitem").filter({ hasText: "Home by eight" })).toContainText("Delivered");

  // Calls: what an ended one cost, the most held while one rings, and what was said.
  const calls = page.getByRole("region", { name: /^Calls/ });
  const ringing = calls.getByRole("listitem").filter({ hasText: "Ringing" });
  await expect(ringing).toContainText("Up to $0.07 held while the call runs");
  const ended = calls.getByRole("listitem").filter({ hasText: "Ended" });
  await expect(ended).toContainText("$0.028 for 1 min 15 s");
  await ended.getByRole("button", { name: "Show what was said" }).click();
  await expect(ended.getByText("“Yes, we are open”, heard with 91% confidence")).toBeVisible();
  await expect(ended.getByText(/The call was not recorded/)).toBeVisible();
  await noSeriousViolations(page, "main");

  // Contacts: added by the person, removed by the person.
  const contacts = page.getByRole("region", { name: /^Contacts/ });
  await contacts.getByLabel("Contact name").fill("Bilal");
  await contacts.getByLabel("Their number").fill("+44 7700 900456");
  await contacts.getByRole("button", { name: "Add contact" }).click();
  await expect(contacts.getByRole("listitem").filter({ hasText: "Bilal" })).toContainText("+44 7700 900456");
  await contacts.getByLabel("Contact name").fill("Imran");
  await contacts.getByLabel("Their number").fill("12345"); // no + and country code: the server refuses it
  await contacts.getByRole("button", { name: "Add contact" }).click();
  await expect(contacts.getByRole("alert")).toHaveText("That is not a phone number: write it with + and the country code");
  await contacts.getByRole("button", { name: "Remove Mum" }).click();
  await expect(contacts.getByRole("listitem").filter({ hasText: "Mum" })).toHaveCount(0);

  // Unlinking asks first, then the number form is back.
  await link.getByRole("button", { name: "Unlink phone" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Unlink phone" }).click();
  await expect(link.getByRole("button", { name: "Text me a code" })).toBeVisible();
});

test("a text asked in a chat shows the number, the words and the cost, and is sent only once allowed", async ({ page }) => {
  await signIn(page);
  await page.goto("/chat");
  const message = page.getByLabel("Message MIZAN");
  await message.fill("text my mum I am on my way home");
  await message.press("Enter");

  const card = page.getByRole("alert").filter({ hasText: "Text Mum" });
  const rows = card.getByRole("group", { name: "What would be sent" });
  await expect(rows).toContainText("+44 7700 900123 (Mum)");
  await expect(rows).toContainText("On my way home");
  await expect(rows).toContainText("sent with MIZAN. Reply STOP to opt out.");
  await expect(rows).toContainText("1 part · $0.0083");
  // Asked every time: no Always for a text, and the card says why.
  await expect(card.getByRole("button", { name: "Always in this chat" })).toHaveCount(0);
  await expect(card).toContainText("MIZAN asks for this every time, in every mode");
  await noSeriousViolations(page, '[role="alert"]');
  await card.getByRole("button", { name: "Allow", exact: true }).click();
  await expect(page.getByText("Sent to Mum (+44 7700 900123).")).toBeVisible({ timeout: 20_000 });

  await page.goto("/settings/phone");
  const sent = page.getByRole("region", { name: /^Texts/ }).getByRole("listitem").filter({ hasText: "On my way home" });
  await expect(sent).toContainText("Mum · +44 7700 900123");
  await expect(sent).toContainText("Queued");
  await expect(sent).toContainText("$0.0083");
});
