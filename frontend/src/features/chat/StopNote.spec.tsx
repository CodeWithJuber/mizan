import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { StopNote } from "./StopNote";
import { emptyActivity, type ToolCall } from "../../utils/agentActivity";
import type { ChatMessage } from "../../types";

const call = (index: number, name: string, input: Record<string, unknown>, status: ToolCall["status"] = "done"): ToolCall => ({
  callId: `c${index}`, name, input, status,
});

const stopped = (tools: ToolCall[], extra: Partial<ChatMessage> = {}): ChatMessage => ({
  id: 1, role: "assistant", content: "", ts: "2026-12-11T10:00:00Z", stopped: true,
  activity: { ...emptyActivity(), tools }, ...extra,
});

const rewindPoint = { workspace_id: "ws-1", id: "cp-1" };

describe("StopNote: what a stopped run had already done", () => {
  afterEach(cleanup);

  it("says a command still running at Stop may have partly run, never that nothing changed", () => {
    const onRewind = vi.fn();
    render(
      <StopNote
        msg={stopped([call(1, "workspace_read", { path: "a.py" }), call(2, "bash", { command: "npm install" }, "running")])}
        rewindPoint={rewindPoint}
        onRewind={onRewind}
      />,
    );
    expect(screen.getByText("A command was still running when you stopped; it may have partly run.")).toBeTruthy();
    expect(screen.queryByText("Nothing was changed.")).toBeNull();
    // Rewind still puts the project's files back to before the message.
    fireEvent.click(screen.getByRole("button", { name: "Rewind these changes" }));
    expect(onRewind).toHaveBeenCalledWith(rewindPoint);
  });

  it("names what it did outside the project's files, which Rewind cannot undo", () => {
    render(
      <StopNote
        msg={stopped([
          call(1, "http_post", { url: "https://api.example.com/items" }),
          call(2, "mcp__github__create_issue", { title: "x" }),
          call(3, "workspace_pull_request", { title: "Fix" }),
          call(4, "workspace_create", { name: "shop" }),
        ])}
        rewindPoint={rewindPoint}
        onRewind={() => undefined}
      />,
    );
    const note = screen.getByRole("status").textContent ?? "";
    expect(note).toContain("Rewind cannot undo");
    expect(note).toContain("api.example.com");
    expect(note).toContain("Github: create issue");
    expect(note).toContain("pull request");
    expect(note).toContain("shop");
    expect(note).not.toContain("Nothing was changed.");
    // Rewind cannot take any of these back, so it is not offered for them.
    expect(screen.queryByRole("button", { name: "Rewind these changes" })).toBeNull();
  });

  it("counts a sandbox command as a command it ran", () => {
    render(<StopNote msg={stopped([call(1, "workspace_sandbox", { action: "serve", command: "npm run dev" })])} />);
    expect(screen.getByText("It had already run 1 command.")).toBeTruthy();
  });

  it("says nothing was changed only when every step only read", () => {
    render(
      <StopNote
        msg={stopped([
          call(1, "workspace_read", { path: "a.py" }),
          call(2, "web_search", { query: "x" }),
          call(3, "workspace_git", { action: "status" }),
          call(4, "quran_text", { reference: "2:255" }),
          call(5, "subtask", { profile: "explore", task: "look" }),
        ])}
      />,
    );
    expect(screen.getByText("Nothing was changed.")).toBeTruthy();
  });

  it("says a step that failed may have done part of its work", () => {
    render(<StopNote msg={stopped([call(1, "bash", { command: "make deploy" }, "failed")])} />);
    expect(screen.queryByText("Nothing was changed.")).toBeNull();
    expect(screen.getByRole("status").textContent).toContain("may have done part of its work");
  });

  it("words an interruption as an interruption", () => {
    render(<StopNote msg={stopped([call(1, "workspace_run", { command: "npm test" }, "running")], { stopped: false, interrupted: true })} />);
    expect(screen.getByText("A command was still running when the run was interrupted; it may have partly run.")).toBeTruthy();
  });
});
