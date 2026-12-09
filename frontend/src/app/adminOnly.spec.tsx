import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

const who = vi.hoisted(() => ({ admin: false, loading: false }));

vi.mock("./auth", () => ({
  useIsAdmin: () => who.admin,
  useMe: () => ({ isLoading: who.loading }),
  useAuth: () => null,
}));
vi.mock("@/components/ui/sidebar", () => ({ SidebarTrigger: () => null }));

import { RequireAdmin } from "./RequireAuth";
import { SectionLayout } from "./SectionLayout";

const TABS = [
  { to: "/automations/watchers", label: "Watchers" },
  { to: "/automations/queue", label: "Queue", admin: true },
];

function section(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/automations" element={<SectionLayout title="Automations" tabs={TABS} />}>
          <Route path="watchers" element={<p>watchers page</p>} />
          <Route
            path="queue"
            element={<RequireAdmin to="/automations/watchers"><p>queue page</p></RequireAdmin>}
          />
        </Route>
        <Route path="/settings/account" element={<p>account page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => {
  cleanup();
  who.admin = false;
  who.loading = false;
});

describe("pages only an administrator can use", () => {
  it("are not offered as tabs to a person who is not an administrator", () => {
    section("/automations/watchers");
    const nav = screen.getByRole("navigation", { name: "Automations pages" });
    expect(nav.textContent).toContain("Watchers");
    expect(nav.textContent).not.toContain("Queue");
  });

  it("are offered to an administrator", () => {
    who.admin = true;
    section("/automations/watchers");
    expect(screen.getByRole("link", { name: "Queue" })).toBeTruthy();
  });

  it("send a person who opens one by its address to the section's first page", () => {
    section("/automations/queue");
    expect(screen.getByText("watchers page")).toBeTruthy();
    expect(screen.queryByText("queue page")).toBeNull();
  });

  it("open for an administrator", () => {
    who.admin = true;
    section("/automations/queue");
    expect(screen.getByText("queue page")).toBeTruthy();
  });

  it("send others to their own settings when no page is named, as before", () => {
    render(
      <MemoryRouter initialEntries={["/settings/developer"]}>
        <Routes>
          <Route path="/settings/developer" element={<RequireAdmin><p>developer page</p></RequireAdmin>} />
          <Route path="/settings/account" element={<p>account page</p>} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByText("account page")).toBeTruthy();
  });
});
