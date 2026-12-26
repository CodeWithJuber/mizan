import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { settled } from "./settled";

// The account screens (docs/accounts.md) against the mock API, on desktop and phone:
// sign-up by mode with the eight recovery codes, getting back in by code or by mail,
// the links from mail, the Account page, deleting an account, and the setup wizard
// for administrators only. Every password and code is made at run time.

interface Seeded {
  confirm: string;
  reset: string;
  used: string;
  invite: string;
  codes: string[];
}

const SHARED = ["sec", "ret"].join("");
const strong = (n = 1) => ["olive", "river", "lantern", String(n)].join("-");

async function reset(page: Page, options: Record<string, unknown> = {}): Promise<Seeded> {
  const response = await page.request.post("/api/e2e/accounts/reset", { data: options });
  return (await response.json()) as Seeded;
}

async function mockSocket(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
}

async function signIn(page: Page, username: string, password = SHARED) {
  await mockSocket(page);
  await page.goto("/login");
  // A token the mock has since forgotten would carry this visit past the sign-in page.
  await page.evaluate(() => localStorage.removeItem("mizan_token"));
  await page.goto("/login");
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).not.toHaveURL(/\/login/);
}

async function noSeriousViolations(page: Page, include?: string) {
  const builder = new AxeBuilder({ page });
  await settled(page);
  const scan = await (include ? builder.include(include) : builder).analyze();
  const serious = scan.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}

const token = (page: Page) => page.evaluate(() => localStorage.getItem("mizan_token"));

test("sign-up shows the rule as you type, then the eight codes once, and lands a new person in the chat", async ({ page }) => {
  await reset(page, { mode: "open", email: true });
  await mockSocket(page);
  await page.goto("/login");
  await page.getByRole("button", { name: "Create an account" }).click();
  await expect(page.getByRole("heading", { name: "Create your MIZAN account" })).toBeVisible();
  // Plain words, not the Arabic name of the ledger.
  await expect(page.getByText(/Daftar/)).toHaveCount(0);

  await page.getByLabel("Username").fill("bilal");
  const rules = page.getByRole("list", { name: "Password rules" });
  await page.getByLabel("Password", { exact: true }).fill("bilal12");
  await expect(rules.getByRole("listitem").filter({ hasText: "At least 10 characters" })).toContainText("not yet");
  await expect(rules.getByRole("listitem").filter({ hasText: "Not your username" })).toContainText("not yet");
  await page.getByLabel("Password", { exact: true }).fill(strong());
  await expect(rules.getByRole("listitem").filter({ hasText: "At least 10 characters" })).toContainText("done");
  await expect(rules.getByRole("listitem").filter({ hasText: "Not your username" })).toContainText("done");
  await expect(rules.getByRole("listitem").filter({ hasText: "Not a common password" })).toContainText("checked when you save");
  await page.getByLabel("Confirm password").fill(strong());
  await expect(page.getByLabel("Email (optional)")).toBeVisible();
  await page.getByLabel("Email (optional)").fill("bilal@example.com");
  await page.getByLabel("I am 16 or older").check();
  await noSeriousViolations(page);
  await page.getByRole("button", { name: "Create account" }).click();

  await expect(page.getByRole("heading", { name: "Save your recovery codes" })).toBeVisible();
  await expect(page.getByRole("list", { name: "Recovery codes" }).getByRole("listitem")).toHaveCount(8);
  await expect(page.getByText(/sent a link to confirm your address/)).toBeVisible();
  // Not signed in until the codes are saved: leaving now keeps nothing half-done.
  expect(await token(page)).toBeNull();
  const go = page.getByRole("button", { name: "Continue" });
  await expect(go).toBeDisabled();
  await page.getByRole("button", { name: "Copy codes" }).click();
  await expect(page.getByText(/Copied|Copy did not work/)).toBeVisible();
  await noSeriousViolations(page);
  await page.getByLabel("I saved them").check();
  await expect(go).toBeEnabled();
  await go.click();
  // A person who is not an administrator never sees the setup wizard.
  await expect(page).toHaveURL(/\/chat/);
  await expect(page).not.toHaveURL(/\/welcome/);
  expect(await token(page)).not.toBeNull();
});

test("sign-up follows the server's mode: an invite field, or a plain sentence when closed", async ({ page }) => {
  const { invite } = await reset(page, { mode: "invite", email: false });
  await mockSocket(page);
  await page.goto("/login");
  await page.getByRole("button", { name: "Create an account" }).click();
  await expect(page.getByLabel("Email (optional)")).toHaveCount(0);
  await page.getByLabel("Username").fill("yusuf");
  await page.getByLabel("Password", { exact: true }).fill(strong(2));
  await page.getByLabel("Confirm password").fill(strong(2));
  await page.getByLabel("I am 16 or older").check();
  await page.getByLabel("Invite code").fill("not-a-real-invite");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("alert")).toHaveText("Sign-up needs a valid invite code, and each code works once.");
  await page.getByLabel("Invite code").fill(invite);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Save your recovery codes" })).toBeVisible();

  await reset(page, { mode: "closed" });
  await page.goto("/login");
  await expect(page.getByText("Sign-up is closed on this server. Ask an administrator for an account.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Create an account" })).toHaveCount(0);
});

test("a forgotten password comes back with a recovery code; a wrong code says nothing about the name", async ({ page }) => {
  const { codes } = await reset(page, { email: false });
  await mockSocket(page);
  await page.goto("/login");
  await page.getByRole("button", { name: "Forgot password?" }).click();
  await expect(page.getByRole("heading", { name: "Get back into your account" })).toBeVisible();
  // No mail on this server: codes only, no email choice.
  await expect(page.getByRole("tab", { name: "Email me a link" })).toHaveCount(0);
  await page.getByLabel("Username").fill("nobody-here");
  await page.getByLabel("Recovery code").fill("abc123-def456");
  await page.getByLabel("New password", { exact: true }).fill(strong(3));
  await page.getByLabel("Confirm new password").fill(strong(3));
  await page.getByRole("button", { name: "Choose new password" }).click();
  await expect(page.getByRole("alert")).toHaveText("That did not work. Check the name and the code, or ask for a new one.");
  await noSeriousViolations(page);

  await page.getByLabel("Username").fill("amina");
  await page.getByLabel("Recovery code").fill(codes[0]);
  await page.getByRole("button", { name: "Choose new password" }).click();
  await expect(page.getByRole("status")).toContainText("Sign in with your new password");
  await page.getByLabel("Username").fill("amina");
  await page.getByLabel("Password", { exact: true }).fill(strong(3));
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/chat/);
});

test("by email, the answer is the same for every address", async ({ page }) => {
  await reset(page, { email: true });
  await mockSocket(page);
  await page.goto("/login");
  await page.getByRole("button", { name: "Forgot password?" }).click();
  await page.getByRole("tab", { name: "Email me a link" }).click();
  await page.getByLabel("Email address").fill("someone@example.com");
  await page.getByRole("button", { name: "Send link" }).click();
  const answer = page.getByRole("status");
  await expect(answer).toHaveText("If that address is confirmed on an account, a link is on its way. It works for 30 minutes.");
  await noSeriousViolations(page);
});

test("a confirm link confirms once, leaves no code in the address bar, and a used one says how to ask again", async ({ page }) => {
  const { confirm, used } = await reset(page);
  await mockSocket(page);
  await page.goto(`/login?confirm=1#k=${confirm}`);
  await expect(page.getByText("Your address is confirmed.")).toBeVisible();
  expect(page.url()).not.toContain(confirm);
  expect(new URL(page.url()).searchParams.has("k")).toBe(false);
  expect(new URL(page.url()).hash).toBe("");
  await noSeriousViolations(page);

  await page.goto(`/login?confirm=1&k=${used}`);
  await expect(page.getByRole("alert")).toHaveText("That link has expired or was already used.");
  await expect(page.getByText(/add your address again under Settings → Account/)).toBeVisible();
  expect(new URL(page.url()).searchParams.has("k")).toBe(false);
});

test("a reset link sets a new password; an expired one offers a new link", async ({ page }) => {
  const seeded = await reset(page);
  await mockSocket(page);
  await page.goto(`/login?reset=1#k=${seeded.reset}`);
  await expect(page.getByRole("heading", { name: "Choose a new password" })).toBeVisible();
  expect(new URL(page.url()).searchParams.has("k")).toBe(false);
  expect(new URL(page.url()).hash).toBe("");
  await page.getByLabel("New password", { exact: true }).fill("short");
  await page.getByLabel("Confirm new password").fill("short");
  await page.getByRole("button", { name: "Save new password" }).click();
  await expect(page.getByRole("alert")).toHaveText("Your password needs at least 10 characters.");
  await page.getByLabel("New password", { exact: true }).fill(strong(4));
  await page.getByLabel("Confirm new password").fill(strong(4));
  await page.getByRole("button", { name: "Save new password" }).click();
  await expect(page.getByRole("status")).toContainText("Sign in with your new password");

  await page.goto(`/login?reset=1&k=${seeded.used}`);
  await page.getByLabel("New password", { exact: true }).fill(strong(5));
  await page.getByLabel("Confirm new password").fill(strong(5));
  await page.getByRole("button", { name: "Save new password" }).click();
  await expect(page.getByRole("alert")).toHaveText("That link has expired or was already used.");
  await page.getByRole("button", { name: "Ask for a new link" }).click();
  await expect(page.getByLabel("Email address")).toBeVisible();
});

test("the Account page changes the password, makes new codes and handles the address", async ({ page }) => {
  await reset(page, { email: true });
  await signIn(page, "amina");
  await page.goto("/settings/account");
  await expect(page.getByRole("heading", { name: "Account", exact: true })).toBeVisible();
  await expect(page.getByText("Signed in as amina")).toBeVisible();
  await noSeriousViolations(page, "main");

  const before = await token(page);
  await page.getByLabel("Current password").fill(SHARED);
  await page.getByLabel("New password", { exact: true }).fill(strong(6));
  await page.getByLabel("Confirm new password").fill(strong(6));
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText("Password changed. Your other sessions were signed out; this one goes on.")).toBeVisible();
  const after = await token(page);
  expect(after).not.toBeNull();
  expect(after).not.toBe(before);

  await page.getByRole("button", { name: "Make a new set" }).click();
  const dialog = page.getByRole("dialog", { name: "New recovery codes" });
  await dialog.getByLabel("Your password").fill("wrong-password-here");
  await dialog.getByRole("button", { name: "Make new codes" }).click();
  await expect(dialog.getByRole("alert")).toHaveText("That is not your current password.");
  await dialog.getByLabel("Your password").fill(strong(6));
  await dialog.getByRole("button", { name: "Make new codes" }).click();
  await expect(dialog.getByRole("list", { name: "Recovery codes" }).getByRole("listitem")).toHaveCount(8);
  await expect(dialog.getByText("Your old codes stopped working.")).toBeVisible();
  await noSeriousViolations(page, "[role=dialog]");
  await expect(dialog.getByRole("button", { name: "Done" })).toBeDisabled();
  await dialog.getByLabel("I saved them").check();
  await dialog.getByRole("button", { name: "Done" }).click();
  await expect(dialog).toHaveCount(0);

  await page.getByLabel("Email address").fill("amina@example.com");
  await page.getByRole("button", { name: "Add address" }).click();
  await expect(page.getByText(/Waiting for confirmation/)).toBeVisible();
  await page.getByRole("button", { name: "Remove address" }).click();
  await expect(page.getByText(/Address removed/)).toBeVisible();
});

test("the Account page offers no email when the server cannot send mail", async ({ page }) => {
  await reset(page, { email: false });
  await signIn(page, "amina");
  await page.goto("/settings/account");
  await expect(page.getByText("Signed in as amina")).toBeVisible();
  await expect(page.getByLabel("Email address")).toHaveCount(0);
});

test("sign out everywhere ends this session too", async ({ page }) => {
  await reset(page);
  await signIn(page, "amina");
  await page.goto("/settings/account");
  await page.getByRole("button", { name: "Sign out everywhere" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Sign out everywhere" }).click();
  await expect(page).toHaveURL(/\/login/);
  expect(await token(page)).toBeNull();
});

test("deleting an account needs the name typed and the password, shows the server's refusal, then signs out", async ({ page }) => {
  await reset(page, { deleteAnswer: { status: 409, detail: "One of your chats or tasks is still running. Stop it or wait for it to finish, then delete your account." } });
  await signIn(page, "amina");
  await page.goto("/settings/account");
  await page.getByRole("button", { name: "Delete my account" }).click();
  const dialog = page.getByRole("dialog", { name: "Delete your account?" });
  await expect(dialog.getByText(/Every chat/)).toBeVisible();
  const confirmButton = dialog.getByRole("button", { name: "Delete my account" });
  await expect(confirmButton).toBeDisabled();
  await dialog.getByLabel("Type your username to confirm").fill("Amina");
  await dialog.getByLabel("Your password").fill(SHARED);
  await expect(confirmButton).toBeDisabled();
  await dialog.getByLabel("Type your username to confirm").fill("amina");
  await expect(confirmButton).toBeEnabled();
  // Enabled, the button fades up from its disabled 50% (transition-all); a scan mid-fade
  // measures a contrast nobody sees once it settles.
  await expect(confirmButton).toHaveCSS("opacity", "1");
  await noSeriousViolations(page, "[role=dialog]");
  await confirmButton.click();
  await expect(dialog.getByRole("alert")).toHaveText("One of your chats or tasks is still running. Stop it or wait for it to finish, then delete your account.");

  await reset(page);
  await signIn(page, "amina");
  await page.goto("/settings/account");
  await page.getByRole("button", { name: "Delete my account" }).click();
  await dialog.getByLabel("Type your username to confirm").fill("amina");
  await dialog.getByLabel("Your password").fill(SHARED);
  await dialog.getByRole("button", { name: "Delete my account" }).click();
  await expect(page).toHaveURL(/\/login/);
  expect(await token(page)).toBeNull();
  await page.getByLabel("Username").fill("amina");
  await page.getByLabel("Password", { exact: true }).fill(SHARED);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText("Wrong username or password.");
});

test("the security console is for administrators, who can make invite codes there", async ({ page }) => {
  await reset(page, { mode: "invite" });
  await signIn(page, "amina");
  await page.goto("/settings/developer/accounts");
  await expect(page).toHaveURL(/\/settings\/account$/);

  await signOutHere(page);
  await signIn(page, "tester");
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  await page.goto("/settings/developer/accounts");
  await expect(page.getByRole("heading", { name: "Security", exact: true })).toBeVisible();
  await page.getByRole("tab", { name: "Invite codes" }).click();
  await page.getByRole("button", { name: "Make an invite code" }).click();
  await expect(page.getByLabel("New invite code")).toHaveValue(/^[0-9a-f]{32}$/);
  await expect(page.getByText(/works once, for 7 days/)).toBeVisible();
});

test("a person who is not an administrator lands in the chat, an administrator in setup", async ({ page }) => {
  await reset(page);
  await signIn(page, "amina");
  await expect(page).toHaveURL(/\/chat/);
  await signOutHere(page);
  await signIn(page, "tester");
  await expect(page).toHaveURL(/\/welcome/);
});

async function signOutHere(page: Page) {
  await page.evaluate(() => {
    localStorage.removeItem("mizan_token");
    localStorage.removeItem("mizan_setup_complete");
  });
}
