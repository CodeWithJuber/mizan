import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

const chat = vi.hoisted(() => ({ setInput: vi.fn(), focusComposer: vi.fn() }));

vi.mock("../features/chat/ChatProvider", () => ({ useChatActions: () => chat }));
vi.mock("@/components/ui/sidebar", () => ({ SidebarTrigger: () => null }));

import HelpPage, { KINDS } from "./HelpPage";

function open() {
  return render(
    <MemoryRouter initialEntries={["/help"]}>
      <Routes>
        <Route path="/help" element={<HelpPage />} />
        <Route path="/chat" element={<p>chat page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("What MIZAN can do", () => {
  it("shows the four kinds of work, each with a button that starts its chat", () => {
    open();
    expect(screen.getByRole("heading", { level: 1, name: "What MIZAN can do" })).toBeTruthy();
    const buttons = screen.getAllByRole("button", { name: /^Start this chat: / });
    expect(buttons).toHaveLength(4);
    expect(KINDS.map((kind) => kind.title)).toEqual([
      "A long task with a result",
      "Coding on a project",
      "An agent you build",
      "An agent that works alone",
    ]);
  });

  it("puts the example in a new chat's message box and opens the chat", () => {
    open();
    fireEvent.click(screen.getByRole("button", { name: "Start this chat: Coding on a project" }));
    expect(chat.setInput).toHaveBeenCalledWith(KINDS[1].prompt);
    expect(screen.getByText("chat page")).toBeTruthy();
  });

  it("says what MIZAN checks in plain words, with each check's own name beside it", () => {
    open();
    const checks = screen.getByRole("region", { name: "What MIZAN checks" });
    const text = checks.textContent ?? "";
    for (const name of ["Ahl al-Dhikr", "Sidq", "Sakk", "Mahw", "Muraqabah"]) expect(text).toContain(name);
    expect(within(checks).getAllByRole("listitem")).toHaveLength(5);
    expect(text).toContain("salah");
  });
});
