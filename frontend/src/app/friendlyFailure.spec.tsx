import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";

vi.mock("../utils/staleBuild", () => ({ reloadIfStale: vi.fn() }));

import { ErrorBoundary } from "./ErrorBoundary";
import { OfflineBanner } from "./OfflineBanner";

function Broken(): never {
  throw new Error("render failed");
}

function Shell() {
  const { pathname } = useLocation();
  return (
    <ErrorBoundary resetKey={pathname}>
      <Routes>
        <Route path="/library/memory" element={<Broken />} />
        <Route path="/chat" element={<p>chat page</p>} />
      </Routes>
    </ErrorBoundary>
  );
}

function setOnline(value: boolean) {
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(value);
  window.dispatchEvent(new Event(value ? "online" : "offline"));
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("a page that fails", () => {
  it("says so in one plain sentence and offers Reload and Go to chat", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    render(<MemoryRouter initialEntries={["/library/memory"]}><Shell /></MemoryRouter>);
    expect(screen.getByRole("heading", { name: "This page stopped working" })).toBeTruthy();
    expect(screen.getByText("Reload the page, or go to the chat and carry on there.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Reload" })).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: "Go to chat" }));
    expect(screen.getByText("chat page")).toBeTruthy();
  });
});

describe("the offline banner", () => {
  it("shows while the browser is offline and goes when it is back", () => {
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(true);
    render(<OfflineBanner />);
    expect(screen.queryByRole("status")).toBeNull();
    act(() => setOnline(false));
    expect(screen.getByRole("status").textContent).toContain("You are offline");
    act(() => setOnline(true));
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("shows at once when the page opens offline", () => {
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    render(<OfflineBanner />);
    expect(screen.getByRole("status")).toBeTruthy();
  });
});
