import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Deep research against the mock API (intent/2026-11-30-deep-research-team, FR-008, FR-015):
// the option sends the ordinary chat stream with research: true. Unconfirmed, the server
// refuses before any answer and says where to confirm; confirmed, each angle is one
// "Research <objective>" step of the run, and the answer's sources row lists what the
// angles cited, which angle failed, which did not run and why.

const QUESTION = "Compare heat pumps and gas boilers for a cold climate";
const RAN = [
  { objective: "Running costs of heat pumps and gas boilers", status: "done" },
  { objective: "Heat pump efficiency below minus 15 °C", status: "failed" },
  { objective: "Carbon emissions of each over 15 years", status: "done" },
];
const NOT_RUN = "Installation rules for heat pumps in old houses";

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

async function send(page: Page, text: string) {
  const box = page.getByLabel("Message MIZAN");
  await box.fill(text);
  await box.press("Enter");
}

/** Turns the Deep research option on in "+", ticking its cost confirmation when asked. */
async function deepResearch(page: Page, confirm: boolean) {
  await page.getByRole("button", { name: "Attach and options" }).click();
  await page.getByRole("switch", { name: "Deep research" }).click();
  if (confirm) await page.getByRole("checkbox", { name: /I confirm this request/ }).check();
  await page.keyboard.press("Escape");
}

/** Serious axe findings, each with the elements it found them on. */
const serious = (violations: { id: string; impact?: string | null; nodes: { target: unknown[] }[] }[]) =>
  violations
    .filter((v) => v.impact === "critical" || v.impact === "serious")
    .map((v) => `${v.id}: ${v.nodes.map((node) => node.target.join(" ")).join(", ")}`);

const streamPost = (page: Page) =>
  page.waitForRequest((request) => request.url().includes("/api/chat/stream") && request.method() === "POST");

test("deep research without the cost confirmed is refused, and the refusal says where to confirm it", async ({ page }) => {
  await signIn(page);
  await send(page, "How do heat pumps work?");
  await expect(page.getByRole("button", { name: "Send message" })).toBeVisible({ timeout: 20_000 });

  await deepResearch(page, false);
  // The message box does not send it: its chip and its Send button name the next step.
  await expect(page.getByText("Deep research · confirm cost in +")).toBeVisible();
  await page.getByLabel("Message MIZAN").fill(QUESTION);
  await expect(page.getByRole("button", { name: "Send message" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Send message" })).toHaveAttribute("title", /Confirm the deep research cost/);

  // A send that does not pass the box (here "Ask again") reaches the server, which refuses it
  // with a 409 before the stream starts; its words, which name the next step, are shown as they are.
  const sent = streamPost(page);
  await page.getByRole("button", { name: "Ask again" }).click();
  const request = await sent;
  const body = request.postDataJSON();
  expect(body.research).toBe(true);
  expect(body.research_confirmed).toBe(false);
  expect((await request.response())?.status()).toBe(409);
  const refusal = page.getByRole("alert").filter({ hasText: "turn on the confirmation in the Deep research option" });
  await expect(refusal).toHaveText(
    "Deep research needs its cost confirmed: turn on the confirmation in the Deep research option, then send again.",
  );
  await expect(page.getByText("Confirmation required")).toBeVisible();
  await expect(page.getByText("Not started — no model execution was started for this message.")).toBeVisible();
  await expect(page.getByRole("region", { name: "How MIZAN worked" })).toHaveCount(1); // only the first answer ran

  // The first answer's code block scrolls sideways on a phone and cannot take focus
  // (streamdown's code-block body): an older finding outside this change, left out here.
  const scan = await new AxeBuilder({ page }).disableRules(["color-contrast"])
    .exclude('[data-streamdown="code-block-body"]').analyze();
  expect(serious(scan.violations)).toEqual([]);
});

test("confirmed deep research shows a step per angle, the answer and its research sources", async ({ page }) => {
  await signIn(page);
  await deepResearch(page, true);
  await expect(page.getByRole("button", { name: "Remove Deep research", exact: true })).toBeVisible(); // the chip

  const sent = streamPost(page);
  await send(page, QUESTION);
  const body = (await sent).postDataJSON();
  expect(body.research).toBe(true);
  expect(body.research_confirmed).toBe(true);
  expect(body.content).toBe(QUESTION);

  // While it works: one step per angle, working until its report comes back.
  // The steps are open while the run works: no click needed to follow it.
  const live = page.getByRole("region", { name: "MIZAN is working" });
  for (const angle of RAN) {
    await expect(live.getByRole("listitem").filter({ hasText: `Researching: ${angle.objective}` })).toBeVisible();
  }
  await expect(live.getByLabel("running").first()).toBeVisible();

  // The answer names the angle that failed and the one that did not run.
  await expect(page.getByRole("button", { name: "Send message" })).toBeVisible({ timeout: 20_000 });
  const answer = page.locator(".prose").last();
  await expect(answer).toContainText("did not finish");
  await expect(answer).toContainText(NOT_RUN);

  // Afterwards the run folds; unfolded, each angle's step is done or failed.
  const worked = page.getByRole("region", { name: "How MIZAN worked" }).last();
  await worked.getByRole("button", { name: /^Done/ }).click();
  for (const angle of RAN) {
    const step = worked.getByRole("listitem").filter({ hasText: `Researching: ${angle.objective}` });
    await expect(step.getByLabel(angle.status)).toBeVisible();
  }
  await expect(worked.getByText(`Researching: ${NOT_RUN}`)).toHaveCount(0);

  // The research sources row, folded to one line, then unfolded.
  await page.getByRole("button", { name: /research: 4 angles \(1 failed, 1 not run\), 3 sources/ }).click();
  const sources = page.locator("section").filter({ has: page.getByRole("heading", { name: /^Deep research: / }) });
  await expect(sources.getByRole("link", { name: "Heat pump running costs" }))
    .toHaveAttribute("href", "https://energy.example.org/heat-pump-running-costs");
  await expect(sources.getByRole("link", { name: "Gas boiler running costs" })).toBeVisible();
  await expect(sources.getByRole("link", { name: "https://climate.example.org/lifetime-emissions-heating" })).toBeVisible();
  await expect(sources.getByText(`Did not finish: ${RAN[1].objective}`)).toBeVisible();
  await expect(sources.getByText(`Did not run: ${NOT_RUN}`)).toBeVisible();
  await expect(sources.getByText(/reached its cost cap/)).toBeVisible();
  await expect(sources.getByText("DEEP_RESEARCH_MAX_COST_USD")).toBeVisible();
  await expect(sources.getByText(/1 link a report cited was dropped/)).toBeVisible();

  const scan = await new AxeBuilder({ page }).disableRules(["color-contrast"]).analyze();
  expect(serious(scan.violations)).toEqual([]);
});
