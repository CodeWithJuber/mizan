import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { ApprovalPrompt, RunTimeline } from "./RunTimeline";
import { emptyActivity, type AgentActivity, type ApprovalRequest, type ToolCall } from "../../utils/agentActivity";

const live = { startedAt: Date.now() };

function activity(extra: Partial<AgentActivity>): AgentActivity {
  return { ...emptyActivity(), ...extra };
}

const step = (index: number, status: ToolCall["status"] = "done"): ToolCall => ({
  callId: `c${index}`, name: "workspace_read", input: { path: `f${index}.py` }, status,
});

const ask = (extra: Partial<ApprovalRequest> = {}): ApprovalRequest => ({
  approvalId: "a1", tool: "workspace_write", input: { path: "src/Todo.jsx" }, category: "edit", reason: "", ...extra,
});

describe("RunTimeline's live status line", () => {
  afterEach(cleanup);

  it("shows the newest note the model wrote while it thinks between tools", () => {
    render(<RunTimeline progress={live} awaitingText activity={activity({ notes: ["Found the bug.", "Fixing the import next."] })} />);
    expect(screen.getAllByText("Fixing the import next.").length).toBeGreaterThan(0);
    expect(screen.queryByText("Found the bug.")).toBeNull();
  });

  it("names a running tool in words before an older note", () => {
    render(
      <RunTimeline
        progress={live}
        awaitingText
        activity={activity({ notes: ["Reading the config next."], tools: [step(1, "running")] })}
      />,
    );
    expect(screen.getByRole("button", { name: /^Reading f1\.py/ })).toBeTruthy();
  });

  it("says it waits for the person with a still icon, never the busy spinner or a shimmer", () => {
    const { container } = render(
      <RunTimeline progress={live} activity={activity({ notes: ["Writing the file next."], approvals: [ask()] })} />,
    );
    const status = screen.getByRole("status");
    expect(status.textContent).toBe("Waiting for your approval");
    expect(status.getAttribute("aria-live")).toBe("polite");
    expect(container.querySelector(".animate-spin")).toBeNull();
    expect(container.querySelector(".shimmer-text")).toBeNull();
  });

  it("says it waits for an answer to a question the same way", () => {
    const { container } = render(
      <RunTimeline progress={live} activity={activity({ elicitations: [{ id: "q1", server: "MIZAN", message: "Which?", schema: null }] })} />,
    );
    expect(screen.getByRole("status").textContent).toBe("Waiting for your answer");
    expect(container.querySelector(".animate-spin")).toBeNull();
  });
});

describe("RunTimeline while a run works and after it ends", () => {
  afterEach(cleanup);

  it("is open while the run is live, showing the last 5 steps with Show all", () => {
    render(<RunTimeline progress={live} activity={activity({ tools: [1, 2, 3, 4, 5, 6, 7].map((n) => step(n)) })} />);
    expect(screen.getByText("Reading f7.py")).toBeTruthy();
    expect(screen.getByText("Reading f3.py")).toBeTruthy();
    expect(screen.queryByText("Reading f2.py")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show all 7 steps" }));
    expect(screen.getByText("Reading f1.py")).toBeTruthy();
  });

  it("folds when the run ends and opens again on a click", () => {
    render(<RunTimeline outcome="done" activity={activity({ tools: [step(1)] })} />);
    expect(screen.queryByText("Reading f1.py")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Done · 1 step/ }));
    expect(screen.getByText("Reading f1.py")).toBeTruthy();
  });

  it("keeps the to-do list outside the fold", () => {
    render(
      <RunTimeline
        outcome="done"
        activity={activity({ tools: [step(1)], todos: [{ content: "Write the tests", status: "completed" }, { content: "Ship it", status: "pending" }] })}
      />,
    );
    expect(screen.getByText("Ship it")).toBeTruthy();
    expect(screen.queryByText("Reading f1.py")).toBeNull();
  });

  it("keeps the model's progress notes: live in the status line, then in the fold", () => {
    render(<RunTimeline progress={live} activity={activity({ tools: [step(1)], notes: ["Found the bug."] })} />);
    expect(screen.getByText("Found the bug.")).toBeTruthy();
    cleanup();
    render(<RunTimeline outcome="done" activity={activity({ tools: [step(1)], notes: ["Found the bug."] })} />);
    fireEvent.click(screen.getByRole("button", { name: /^Done/ }));
    expect(screen.getByText("Found the bug.")).toBeTruthy();
  });

  it.each([
    ["stopped", "Stopped by you"],
    ["interrupted", "Interrupted"],
    ["failed", "Failed"],
    ["review", "Needs your review"],
    ["incomplete", "Incomplete"],
  ] as const)("ends %s with its own words and no check mark", (outcome, words) => {
    render(<RunTimeline outcome={outcome} activity={activity({ tools: [step(1)] })} />);
    const head = screen.getByRole("button", { name: new RegExp(`^${words} · 1 step`) });
    expect(within(head).queryByLabelText("done")).toBeNull();
  });

  it("shows the check mark only for Done", () => {
    render(<RunTimeline outcome="done" activity={activity({ tools: [step(1)] })} />);
    expect(within(screen.getByRole("button", { name: /^Done/ })).getByLabelText("done")).toBeTruthy();
  });
});

describe("the approval card", () => {
  afterEach(cleanup);

  it("says what, where and whether it can be undone, in words", () => {
    render(
      <ul>
        <ApprovalPrompt
          approval={ask({ scope: { where: { kind: "project", name: "todo-app" }, undo: "checkpoint" } })}
          onDecision={() => undefined}
        />
      </ul>,
    );
    const card = screen.getByRole("alert");
    expect(within(card).getByText("Write src/Todo.jsx")).toBeTruthy();
    expect(within(card).getByText(/In the project todo-app/)).toBeTruthy();
    expect(within(card).getByText(/Rewind puts the project's files back/)).toBeTruthy();
  });

  it("says plainly when an action cannot be taken back", () => {
    render(
      <ul>
        <ApprovalPrompt
          approval={ask({ tool: "http_post", input: { url: "https://api.example.com/x" }, scope: { where: { kind: "host", name: "api.example.com" }, undo: "none" } })}
          onDecision={() => undefined}
        />
      </ul>,
    );
    expect(screen.getByText(/On api\.example\.com/)).toBeTruthy();
    expect(screen.getByText("MIZAN cannot take this back.")).toBeTruthy();
  });

  it("allows and denies with one click each, and can stop the run", () => {
    const onDecision = vi.fn();
    const onStop = vi.fn();
    const { unmount } = render(<ul><ApprovalPrompt approval={ask()} onDecision={onDecision} onStop={onStop} /></ul>);
    fireEvent.click(screen.getByRole("button", { name: "Deny" }));
    expect(onDecision).toHaveBeenCalledWith("a1", "deny", "");
    unmount();
    render(<ul><ApprovalPrompt approval={ask()} onDecision={onDecision} onStop={onStop} /></ul>);
    fireEvent.click(screen.getByRole("button", { name: "Allow" }));
    expect(onDecision).toHaveBeenCalledWith("a1", "allow", undefined);
    fireEvent.click(screen.getByRole("button", { name: "Stop the run" }));
    expect(onStop).toHaveBeenCalled();
  });

  it("keeps the exact parameters in a fold", () => {
    render(<ul><ApprovalPrompt approval={ask()} onDecision={() => undefined} /></ul>);
    expect(screen.getByText("Exact parameters")).toBeTruthy();
    expect(screen.queryByText("Details")).toBeNull();
  });
});

describe("RunTimeline's project line", () => {
  afterEach(cleanup);

  it("says which project the run made and opens it beside this chat", () => {
    render(
      <MemoryRouter>
        <RunTimeline chatId="session_1" activity={activity({ project: { id: "ws-1", name: "todo-app 2" } })} />
      </MemoryRouter>,
    );
    expect(screen.getByText("Created project todo-app 2")).toBeTruthy();
    const open = screen.getByRole("link", { name: "Open todo-app 2" });
    expect(open.getAttribute("href")).toBe("/code/ws-1?chat=session_1");
  });

  it("shows the line while the run still works", () => {
    render(
      <MemoryRouter>
        <RunTimeline progress={live} activity={activity({ project: { id: "ws-1", name: "shop" } })} />
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Open shop" }).getAttribute("href")).toBe("/code/ws-1");
  });
});
