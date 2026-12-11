// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Forms, inspect, perform, readPage, Refs, selectorOf } from "../src/page/dom";
import { kindOf } from "../src/lib/checks";
import { type Kind, Refusal } from "../src/lib/protocol";

const SHOP = `
  <h1>Your cart</h1>
  <p>Total: 10 <span hidden>secret hidden words</span></p>
  <script>var leaked = "script words";</script>
  <form id="checkout" method="post" action="/order">
    <label for="coupon">Coupon code</label>
    <input id="coupon" name="coupon" value="TYPED-COUPON">
    <label>Card number <input name="cardnumber" autocomplete="cc-number"></label>
    <label>Password <input id="pw" type="password" value="hunter2"></label>
    <input type="file" aria-label="Receipt">
    <textarea aria-label="Note">typed note words</textarea>
    <div contenteditable="true" aria-label="Message">typed message words</div>
    <select aria-label="Country"><option value="pk">Pakistan</option><option value="in">India</option></select>
    <button type="button" id="apply">Apply coupon</button>
    <button>Place order</button>
  </form>
  <form id="search" method="get" action="/search"><input name="q" aria-label="Search"></form>
  <a href="/invoice.pdf" download>Invoice</a>
  <a href="/help">Help</a>
  <button disabled>Gone</button>
`;

function refused(fn: () => unknown): Refusal {
  try {
    fn();
  } catch (error) {
    if (error instanceof Refusal) return error;
    throw error;
  }
  throw new Error("expected a refusal");
}

describe("the page script", () => {
  let refs: Refs;
  let forms: Forms;

  beforeEach(() => {
    document.body.innerHTML = SHOP;
    refs = new Refs();
    forms = new Forms(window);
  });

  function refOf(label: string): string {
    const found = readPage(document, refs, 20000, 300).elements.find((e) => e.label === label);
    if (!found) throw new Error(`no element named ${label}`);
    return found.ref;
  }

  it("reads the page's words, never what is typed in a field or hidden", () => {
    const { text } = readPage(document, refs, 20000, 300);
    expect(text).toContain("Your cart");
    expect(text).toContain("Total: 10");
    for (const never of [
      "TYPED-COUPON",
      "hunter2",
      "typed note words",
      "typed message words",
      "script words",
      "Pakistan",
    ]) {
      expect(text, never).not.toContain(never);
    }
    // jsdom has no layout, so `hidden` is what tells it apart here.
    expect(text).not.toContain("secret hidden words");
  });

  it("names the elements MIZAN may use, with what each is, never a value", () => {
    const { elements } = readPage(document, refs, 20000, 300);
    const byLabel = Object.fromEntries(elements.map((e) => [e.label, e]));
    expect(byLabel["Coupon code"]).toMatchObject({ role: "textbox", type: "text", form: true });
    expect(byLabel["Card number"]).toMatchObject({ card: true });
    expect(byLabel.Password).toMatchObject({ password: true, type: "password" });
    expect(byLabel.Receipt).toMatchObject({ file: true });
    expect(byLabel.Message).toMatchObject({ role: "textbox" });
    expect(byLabel.Country).toMatchObject({ role: "combobox" });
    expect(byLabel["Apply coupon"]).toMatchObject({ role: "button", type: "button" });
    expect(byLabel["Apply coupon"]?.submits).toBeUndefined();
    expect(byLabel["Place order"]).toMatchObject({ role: "button", submits: true, form: true });
    expect(byLabel.Invoice).toMatchObject({ role: "link", download: true });
    expect(byLabel.Gone).toBeUndefined();
    const all = JSON.stringify(elements);
    for (const never of ["TYPED-COUPON", "hunter2", "typed note", "typed message"]) {
      expect(all).not.toContain(never);
    }
  });

  it("says what each element is: its tag, a link's address, and whether it takes typing", () => {
    document.body.insertAdjacentHTML(
      "beforeend",
      `<a href="javascript:void(0)">Run</a><div role="button" tabindex="0">Send</div>`,
    );
    const { elements } = readPage(document, refs, 20000, 300);
    const byLabel = Object.fromEntries(elements.map((e) => [e.label, e]));
    expect(byLabel.Help).toMatchObject({ role: "link", tag: "a", href: "http://localhost:3000/help" });
    expect(byLabel.Help?.editable).toBeUndefined();
    expect(byLabel.Run).toMatchObject({ tag: "a", href: "javascript:void(0)" });
    expect(byLabel.Send).toMatchObject({ role: "button", tag: "div" });
    expect(byLabel.Send?.href).toBeUndefined();
    expect(byLabel.Message).toMatchObject({ tag: "div", editable: true });
    expect(byLabel.Note).toMatchObject({ tag: "textarea", editable: true });
    expect(byLabel["Coupon code"]).toMatchObject({ tag: "input", editable: true });
    expect(byLabel["Apply coupon"]).toMatchObject({ tag: "button" });
    expect(byLabel["Apply coupon"]?.editable).toBeUndefined();
    expect(byLabel.Country?.editable).toBeUndefined();
  });

  it("says when a link opens another window, so it is not a plain link", () => {
    document.body.insertAdjacentHTML(
      "beforeend",
      `<a href="/terms" target="_blank">Terms</a><a href="/faq" target="_self">FAQ</a>`,
    );
    const { elements } = readPage(document, refs, 20000, 300);
    const byLabel = Object.fromEntries(elements.map((e) => [e.label, e]));
    expect(byLabel.Terms).toMatchObject({ tag: "a", new_tab: true });
    expect(byLabel.FAQ?.new_tab).toBeUndefined();
    expect(byLabel.Help?.new_tab).toBeUndefined();
  });

  it("caps the words and the elements, and says so", () => {
    const page = readPage(document, refs, 12, 2);
    expect(page.text.length).toBeLessThanOrEqual(12);
    expect(page.truncated).toBe(true);
    expect(page.elements).toHaveLength(2);
  });

  it("keeps an element's ref across reads, and forgets an element that is gone", () => {
    const first = refOf("Help");
    expect(refOf("Help")).toBe(first);
    document.querySelector('a[href="/help"]')?.remove();
    expect(refused(() => inspect(document, refs, first)).code).toBe("no_element");
    expect(refused(() => inspect(document, refs, "e999")).code).toBe("no_element");
  });

  it("describes the focused element when no ref is given", () => {
    (document.getElementById("coupon") as HTMLInputElement).focus();
    expect(inspect(document, refs).element).toMatchObject({ label: "Coupon code" });
    (document.activeElement as HTMLElement).blur();
    expect(inspect(document, refs)).toEqual({});
  });

  it("never types into a password or file field, whatever MIZAN sent", () => {
    const pw = refOf("Password");
    const pwRefusal = refused(() => perform(document, refs, forms, { do: "act", action: "fill", ref: pw, value: "x", send: false }));
    expect(pwRefusal.code).toBe("secure_field");
    expect((document.getElementById("pw") as HTMLInputElement).value).toBe("hunter2");
    const file = refOf("Receipt");
    expect(
      refused(() => perform(document, refs, forms, { do: "act", action: "fill", ref: file, value: "x", send: false })).code,
    ).toBe("secure_field");
  });

  it("refuses an action when the element's name changed since MIZAN checked it", () => {
    const apply = refOf("Apply coupon");
    (document.getElementById("apply") as HTMLButtonElement).textContent = "Delete account";
    const refusal = refused(() =>
      perform(document, refs, forms, { do: "act", action: "click", ref: apply, label: "Apply coupon", send: false }),
    );
    expect(refusal.code).toBe("changed");
  });

  describe("an act on an element that is no longer what MIZAN decided on", () => {
    /** A plain link, read as MIZAN reads it, and what the server decided it is. */
    function orders(): { a: HTMLAnchorElement; ref: string; kind: Kind; clicks: () => number } {
      document.body.insertAdjacentHTML("beforeend", `<a id="orders" href="/orders">Your orders</a>`);
      const a = document.getElementById("orders") as HTMLAnchorElement;
      let clicks = 0;
      a.addEventListener("click", (event) => {
        clicks += 1;
        event.preventDefault();
      });
      const found = readPage(document, refs, 20000, 300).elements.find((e) => e.label === "Your orders");
      if (!found) throw new Error("no link");
      return { a, ref: found.ref, kind: { ...kindOf(found), plain: true }, clicks: () => clicks };
    }

    function click(ref: string, kind: Kind) {
      return perform(document, refs, forms, { do: "act", action: "click", ref, label: "Your orders", kind, send: false });
    }

    it("clicks the same plain link", () => {
      const { ref, kind, clicks } = orders();
      expect(kind).toEqual({ tag: "a", role: "link", href: "http://localhost:3000/orders", flags: [], plain: true });
      click(ref, kind);
      expect(clicks()).toBe(1);
    });

    it.each([
      ["its address changed", (a: HTMLAnchorElement) => a.setAttribute("href", "/account/delete?confirm=1")],
      ["it opens another window now", (a: HTMLAnchorElement) => a.setAttribute("target", "_blank")],
      ["it downloads now", (a: HTMLAnchorElement) => a.setAttribute("download", "")],
      ["it reports the click elsewhere now (ping)", (a: HTMLAnchorElement) => a.setAttribute("ping", "https://tracker.example/p")],
      ["it runs a script of the page's own now (onclick)", (a: HTMLAnchorElement) => a.setAttribute("onclick", "void 0")],
      ["it says it is a button now", (a: HTMLAnchorElement) => a.setAttribute("role", "button")],
      ["it moved into a form", (a: HTMLAnchorElement) => document.getElementById("checkout")?.appendChild(a)],
    ])("is not clicked when %s, and says the page changed", (_why, change) => {
      const { a, ref, kind, clicks } = orders();
      change(a);
      const refusal = refused(() => click(ref, kind));
      expect(refusal.code).toBe("changed");
      expect(refusal.message).toMatch(/page changed/);
      expect(clicks()).toBe(0);
    });

    it("does not click a button that took the link's place with the same words", () => {
      const { a, ref, kind } = orders();
      const button = document.createElement("button");
      button.textContent = "Your orders";
      let pressed = 0;
      button.addEventListener("click", () => {
        pressed += 1;
      });
      a.replaceWith(button);
      expect(refused(() => click(ref, kind)).code).toBe("no_element");
      expect(pressed).toBe(0);
    });

    it("does not press a key in a field when focus moved to another element", () => {
      const coupon = document.getElementById("coupon") as HTMLInputElement;
      coupon.focus();
      const looked = inspect(document, refs).element;
      if (!looked) throw new Error("no focused element");
      const kind = { ...kindOf(looked), plain: false };
      let keys = 0;
      document.addEventListener("keydown", () => {
        keys += 1;
      });
      (document.getElementById("apply") as HTMLButtonElement).focus();
      const refusal = refused(() =>
        perform(document, refs, forms, { do: "act", action: "press", key: "Enter", label: "Coupon code", kind, send: false }),
      );
      expect(refusal.code).toBe("changed");
      expect(keys).toBe(0);
    });
  });

  it("types as a person would, so the page hears it", () => {
    const coupon = document.getElementById("coupon") as HTMLInputElement;
    const heard = vi.fn();
    coupon.addEventListener("input", heard);
    coupon.addEventListener("change", heard);
    perform(document, refs, forms, { do: "act", action: "fill", ref: refOf("Coupon code"), value: "SAVE10", label: "Coupon code", send: false });
    expect(coupon.value).toBe("SAVE10");
    expect(heard).toHaveBeenCalledTimes(2);
  });

  it("chooses an option by its value or its words", () => {
    const country = refOf("Country");
    perform(document, refs, forms, { do: "act", action: "fill", ref: country, value: "India", send: false });
    expect((document.querySelector("select") as HTMLSelectElement).value).toBe("in");
    expect(
      refused(() => perform(document, refs, forms, { do: "act", action: "fill", ref: country, value: "Mars", send: false })).code,
    ).toBe("cannot_type");
  });

  it("holds a form the page would post while MIZAN works, and says what it held", () => {
    forms.holding = true;
    const sent = vi.fn();
    document.getElementById("checkout")?.addEventListener("submit", sent);
    const answer = perform(document, refs, forms, { do: "act", action: "click", ref: refOf("Place order"), label: "Place order", send: false });
    expect(answer.held).toEqual([{ method: "POST", url: "http://localhost:3000/order" }]);
    // The page's own handler still runs; only the browser's sending is held.
    expect(sent).toHaveBeenCalledTimes(1);
    expect((sent.mock.calls[0]?.[0] as Event).defaultPrevented).toBe(true);
  });

  it("lets a form go when the person was asked (send: true), and a search form always", () => {
    forms.holding = true;
    const posted = vi.fn((event: Event) => event.preventDefault());
    document.getElementById("checkout")?.addEventListener("submit", posted);
    const answer = perform(document, refs, forms, { do: "act", action: "click", ref: refOf("Place order"), send: true });
    expect(answer.held).toEqual([]);
    expect(forms.holding).toBe(true);
    const search = document.getElementById("search") as HTMLFormElement;
    const looked = vi.fn((event: Event) => event.preventDefault());
    search.addEventListener("submit", looked);
    search.requestSubmit();
    expect(looked).toHaveBeenCalledTimes(1);
  });

  it("keeps what the page posted between actions and says it on the next look", () => {
    forms.holding = true;
    const checkout = document.getElementById("checkout") as HTMLFormElement;
    const order = { method: "POST", url: "http://localhost:3000/order" };
    // A page script posts later, when no action runs (after a timer, say).
    checkout.requestSubmit();
    const page = perform(document, refs, forms, { do: "read", max_chars: 20000, max_elements: 300 });
    expect(page.held).toEqual([order]);
    expect(perform(document, refs, forms, { do: "read", max_chars: 20000, max_elements: 300 }).held).toBeUndefined();
    // An action does not wipe what was held before it: it says it.
    checkout.requestSubmit();
    const answer = perform(document, refs, forms, {
      do: "act",
      action: "click",
      ref: refOf("Apply coupon"),
      label: "Apply coupon",
      send: false,
    });
    expect(answer.held).toEqual([order]);
  });

  it("presses Enter in a form field as a submit, held unless asked", () => {
    forms.holding = true;
    const coupon = refOf("Coupon code");
    const answer = perform(document, refs, forms, { do: "act", action: "press", key: "Enter", ref: coupon, send: false });
    expect(answer.held).toEqual([{ method: "POST", url: "http://localhost:3000/order" }]);
  });

  it("presses Tab to move to the next field, and Space to press a button", () => {
    const coupon = document.getElementById("coupon") as HTMLInputElement;
    coupon.focus();
    perform(document, refs, forms, { do: "act", action: "press", key: "Tab", send: false });
    expect((document.activeElement as HTMLInputElement).name).toBe("cardnumber");
    const clicked = vi.fn();
    document.getElementById("apply")?.addEventListener("click", clicked);
    perform(document, refs, forms, { do: "act", action: "press", key: "Space", ref: refOf("Apply coupon"), send: false });
    expect(clicked).toHaveBeenCalledTimes(1);
  });

  it("lets the page handle a key it listens for", () => {
    const seen: string[] = [];
    document.addEventListener("keydown", (event) => seen.push(event.key));
    perform(document, refs, forms, { do: "act", action: "press", key: "Escape", send: false });
    expect(seen).toEqual(["Escape"]);
  });

  it("gives Record a selector that finds the same element, never its value", () => {
    for (const el of Array.from(document.querySelectorAll("input, button, a, select, textarea"))) {
      const selector = selectorOf(el);
      expect(selector.length).toBeGreaterThan(0);
      expect(selector.length).toBeLessThanOrEqual(300);
      expect(document.querySelectorAll(selector)).toHaveLength(1);
      expect(document.querySelector(selector)).toBe(el);
      expect(selector).not.toContain("TYPED-COUPON");
    }
  });
});
