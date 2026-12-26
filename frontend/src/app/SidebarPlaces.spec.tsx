import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { SidebarProvider } from "@/components/ui/sidebar";
import { TooltipProvider } from "@/components/ui/tooltip";
import { SidebarPlaces } from "./SidebarPlaces";

beforeAll(() => {
  // jsdom has no matchMedia; the sidebar asks it whether it is on a phone.
  window.matchMedia ??= ((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  })) as typeof window.matchMedia;
});
afterEach(cleanup);

function at(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <TooltipProvider>
        <SidebarProvider>
          <SidebarPlaces chatTo="/chat" />
        </SidebarProvider>
      </TooltipProvider>
    </MemoryRouter>,
  );
  return screen.getAllByRole("link");
}

/** The places lit at `path`, by their label. */
function lit(path: string): string[] {
  return at(path)
    .filter((link) => link.hasAttribute("data-active"))
    .map((link) => link.textContent ?? "");
}

describe("the sidebar's places", () => {
  it("are seven, Tasks opens the Tasks home and Connectors opens the connectors", () => {
    const links = at("/chat");
    expect(links.map((link) => link.textContent)).toEqual(["Chat", "Code", "Agents", "Library", "Tasks", "Connectors", "Settings"]);
    expect(within(links[4]).getByText("Tasks")).toBeTruthy();
    expect(links[4].getAttribute("href")).toBe("/tasks");
    expect(links[5].getAttribute("href")).toBe("/connectors");
  });

  it("lights Connectors, and only Connectors, on the connectors page", () => {
    expect(lit("/connectors")).toEqual(["Connectors"]);
    cleanup();
    const connectors = at("/connectors")[5];
    expect(connectors.getAttribute("aria-current")).toBe("page");
  });

  it("lights Agents on the verifier, which lives under Agents", () => {
    expect(lit("/agents/verifier")).toEqual(["Agents"]);
  });

  it("lights Tasks, and only Tasks, on the Tasks home", () => {
    expect(lit("/tasks")).toEqual(["Tasks"]);
  });

  it("lights Tasks on every automations page", () => {
    for (const path of ["/automations/watchers", "/automations/calendar", "/automations/schedules", "/automations/queue"]) {
      expect(lit(path)).toEqual(["Tasks"]);
      cleanup();
    }
  });

  it("marks the open place for assistive technology", () => {
    const tasks = at("/tasks")[4];
    expect(tasks.getAttribute("aria-current")).toBe("page");
  });

  it("leaves Tasks unlit elsewhere", () => {
    expect(lit("/chat/abc")).toEqual(["Chat"]);
    cleanup();
    expect(lit("/library/files")).toEqual(["Library"]);
  });
});
