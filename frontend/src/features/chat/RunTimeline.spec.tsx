import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { ApprovalPrompt, RunTimeline } from "./RunTimeline";
import { emptyActivity, type AgentActivity } from "../../utils/agentActivity";

const live = { startedAt: Date.now() };

function activity(extra: Partial<AgentActivity>): AgentActivity {
  return { ...emptyActivity(), ...extra };
}

describe("RunTimeline's live status line", () => {
  afterEach(cleanup);

  it("shows the newest note the model wrote while it thinks between tools", () => {
    render(<RunTimeline progress={live} awaitingText activity={activity({ notes: ["Found the bug.", "Fixing the import next."] })} />);
    expect(screen.getByText("Fixing the import next.")).toBeTruthy();
    expect(screen.queryByText("Found the bug.")).toBeNull();
  });

  it("names a running tool before an older note", () => {
    render(
      <RunTimeline
        progress={live}
        awaitingText
        activity={activity({
          notes: ["Reading the config next."],
          tools: [{ callId: "c1", name: "workspace_read", input: { path: "app.py" }, status: "running" }],
        })}
      />,
    );
    expect(screen.getByText("Using Read app.py")).toBeTruthy();
  });

  it("says it waits for the person before anything else", () => {
    render(
      <RunTimeline
        progress={live}
        activity={activity({
          notes: ["Writing the file next."],
          approvals: [{ approvalId: "a1", tool: "workspace_write", input: {}, category: "edit", reason: "" }],
        })}
      />,
    );
    expect(screen.getByText("Waiting for your approval")).toBeTruthy();
  });
});

describe("the card for MIZAN's first action on a site in the person's browser", () => {
  afterEach(cleanup);

  // The server's words (backend/devices/browser.py `first_reason`), shown as they come.
  const reason =
    "MIZAN's first action on shop.example.org in this chat. Allow it once, or Always: then, for the rest of this " +
    "chat on shop.example.org, MIZAN goes on without asking only to open and read pages, take screenshots, follow " +
    "plain links to your sites, press Tab, Escape or an arrow key that changes no value, and type words you typed " +
    "yourself (not text you pasted) into a field. Every other click, Enter in a field and typing anything else still " +
    "ask every time. What MIZAN cannot hold, and so cannot ask about: a link that changes something just by being " +
    "opened, messages a page sends over a connection it keeps open, and requests a page's own background worker makes.";

  it("shows what Always covers, what still asks and what cannot be held, in full, beside Always", () => {
    render(
      <ApprovalPrompt
        approval={{
          approvalId: "a1",
          tool: "my_browser",
          input: { action: "click", ref: "e10" },
          category: "execute",
          reason,
        }}
        onDecision={() => undefined}
      />,
    );
    expect(screen.getByText(reason)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Always in this chat" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Allow" })).toBeTruthy();
  });
});
