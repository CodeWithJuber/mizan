import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { RunTimeline } from "./RunTimeline";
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
