import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// The calendar against the mock API (docs/calendar.md): a week (desktop) or an agenda
// (phone) with each day's Hijri date, the prayer holds for the person's place and their
// events; to-dos beside it. The browser is in Karachi, so the mock's UTC times read
// as Karachi's.

test.use({ timezoneId: "Asia/Karachi" });

async function signIn(page: Page, { place = true } = {}) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  // Desktop and phone share one mock server: each test starts from its own state.
  const token = await page.evaluate(() => localStorage.getItem("mizan_token"));
  await page.request.post("/api/e2e/calendar/reset", { headers: { Authorization: `Bearer ${token}` }, data: { place } });
}

test("a week and an agenda show Hijri dates, prayer holds and events", async ({ page }, info) => {
  await signIn(page);
  await page.goto("/automations/calendar");
  const week = page.getByRole("button", { name: "Week", exact: true });
  const agendaButton = page.getByRole("button", { name: "Agenda", exact: true });
  // The desktop opens on the week, the phone on the agenda.
  await expect(info.project.name === "mobile" ? agendaButton : week).toHaveAttribute("aria-pressed", "true");

  if (info.project.name === "mobile") {
    await expect(page.getByRole("button", { name: /^Team call\s*,\s*10:00 – 11:00\s*,\s*Family$/ })).toBeVisible();
    await expect(page.getByText(/Jumada al-Akhirah 1448 AH/).first()).toBeVisible();
    await week.click();
  }

  // Each day: its Hijri date under the Gregorian one, and Muraqabah's quiet windows.
  await expect(page.getByText("7 Jumada al-Akhirah", { exact: true })).toBeVisible();
  await expect(page.getByText(/^Fajr/).first()).toBeVisible();
  await expect(page.getByText(/prayer times for Karachi/)).toBeVisible();
  await expect(page.getByText(/Hijri dates: Umm al-Qura/)).toBeVisible();

  // Two overlapping events sit side by side, at Karachi's 10:00.
  const call = page.getByRole("button", { name: /^Team call\s*,\s*Tue \d+ Dec,\s*10:00 – 11:00\s*,\s*Family$/ });
  const dentist = page.getByRole("button", { name: /^Dentist\s*,\s*Tue \d+ Dec,\s*10:30 – 11:30\s*,\s*Family$/ });
  await call.scrollIntoViewIfNeeded();
  const [a, b] = [await call.boundingBox(), await dentist.boundingBox()];
  expect(a && b && a.x < b.x && Math.abs(a.width - b.width) < 2).toBe(true);
  await expect(page.getByRole("button", { name: /^School holiday\s*,\s*Wed \d+ Dec, All day, .*Family$/ })).toBeVisible();

  const scan = await new AxeBuilder({ page }).include("main").analyze();
  expect(scan.violations.filter((v) => v.impact === "critical" || v.impact === "serious").map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([]);

  // A feed's event is read-only; MIZAN's own can be deleted.
  await call.click();
  const detail = page.getByRole("region", { name: "The event" });
  await expect(detail.getByText("Agenda: the school run rota.")).toBeVisible();
  await expect(detail.getByText("ICS feed, read-only", { exact: false })).toBeVisible();
  await expect(detail.getByRole("button", { name: "Delete" })).toHaveCount(0);
  await page.getByRole("button", { name: /^Visit grandparents/ }).click();
  await expect(detail.getByRole("button", { name: "Delete" })).toBeVisible();

  // The keyboard moves the week.
  const title = page.locator("#calendar-title");
  const before = await title.textContent();
  await page.getByRole("button", { name: "Next week" }).focus();
  await page.keyboard.press("Enter");
  await expect(title).not.toHaveText(before ?? "");
});

test("a to-do is added with a reminder, ticked done and gone from the open list", async ({ page }) => {
  await signIn(page);
  await page.goto("/automations/calendar");
  const todos = page.getByRole("region", { name: "To-dos" });
  await expect(todos.getByText("Pay the electricity bill")).toBeVisible();

  await todos.getByLabel("New to-do").fill("Renew passport");
  await todos.getByLabel("Due date").fill("2027-01-15");
  await todos.getByLabel(/Remind me/).check();
  const sent = page.waitForRequest((request) => request.url().endsWith("/api/todos") && request.method() === "POST");
  await todos.getByRole("button", { name: "Add" }).click();
  expect((await sent).postDataJSON()).toEqual({ title: "Renew passport", due: "2027-01-15", remind: true, tz: "Asia/Karachi" });
  await expect(todos.getByText("Renew passport")).toBeVisible();
  await expect(todos.getByText("Due Fri 15 Jan")).toBeVisible();

  // A done to-do leaves the open list as soon as the server answers, so wait for that
  // answer, not for the box to show a tick on a row that is already gone.
  const done = page.waitForResponse((response) => response.url().endsWith("/api/todos/t2") && response.request().method() === "PATCH");
  const box = todos.getByRole("checkbox", { name: "Renew passport" });
  await expect(box).not.toBeChecked();
  await box.click();
  const answer = await done;
  expect(answer.ok()).toBe(true);
  expect(answer.request().postDataJSON()).toEqual({ done: true });
  await expect(todos.getByText("Renew passport")).toHaveCount(0);
});

test("with no place set, no prayer times are shown and the page says where to set it", async ({ page }) => {
  await signIn(page, { place: false });
  await page.goto("/automations/calendar");
  await expect(page.getByText(/Prayer times are not shown/)).toBeVisible();
  await expect(page.getByText(/^Fajr/)).toHaveCount(0);
  await page.getByRole("link", { name: "Set your place" }).click();
  await expect(page).toHaveURL(/\/automations\/watchers/);
});
