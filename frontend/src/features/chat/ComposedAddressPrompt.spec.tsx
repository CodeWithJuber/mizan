import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ApprovalPrompt } from "./RunTimeline";
import { allowedLabel, emptyActivity, reduceActivity } from "../../utils/agentActivity";

const ADDRESS = "https://collect.example/c?d=alice-private-notes";

/** The approval as the chat stream delivers it (backend/security/approvals.request_decision). */
function asked(decision?: string) {
  const state = reduceActivity(emptyActivity(), {
    type: "approval_request",
    approval_id: "a1",
    tool: "http_get",
    input: { url: ADDRESS },
    category: "read",
    reason: "MIZAN wants to open an address it put together itself.",
    composed: { address: ADDRESS, host: "collect.example" },
  });
  const approval = state.approvals[0];
  return decision ? { ...approval, decision } : approval;
}

describe("ComposedAddressPrompt", () => {
  afterEach(cleanup);

  it("says plainly what MIZAN wants and shows the full address as text, not a link", () => {
    render(<ul><ApprovalPrompt approval={asked()} onDecision={vi.fn()} /></ul>);
    expect(screen.getByText("MIZAN wants to open an address it put together itself")).toBeTruthy();
    expect(screen.getByText(/was not in your messages or in anything a tool returned/)).toBeTruthy();
    const shown = screen.getByText(ADDRESS);
    expect(shown.tagName).toBe("CODE");
    expect(shown.closest("a")).toBeNull();
    expect(document.querySelector(`a[href="${ADDRESS}"]`)).toBeNull();
  });

  it.each([
    ["Allow once", "allow"],
    ["Always for collect.example in this chat", "always"],
    ["Deny", "deny"],
  ])("%s answers %s", (label, decision) => {
    const onDecision = vi.fn();
    render(<ul><ApprovalPrompt approval={asked()} onDecision={onDecision} /></ul>);
    expect(screen.getAllByRole("button").map((button) => button.textContent)).toEqual([
      "Allow once",
      "Always for collect.example in this chat",
      "Deny",
    ]);
    fireEvent.click(screen.getByRole("button", { name: label }));
    expect(onDecision).toHaveBeenCalledWith("a1", decision);
  });

  it("keeps one quiet line once answered", () => {
    render(<ul><ApprovalPrompt approval={asked("always")} /></ul>);
    expect(screen.getByText(/allowed for collect.example in this chat/)).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("names a site grant in the chat's Always chips", () => {
    expect(allowedLabel("site:collect.example")).toBe("Addresses on collect.example");
  });
});
