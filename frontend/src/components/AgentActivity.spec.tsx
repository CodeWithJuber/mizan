import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { DiffView } from "./AgentActivity";

// jsdom lays nothing out, so each test says how big the content is against its box.
function sized(content: { height: number; width: number }, box = { height: 320, width: 600 }) {
  vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockReturnValue(content.height);
  vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockReturnValue(content.width);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(box.height);
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(box.width);
}

describe("DiffView", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("is a tab stop when the change is longer than its box, so a keyboard can scroll it", () => {
    sized({ height: 900, width: 600 });
    render(<DiffView diff={"+a\n-b"} />);
    expect(screen.getByRole("group", { name: "The change, line by line" }).getAttribute("tabindex")).toBe("0");
  });

  it("is a tab stop when a line is wider than its box", () => {
    sized({ height: 100, width: 1400 });
    render(<DiffView diff={"+a\n-b"} />);
    expect(screen.getByRole("group", { name: "The change, line by line" }).getAttribute("tabindex")).toBe("0");
  });

  it("is no tab stop when the whole change fits", () => {
    sized({ height: 100, width: 600 });
    render(<DiffView diff={"+a\n-b"} />);
    expect(screen.getByRole("group", { name: "The change, line by line" }).getAttribute("tabindex")).toBeNull();
  });
});
