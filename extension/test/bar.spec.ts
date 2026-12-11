// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from "vitest";
import { Bar } from "../src/page/bar";

function made() {
  const roots: ShadowRoot[] = [];
  const attach = HTMLElement.prototype.attachShadow;
  const spy = vi.spyOn(HTMLElement.prototype, "attachShadow").mockImplementation(function (this: HTMLElement, init) {
    const root = attach.call(this, init);
    roots.push(root);
    return root;
  });
  const actions = { stop: vi.fn(), go: vi.fn(), finish: vi.fn() };
  const bar = new Bar(document, actions);
  spy.mockRestore();
  const root = roots[0];
  if (!root) throw new Error("no shadow root");
  const visible = () =>
    [...root.querySelectorAll("button")].filter((b) => !b.hidden).map((b) => b.textContent);
  return { bar, root, actions, visible };
}

afterEach(() => {
  document.documentElement.querySelectorAll("mizan-bar").forEach((el) => el.remove());
});

describe("Bar", () => {
  it("is closed to the page and shows only while MIZAN works", () => {
    const { bar } = made();
    expect(bar.host.shadowRoot).toBeNull();
    expect(bar.host.isConnected).toBe(false);
    bar.show("working");
    expect(bar.host.isConnected).toBe(true);
    bar.tuck(true);
    expect(bar.host.isConnected).toBe(false);
    bar.tuck(false);
    expect(bar.host.isConnected).toBe(true);
    bar.show("idle");
    expect(bar.host.isConnected).toBe(false);
  });

  it("offers Stop while working and Continue once paused or stopped", () => {
    const { bar, visible, root } = made();
    bar.show("working");
    expect(visible()).toEqual(["Stop"]);
    bar.show("paused");
    expect(visible()).toEqual(["Stop", "Continue"]);
    bar.show("stopped");
    expect(visible()).toEqual(["Let MIZAN continue"]);
    bar.show("recording");
    expect(visible()).toEqual(["Finish recording"]);
    expect(root.querySelector('[role="status"]')?.getAttribute("aria-live")).toBe("polite");
  });

  it("ignores a click a page script makes", () => {
    const { bar, root, actions } = made();
    bar.show("paused");
    for (const button of root.querySelectorAll("button")) button.click();
    expect(actions.stop).not.toHaveBeenCalled();
    expect(actions.go).not.toHaveBeenCalled();
    expect(actions.finish).not.toHaveBeenCalled();
  });

  it("tells its own events from the page's", () => {
    const { bar, root } = made();
    bar.show("working");
    // composedPath() is only readable while the event is dispatched, as in agent.ts.
    const owned: boolean[] = [];
    const listen = (event: Event) => owned.push(bar.owns(event));
    document.addEventListener("pointerdown", listen);
    root.querySelector("button")?.dispatchEvent(new Event("pointerdown", { bubbles: true, composed: true }));
    document.body.dispatchEvent(new Event("pointerdown", { bubbles: true }));
    document.removeEventListener("pointerdown", listen);
    expect(owned).toEqual([true, false]);
  });
});
