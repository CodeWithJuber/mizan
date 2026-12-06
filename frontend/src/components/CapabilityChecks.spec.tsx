import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

import { CapabilityChecks } from "./CapabilityChecks";

describe("CapabilityChecks", () => {
  afterEach(cleanup);

  it("lists each check with a word for pass or fail and its reason", () => {
    render(
      <CapabilityChecks
        result={{
          passed: 1,
          total: 2,
          checks: [
            { id: "a", name: "Satr covers a secret", passed: true, reason: "covered before the model read it" },
            { id: "b", name: "Wara' refuses a package", passed: false, reason: "Wara' is turned off (MIZAN_WARA=off)" },
          ],
        }}
      />,
    );
    expect(screen.getByText("Capability checks")).toBeTruthy();
    expect(screen.getByText("1/2 passed, 1 failed")).toBeTruthy();
    const items = screen.getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0].textContent).toContain("Pass");
    expect(items[0].textContent).toContain("covered before the model read it");
    expect(items[1].textContent).toContain("Fail");
    expect(items[1].textContent).toContain("MIZAN_WARA=off");
  });

  it("says when a run holds no checks and what to do", () => {
    render(<CapabilityChecks result={{ passed: 0, total: 0, checks: [] }} />);
    expect(screen.getByText(/holds no capability checks/)).toBeTruthy();
  });

  it("shows nothing for an older run without the block", () => {
    const { container } = render(<CapabilityChecks />);
    expect(container.textContent).toBe("");
  });
});
