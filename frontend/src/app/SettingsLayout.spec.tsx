import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const who = vi.hoisted(() => ({ admin: false }));
vi.mock("./auth", () => ({ useIsAdmin: () => who.admin }));
vi.mock("../features/chat/ChatProvider", () => ({
  useChatState: () => ({ debugAllowed: false }),
}));
vi.mock("@/components/ui/sidebar", () => ({ SidebarTrigger: () => null }));

const { SettingsLayout } = await import("./SettingsLayout");
const { setDeveloperMode } = await import("../hooks/useDeveloperMode");

function names(path = "/settings/account") {
  render(
    <MemoryRouter initialEntries={[path]}>
      <SettingsLayout />
    </MemoryRouter>,
  );
  const links = within(
    screen.getByRole("navigation", { name: "Settings" }),
  ).getAllByRole("link");
  return links.map((link) => link.textContent);
}

describe("the settings menu", () => {
  afterEach(() => {
    cleanup();
    who.admin = false;
    act(() => setDeveloperMode(false));
  });

  it("lists Phone for every person, right after Channels", () => {
    const shown = names();
    expect(shown.indexOf("Phone")).toBe(shown.indexOf("Channels") + 1);
    expect(
      screen.getByRole("link", { name: "Phone" }).getAttribute("href"),
    ).toBe("/settings/phone");
  });

  it("keeps an administrator's developer pages out of the list until Developer mode is on (#124)", () => {
    who.admin = true;
    expect(names()).not.toContain("System settings");
    cleanup();
    act(() => setDeveloperMode(true));
    expect(names()).toContain("System settings");
  });

  it("shows the developer pages while one is open, so a saved address is never lost", () => {
    who.admin = true;
    expect(names("/settings/developer/agi")).toContain("AGI test");
  });

  it("never shows them to someone who is not an administrator", () => {
    act(() => setDeveloperMode(true));
    expect(names()).not.toContain("System settings");
  });
});
