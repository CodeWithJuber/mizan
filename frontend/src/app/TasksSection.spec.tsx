import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { TasksSection } from "./TasksSection";

const admin = { value: false };
vi.mock("./auth", () => ({ useIsAdmin: () => admin.value }));
vi.mock("@/components/ui/sidebar", () => ({ SidebarTrigger: () => null }));

afterEach(() => {
  cleanup();
  admin.value = false;
});

/** The Tasks home and the automations pages under the one section, as in the app's router. */
function open(path: string) {
  const router = createMemoryRouter(
    [
      {
        element: <TasksSection />,
        children: [
          { path: "/tasks", element: <p>Tasks home</p> },
          { path: "/automations/watchers", element: <p>Watchers page</p> },
          { path: "/automations/calendar", element: <p>Calendar page</p> },
          { path: "/automations/schedules", element: <p>Schedules page</p> },
          { path: "/automations/tasks", element: <p>Background jobs page</p> },
          { path: "/automations/queue", element: <p>Queue page</p> },
        ],
      },
    ],
    { initialEntries: [path] },
  );
  render(<RouterProvider router={router} />);
  return router;
}

const tabRow = () => screen.getByRole("navigation", { name: "Tasks pages" });
const tabNames = () => within(tabRow()).getAllByRole("link").map((link) => link.textContent);

describe("the Tasks section's tab row", () => {
  it("shows a person Tasks, Watchers, Calendar and Schedules", () => {
    open("/tasks");
    expect(screen.getByRole("heading", { level: 1, name: "Tasks" })).toBeTruthy();
    expect(tabNames()).toEqual(["Tasks", "Watchers", "Calendar", "Schedules"]);
  });

  it("adds the administrators' pages for an administrator, none of them called Tasks", () => {
    admin.value = true;
    open("/tasks");
    expect(tabNames()).toEqual(["Tasks", "Watchers", "Calendar", "Schedules", "Background jobs", "Queue"]);
    expect(within(tabRow()).getAllByRole("link", { name: /task/i })).toHaveLength(1);
  });

  it("gives each tab its address, the old automations addresses unchanged", () => {
    admin.value = true;
    open("/tasks");
    const href = (name: string) => within(tabRow()).getByRole("link", { name }).getAttribute("href");
    expect(href("Tasks")).toBe("/tasks");
    expect(href("Watchers")).toBe("/automations/watchers");
    expect(href("Calendar")).toBe("/automations/calendar");
    expect(href("Schedules")).toBe("/automations/schedules");
    expect(href("Background jobs")).toBe("/automations/tasks");
    expect(href("Queue")).toBe("/automations/queue");
  });

  it("marks the open tab, and only it, with aria-current", () => {
    open("/automations/watchers");
    const current = within(tabRow())
      .getAllByRole("link")
      .filter((link) => link.getAttribute("aria-current") === "page");
    expect(current.map((link) => link.textContent)).toEqual(["Watchers"]);
  });

  it("goes from Tasks to Watchers and back in one click each", () => {
    const router = open("/tasks");
    fireEvent.click(within(tabRow()).getByRole("link", { name: "Watchers" }));
    expect(router.state.location.pathname).toBe("/automations/watchers");
    expect(screen.getByText("Watchers page")).toBeTruthy();
    fireEvent.click(within(tabRow()).getByRole("link", { name: "Tasks" }));
    expect(router.state.location.pathname).toBe("/tasks");
    expect(screen.getByText("Tasks home")).toBeTruthy();
  });

  it("gives every tab a visible focus ring", () => {
    open("/tasks");
    for (const link of within(tabRow()).getAllByRole("link")) {
      expect(link.className).toContain("focus-ring");
    }
  });
});
