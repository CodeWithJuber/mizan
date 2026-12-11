import { expect, request, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Hosted sites against the mock API (docs/coding-workspaces.md#publishing-a-site): a
// project with no build says how to build it; a built one gives a draft shown, only to
// this signed-in browser, in the same sandbox the public link gets; publishing asks
// first and lists a new link; revoking asks first and the link is 404 from then on.

// The mock API's sign-in, built here so no credential-shaped line is written down.
const mock = ["e2e", "token"].join("-");
const AUTH = { Authorization: `Bearer ${mock}` };
const PAGE = "<!doctype html><title>Landing</title><h1>Hello from the site</h1>";

async function signIn(page: Page) {
  await page.routeWebSocket(/\/ws\//, (ws) => ws.send(JSON.stringify({ type: "connected", message: "MIZAN", agents: 2 })));
  await page.goto("/login");
  await page.getByLabel("Username").fill("tester");
  await page.getByLabel("Password", { exact: true }).fill("secret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await page.evaluate(() => localStorage.setItem("mizan_setup_complete", "1"));
}

/** Serious axe findings, each with the elements it found them on. */
const serious = (violations: { id: string; impact?: string | null; nodes: { target: unknown[] }[] }[]) =>
  violations
    .filter((v) => v.impact === "critical" || v.impact === "serious")
    .map((v) => `${v.id}: ${v.nodes.map((node) => node.target.join(" ")).join(", ")}`);

async function checkAxe(page: Page) {
  const results = await new AxeBuilder({ page }).include("main").exclude("iframe").analyze();
  expect(serious(results.violations)).toEqual([]);
}

test("a built project is looked at as a draft, published by the person and revoked", async ({ page }) => {
  await signIn(page);
  const name = `site-${Date.now().toString(36)}`;
  await page.goto("/code");
  await page.getByLabel("New project name").fill(name);
  await page.getByRole("button", { name: "Create" }).click();
  await expect(page).toHaveURL(/\/code\/ws-/);
  const projectId = page.url().match(/\/code\/(ws-[^/?#]+)/)![1];

  // A phone's project header keeps its room for the name: there the settings page links to the sites.
  if (page.viewportSize()!.width < 768) await page.getByRole("link", { name: "Project settings" }).click();
  await page.getByRole("link", { name: "Published sites" }).click();
  await expect(page).toHaveURL(new RegExp(`/code/${projectId}/sites$`));
  await expect(page.getByRole("heading", { name: `${name} sites` })).toBeVisible();
  const published = page.getByRole("region", { name: "Published" });
  await expect(published.getByText("Nothing published yet.")).toBeVisible();
  await checkAxe(page);

  // Not built yet: the person is told how to build it.
  const draft = page.getByRole("region", { name: "Draft" });
  await draft.getByRole("button", { name: "Make a draft" }).click();
  await expect(draft.getByRole("alert")).toContainText("npm run build");

  // Built (the mock writes dist/ as a Run would): the draft runs in the sandbox.
  const wrote = await page.request.put(`/api/workspaces/${projectId}/file`, {
    headers: AUTH, data: { path: "dist/index.html", content: PAGE },
  });
  expect(wrote.ok()).toBeTruthy();
  await draft.getByRole("button", { name: "Make a draft" }).click();
  const frame = draft.locator('iframe[title="Draft of the site"]');
  await expect(frame).toHaveAttribute("sandbox", "allow-scripts allow-forms allow-popups");
  await expect(page.frameLocator('iframe[title="Draft of the site"]').getByRole("heading", { name: "Hello from the site" })).toBeVisible();
  // The draft is this browser's alone: anyone else is answered 404 at its address.
  const preview = (await frame.getAttribute("src"))!;
  expect(preview).toMatch(/^\/sites\/preview\/[0-9a-f]{32}\/$/);
  const outsider = await request.newContext({ baseURL: new URL(page.url()).origin });
  expect((await outsider.get(preview)).status()).toBe(404);
  await expect(draft.getByText(/^1 file · \d+ B · hidden from search engines · Expires in 15 minutes$/)).toBeVisible();
  await expect(draft.getByRole("switch", { name: "Let search engines list it" })).toBeVisible();
  await checkAxe(page);

  // Publishing asks first; cancelling publishes nothing.
  await draft.getByRole("button", { name: "Publish", exact: true }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText("Publish this site?");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(published.getByText("Nothing published yet.")).toBeVisible();

  // The person lets search engines list it: the public link then says nothing against it.
  await draft.getByRole("switch", { name: "Let search engines list it" }).click();
  await draft.getByRole("button", { name: "Publish", exact: true }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Publish" }).click();
  const link = published.getByRole("link", { name: /\/sites\/[0-9a-f]{64}\/$/ });
  await expect(link).toBeVisible();
  await expect(published.getByText(/search engines may list it$/)).toBeVisible();
  await expect(draft.getByRole("button", { name: "Make a draft" })).toBeVisible();
  const url = (await link.getAttribute("href"))!;
  // Published at a new link, which anyone may open; the draft's address shows nothing now.
  expect(url).not.toContain(preview);
  expect((await page.request.get(preview)).status()).toBe(404);
  const served = await outsider.get(url);
  expect(served.status()).toBe(200);
  expect(served.headers()["content-security-policy"]).toBe("sandbox allow-scripts allow-forms allow-popups");
  expect(served.headers()["x-robots-tag"]).toBeUndefined();
  expect(await served.text()).toContain("Hello from the site");
  await checkAxe(page);

  // Revoking asks first, then the link is gone.
  await published.getByRole("button", { name: /^Revoke / }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Revoke" }).click();
  await expect(published.getByText("Nothing published yet.")).toBeVisible();
  expect((await outsider.get(url)).status()).toBe(404);
  await outsider.dispose();
});
