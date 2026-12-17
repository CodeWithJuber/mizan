import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

import NeedsYouPanel from "./NeedsYouPanel";

const empty = {
  needs_you: false,
  counts: { pending_approvals: 0, cap_alerts: 0, blocked_runs: 0, unverified_claims: 0 },
  pending_approvals: [],
  cap_alerts: [],
  blocked_runs: [],
  unverified_claims: [],
  uncertainty: {
    counts: { verified: 0, "from-earlier": 0, "could-not-verify": 0, contested: 0 },
    total: 0,
    state: "no-claims",
    what_would_change_my_mind: [],
  },
};

const busy = {
  needs_you: true,
  counts: { pending_approvals: 1, cap_alerts: 1, blocked_runs: 1, unverified_claims: 1 },
  pending_approvals: [
    { run_id: "run-held", tool: "send_email", tool_class: "external", reason: "always ask" },
  ],
  cap_alerts: [
    { window: "daily", alert: "warning_80", cap_usd: 1, spent_usd: 0.85, hard_cap: false },
  ],
  blocked_runs: [{ run_id: "run-held", reason: "waiting on your approval" }],
  unverified_claims: [{ claim_id: "c1", run_id: "run-held", text: "Unverified thing.", tag: "could-not-verify" }],
  uncertainty: {
    counts: { verified: 2, "from-earlier": 1, "could-not-verify": 1, contested: 1 },
    total: 5,
    state: "contested",
    what_would_change_my_mind: [
      { claim_text: "Unverified thing.", state: "could-not-verify", needed: "pinned evidence" },
    ],
  },
};

function apiWith(data: unknown) {
  return { get: vi.fn(async () => data) } as never;
}

describe("NeedsYouPanel", () => {
  afterEach(() => cleanup());

  it("honest empty state: nothing waiting, next step named", async () => {
    render(<NeedsYouPanel api={apiWith(empty)} />);
    expect(await screen.findByText(/Nothing needs you/)).toBeTruthy();
  });

  it("bundles approvals, cap alert, blocked run, unverified claim", async () => {
    render(<NeedsYouPanel api={apiWith(busy)} />);
    expect(await screen.findByText(/send_email/)).toBeTruthy();
    expect(screen.getByText(/daily cap/)).toBeTruthy();
    expect(screen.getAllByText(/Unverified thing/).length).toBeGreaterThan(0);
  });

  it("uncertainty shown as tag counts, never a confidence percentage", async () => {
    const { container } = render(<NeedsYouPanel api={apiWith(busy)} />);
    await screen.findByText(/send_email/);
    expect(screen.getByText(/2 verified/)).toBeTruthy();
    expect(screen.getByText(/1 contested/)).toBeTruthy();
    expect(container.textContent?.toLowerCase()).not.toContain("confidence");
    expect(container.textContent).not.toContain("%");
  });

  it("load failure shows inline error with retry", async () => {
    const api = { get: vi.fn(async () => { throw new Error("down"); }) } as never;
    render(<NeedsYouPanel api={api} />);
    expect(await screen.findByRole("button", { name: /try again/i })).toBeTruthy();
  });
});
