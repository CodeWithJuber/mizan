import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// A phone that locks or changes network loses the answer's stream while the run goes on
// on the server and saves its answer (R20 PR A, item 5). The mock server cuts the stream
// after the first words of a message saying "drop the line" and saves the full answer a
// second later; the page must say the connection was lost and MIZAN is still working,
// and show the saved answer as soon as the person is back, without sending anything again.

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

test("a lost connection says MIZAN is still working, and the saved answer appears on return", async ({ page }) => {
  await signIn(page);
  let posts = 0;
  page.on("request", (request) => {
    if (request.url().includes("/api/chat/stream") && request.method() === "POST") posts++;
  });
  const box = page.getByLabel("Message MIZAN");
  await box.fill("Please answer, then drop the line");
  await box.press("Enter");

  await expect(page.getByText("Connection lost.", { exact: true })).toBeVisible();
  await expect(page.getByText("MIZAN is still working; the answer appears here when it is saved.")).toBeVisible();
  const serious = (await new AxeBuilder({ page }).analyze()).violations
    .filter((v) => v.impact === "critical" || v.impact === "serious");
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);

  // The run finishes on the server while this page is away (its next own check is 5 s off).
  const sessionId = decodeURIComponent(new URL(page.url()).pathname.split("/").pop() ?? "");
  await expect.poll(async () => {
    const response = await page.evaluate(async (sid) => {
      const reply = await fetch(`/api/chat/${encodeURIComponent(sid)}/run-state`, {
        headers: { Authorization: `Bearer ${localStorage.getItem("mizan_token")}` },
      });
      return reply.json() as Promise<{ state: string }>;
    }, sessionId);
    return response.state;
  }).toBe("terminal");

  // The person comes back to the page: it checks at once, well before its next own check.
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await expect(page.getByText("The answer went on after the connection dropped, and it was saved in full.")).toBeVisible({ timeout: 2500 });
  await expect(page.getByText("Connection lost.", { exact: true })).toHaveCount(0);
  await expect(page.getByText("MIZAN is still working; the answer appears here when it is saved.")).toHaveCount(0);
  // Sending is free again, and nothing was sent twice.
  await box.fill("Thank you");
  await expect(page.getByRole("button", { name: "Send message" })).toBeEnabled();
  expect(posts).toBe(1);
});

// The account footer says what a lost live connection means, and never "Reconnecting" for a
// connection that is fine (#121).
test("the footer says what waits while live updates reconnect, and Connected once they are back", async ({ page }) => {
  let drop = true;
  await page.routeWebSocket(/\/ws\//, (ws) => {
    if (drop) ws.close();
    else ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 }));
  });
  await page.goto("/chat");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
  await page.goto("/chat");
  if (test.info().project.name === "mobile") await page.getByRole("button", { name: "Toggle Sidebar" }).first().click();

  const footer = page.getByRole("button", { name: /Account and theme|tester/ }).last();
  await expect(footer).toContainText("Reconnecting…");
  await expect(footer).toContainText("Chats still work. Task output, queue updates and voice notes wait until it is back.");
  await expect(footer.locator("[title]")).toHaveAttribute("title", /Chats still work/);
  // Opening the account menu says it in full, on a phone too, where there is no hover.
  await footer.click();
  await expect(page.getByRole("menu").getByText(/Live updates dropped\. Chats still work\./)).toBeVisible();
  await page.waitForFunction(() => document.getAnimations().every((a) => a.playState !== "running"));
  if (process.env.SHOTS_DIR) await page.screenshot({ path: `${process.env.SHOTS_DIR}/121-reconnecting-${test.info().project.name}.png` });
  await page.keyboard.press("Escape");

  drop = false;
  await expect(footer).toContainText("Connected", { timeout: 10_000 });
  await expect(footer).not.toContainText("Chats still work");
});
