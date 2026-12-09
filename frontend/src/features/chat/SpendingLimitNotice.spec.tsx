import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { SpendingLimitNotice } from "./SpendingLimitNotice";

afterEach(cleanup);

describe("the spending-limit message", () => {
  it("links to Settings → Spending", () => {
    render(
      <MemoryRouter>
        <SpendingLimitNotice error={{ code: "budget_exhausted", message: "Your daily model budget is used up.", scope: "person" }} />
      </MemoryRouter>,
    );
    expect(screen.getByRole("status").textContent).toContain("Your daily model budget is used up.");
    const link = screen.getByRole("link", { name: "Settings → Spending" });
    expect(link.getAttribute("href")).toBe("/settings/spending");
  });
});
