import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, matchRoutes } from "react-router-dom";
import type { ReactElement } from "react";

let roles: string[] = ["user"];
let loading = false;
vi.mock("./auth", () => ({
  useMe: () => ({ isLoading: loading, data: loading ? undefined : { roles } }),
  useIsAdmin: () => roles.includes("admin"),
  useAuth: () => ({ token: "t" }),
}));

import { ADMIN_ONLY_PAGES, RequireAdminPage } from "./adminOnly";
import { RequireAdmin } from "./RequireAuth";
import { routes } from "./router";

afterEach(() => {
  cleanup();
  roles = ["user"];
  loading = false;
});

function show(path: string, child: ReactElement) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <RequireAdminPage>{child}</RequireAdminPage>
    </MemoryRouter>,
  );
}

describe("a page only an administrator can use, opened by its address", () => {
  it("says so in plain words, with a way back, and never draws the page", () => {
    show("/automations/queue", <p>the queue form</p>);
    expect(screen.getByRole("heading", { name: "Only an administrator can open this" })).toBeTruthy();
    expect(screen.getByText(/ask an administrator/i)).toBeTruthy();
    const back = screen.getByRole("link", { name: "Back to chat" });
    expect(back.getAttribute("href")).toBe("/chat");
    expect(screen.queryByText("the queue form")).toBeNull();
  });

  it("draws the page for an administrator, and nothing while it is still asking who you are", () => {
    roles = ["admin"];
    show("/automations/queue", <p>the queue form</p>);
    expect(screen.getByText("the queue form")).toBeTruthy();
    cleanup();
    loading = true;
    show("/automations/queue", <p>the queue form</p>);
    expect(screen.queryByText("the queue form")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Only an administrator can open this" })).toBeNull();
  });

  it("is on every page the server keeps for administrators, keyed on the path", () => {
    expect(ADMIN_ONLY_PAGES.length).toBeGreaterThanOrEqual(4);
    for (const page of ADMIN_ONLY_PAGES) {
      const matched = matchRoutes(routes, page.path);
      expect(matched, `${page.path} matches no route`).toBeTruthy();
      const chain = (matched ?? []).map((match) => match.route.element as ReactElement | undefined);
      // A route's element is the guard itself, or the Developer branch's own (it sends a
      // person to their own settings, as docs/accounts.md says).
      const guarded = chain.some((element) => element?.type === RequireAdminPage || (page.how === "redirect" && element?.type === RequireAdmin));
      expect(guarded || page.how === "inside", `${page.path} has no administrator guard`).toBe(true);
    }
  });

  it("guards no page that is not listed", () => {
    const listed = new Set(ADMIN_ONLY_PAGES.map((page) => page.path));
    const found: string[] = [];
    const walk = (list: typeof routes, prefix: string) => {
      for (const route of list) {
        const path = route.path ? `${prefix}/${route.path}`.replace(/\/+/g, "/") : prefix;
        if ((route.element as ReactElement | undefined)?.type === RequireAdminPage) found.push(path);
        if (route.children) walk(route.children, path);
      }
    };
    walk(routes, "");
    const whole = ADMIN_ONLY_PAGES.filter((page) => page.how === "page").map((page) => page.path);
    expect(listed.size).toBe(ADMIN_ONLY_PAGES.length);
    expect(found.sort()).toEqual(whole.sort());
  });
});
