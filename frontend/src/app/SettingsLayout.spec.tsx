import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

vi.mock("./auth", () => ({ useIsAdmin: () => false }));
vi.mock("../features/chat/ChatProvider", () => ({ useChatState: () => ({ debugAllowed: false }) }));
vi.mock("@/components/ui/sidebar", () => ({ SidebarTrigger: () => null }));

const { SettingsLayout } = await import("./SettingsLayout");

describe("the settings menu", () => {
  afterEach(cleanup);

  it("lists Phone for every person, right after Channels", () => {
    render(
      <MemoryRouter initialEntries={["/settings/account"]}>
        <SettingsLayout />
      </MemoryRouter>,
    );
    const links = within(screen.getByRole("navigation", { name: "Settings" })).getAllByRole("link");
    const names = links.map((link) => link.textContent);
    expect(names.indexOf("Phone")).toBe(names.indexOf("Channels") + 1);
    expect(screen.getByRole("link", { name: "Phone" }).getAttribute("href")).toBe("/settings/phone");
  });

  it("lists Personal and Saved prompts for every person", () => {
    render(
      <MemoryRouter initialEntries={["/settings/account"]}>
        <SettingsLayout />
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Personal" }).getAttribute("href")).toBe("/settings/personal");
    expect(screen.getByRole("link", { name: "Saved prompts" }).getAttribute("href")).toBe("/settings/prompts");
  });
});
