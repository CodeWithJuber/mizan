import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { type BrowserContext, chromium, expect, type Page, test } from "@playwright/test";
import { kindOf } from "../src/lib/checks";
import type { Element as Seen } from "../src/lib/protocol";
import { startMock } from "./mock.mjs";

const dist = fileURLToPath(new URL("../dist/e2e", import.meta.url));
const port = Number(process.env.E2E_MOCK_PORT ?? 8781);
const SITE = "shop.example.test";

const SHOP = `<!doctype html><html><head><title>Shop</title></head><body>
<h1>Your cart</h1><p>Total: 10</p>
<form id="checkout" method="post" action="/order">
  <label for="coupon">Coupon code</label> <input id="coupon" name="coupon">
  <label for="pw">Password</label> <input id="pw" name="pw" type="password">
  <button id="place">Place order</button>
</form>
<button type="button" id="save">Save for later</button>
<button type="button" id="confirm">Confirm order</button>
<button type="button" id="later">Remind me later</button>
<script>
  // Both act a moment after the click, as pages built on frameworks often do.
  document.getElementById("save").addEventListener("click", () =>
    setTimeout(() => fetch("/api/save", { method: "POST", body: "later" }).catch(() => {}), 50));
  document.getElementById("confirm").addEventListener("click", () =>
    setTimeout(() => document.getElementById("checkout").requestSubmit(), 50));
  // Sends well after the click is done.
  document.getElementById("later").addEventListener("click", () =>
    setTimeout(() => fetch("/api/later", { method: "POST", body: "later" }).catch(() => {}), 1500));
</script></body></html>`;

type Answer = { id: string; ok: boolean; result?: Record<string, any>; error?: string };
type Element = Seen;

function done(answer: Answer): Record<string, any> {
  expect(answer.error, `refused: ${answer.error}`).toBeUndefined();
  expect(answer.ok).toBe(true);
  return answer.result ?? {};
}

/** The bar's rightmost button (Stop while working, Continue when paused or stopped):
 * the bar is a closed shadow root, so it is clicked where a person would click it. */
async function pressBar(page: Page): Promise<void> {
  const box = await page.locator("mizan-bar").boundingBox();
  if (!box) throw new Error("the bar is not shown");
  await page.mouse.click(box.x + box.width - 52, box.y + box.height / 2);
}

test("pair, allow a site, fill a form, hold its submit, pause, Stop, Record, disconnect", async () => {
  test.skip(!existsSync(`${dist}/manifest.json`), "run `npm run build:e2e` first");
  const mock = await startMock(port);
  const profile = test.info().outputPath("profile");
  const context: BrowserContext = await chromium.launchPersistentContext(profile, {
    headless: false,
    // A browser Playwright did not download itself (this repository's cloud container).
    executablePath: process.env.E2E_CHROMIUM || undefined,
    args: ["--headless=new", `--disable-extensions-except=${dist}`, `--load-extension=${dist}`],
  });
  const posted: { url: string; body: string }[] = [];
  try {
    await context.route(`https://${SITE}/**`, async (route) => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      if (request.method() !== "GET") {
        posted.push({ url: request.url(), body: request.postData() ?? "" });
        if (path === "/order") {
          return route.fulfill({ contentType: "text/html", body: "<title>Order placed</title><h1>Order placed</h1>" });
        }
        return route.fulfill({ status: 204 });
      }
      return route.fulfill({ contentType: "text/html", body: SHOP });
    });

    const worker = context.serviceWorkers()[0] ?? (await context.waitForEvent("serviceworker"));
    const id = new URL(worker.url()).host;

    // ── pair ─────────────────────────────────────────────────────────────
    const popup = await context.newPage();
    await popup.goto(`chrome-extension://${id}/popup.html`);
    await expect(popup.locator("#pair")).toBeVisible();
    await popup.fill("#server", mock.address);
    await popup.fill("#code", mock.code);
    await popup.click("#connect");
    await expect(popup.locator("#paired")).toBeVisible();
    await expect(popup.locator("#state")).toHaveText("Connected");
    expect(mock.seen.claims[0]).toMatchObject({ kind: "browser", platform: "linux" });
    expect(mock.seen.protocols.at(-1)).toEqual(["mizan.device", "device.<cred>"]);

    // ── allow a site (MIZAN's own server never is one) ───────────────────
    await popup.fill("#other", "127.0.0.1");
    await popup.click("#allow-form button");
    await expect(popup.locator("#sites-error")).toHaveText(/own server/);
    const reported = mock.until((m: any) => m.type === "sites" && m.sites.includes(SITE));
    await popup.fill("#other", SITE);
    await popup.click("#allow-form button");
    await expect(popup.locator("#sites li").first()).toContainText(SITE);
    expect((await reported).sites).not.toContain("127.0.0.1");

    // ── typed steps, checked by the extension too ────────────────────────
    expect((await mock.step({ action: "goto", url: "https://elsewhere.example/" })).error).toMatch(/^not_allowed: /);
    const opened = done(await mock.step({ action: "goto", url: `https://${SITE}/` }));
    expect(opened.url).toBe(`https://${SITE}/`);
    await expect.poll(() => context.pages().find((p) => p.url().startsWith(`https://${SITE}/`))).toBeTruthy();
    const shop = context.pages().find((p) => p.url().startsWith(`https://${SITE}/`)) as Page;

    const read = done(await mock.step({ action: "read", max_chars: 20000, max_elements: 300 }));
    expect(read.text).toContain("Your cart");
    const elements = read.elements as Element[];
    const find = (label: string) => elements.find((e) => e.label === label) as Element;
    expect(find("Place order").submits).toBe(true);
    expect(find("Password").password).toBe(true);
    // What MIZAN's server sends with an act: the site, the name and what it decided the
    // element is (none of these is a plain link).
    const expect_ = (label: string) => ({ site: SITE, label, kind: { ...kindOf(find(label)), plain: false } });

    const pw = await mock.step({ action: "fill", ref: find("Password").ref, value: "hunter2", expect: expect_("Password") });
    expect(pw.error).toMatch(/^secure_field: /);
    await expect(shop.locator("#pw")).toHaveValue("");

    done(await mock.step({ action: "fill", ref: find("Coupon code").ref, value: "SAVE10", expect: expect_("Coupon code") }));
    await expect(shop.locator("#coupon")).toHaveValue("SAVE10");
    const again = done(await mock.step({ action: "read", max_chars: 20000, max_elements: 300 }));
    expect(again.text).not.toContain("SAVE10");
    const looked = done(await mock.step({ action: "inspect", ref: find("Place order").ref }));
    expect(looked.element).toMatchObject({ label: "Place order", submits: true });

    // The submit is held until the person is asked: the page stays, nothing is sent.
    const place = done(await mock.step({ action: "click", ref: find("Place order").ref, expect: expect_("Place order") }));
    expect(place.held).toContainEqual({ method: "POST", url: `https://${SITE}/order` });
    expect(shop.url()).toBe(`https://${SITE}/`);
    const save = done(await mock.step({ action: "click", ref: find("Save for later").ref, expect: expect_("Save for later") }));
    expect(save.held).toContainEqual({ method: "POST", url: `https://${SITE}/api/save` });
    expect(posted).toEqual([]);

    // The hold stays on while MIZAN works, not only during the click: what the page sends
    // a moment later is held too, and the next read says so.
    const later = done(await mock.step({ action: "click", ref: find("Remind me later").ref, expect: expect_("Remind me later") }));
    expect(later.held ?? []).toEqual([]);
    await shop.waitForTimeout(2000);
    const next = done(await mock.step({ action: "read", max_chars: 20000, max_elements: 300 }));
    expect(next.held).toContainEqual({ method: "POST", url: `https://${SITE}/api/later` });
    expect(posted).toEqual([]);

    // Once the person allowed it (`send`), the late submit goes.
    const confirm = done(
      await mock.step({ action: "click", ref: find("Confirm order").ref, expect: expect_("Confirm order"), send: true }),
    );
    expect(confirm.held ?? []).toEqual([]);
    expect(posted.map((p) => p.url)).toEqual([`https://${SITE}/order`]);
    expect(posted[0]?.body).toContain("coupon=SAVE10");
    expect(posted[0]?.body).not.toContain("hunter2");
    await expect(shop).toHaveURL(`https://${SITE}/order`);

    // ── the person uses the tab: MIZAN pauses until Continue ─────────────
    await shop.bringToFront();
    await shop.keyboard.press("Shift");
    await expect(popup.locator("#work-words")).toHaveText(/paused/);
    const waited = mock.step({ action: "read", max_chars: 2000, max_elements: 10 });
    await pressBar(shop); // Continue
    expect(done(await waited).text).toContain("Order placed");

    // ── a picture: Chromium gives one only with access to every site or after the
    //    person pressed the extension's button on the tab, so with site access alone
    //    the step is refused plainly and the bar comes back.
    await shop.bringToFront();
    const picture = await mock.step({ action: "screenshot" });
    expect(picture.error).toMatch(/^no_picture: /);
    await expect(shop.locator("mizan-bar")).toBeAttached();

    // ── Stop: every step refused until the person lets MIZAN continue ────
    await pressBar(shop); // Stop
    await expect(popup.locator("#work-words")).toHaveText(/stopped/);
    expect((await mock.step({ action: "read", max_chars: 100, max_elements: 1 })).error).toMatch(/^stopped: /);
    expect((await mock.step({ action: "goto", url: `https://${SITE}/` })).error).toMatch(/^stopped: /);
    await pressBar(shop); // Let MIZAN continue
    await expect(popup.locator("#work-words")).toHaveText(/working/);
    done(await mock.step({ action: "goto", url: `https://${SITE}/` }));

    // ── Record: where the person clicks and types, never what ────────────
    const tabId = await popup.evaluate(async (site) => {
      const [tab] = await chrome.tabs.query({ url: `https://${site}/*` });
      return tab?.id;
    }, SITE);
    const started = await popup.evaluate((tab) => chrome.runtime.sendMessage({ mizan: "record-start", tab }), tabId);
    expect(started).toMatchObject({ ok: true });
    await shop.fill("#coupon", "SECRET-COUPON");
    await shop.press("#coupon", "Tab");
    await shop.click("#save");
    await expect(popup.locator("#rec-count")).toHaveText(/Recording: 3 steps/);
    await popup.fill("#rec-name", "Apply a coupon");
    const draft = context.waitForEvent("page", (p) => p.url().includes("/settings/skills"));
    await popup.click("#rec-send");
    expect((await draft).url()).toBe(`${mock.address}/settings/skills?tab=drafts&draft=draft_e2e`);
    const recording = mock.seen.recordings[0];
    expect(recording).toMatchObject({ device_id: "dev_e2e", name: "Apply a coupon" });
    expect(recording.steps).toEqual([
      { do: "goto", url: `https://${SITE}/` },
      { do: "fill", selector: "#coupon", label: "Coupon code", parameter: "coupon_code" },
      { do: "click", selector: "#save", label: "Save for later" },
    ]);
    expect(JSON.stringify(recording)).not.toContain("SECRET-COUPON");

    // ── disconnect ───────────────────────────────────────────────────────
    await popup.bringToFront();
    await popup.click("#disconnect");
    await expect(popup.locator("#pair")).toBeVisible();
    expect(mock.seen.unpaired).toBe(1);
  } finally {
    await context.close();
    await mock.close();
  }
});
