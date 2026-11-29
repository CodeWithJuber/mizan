import { describe, expect, it } from "vitest";
import { allowedLabel, reduceActivity, emptyActivity } from "./agentActivity";

describe("allowedLabel", () => {
  it("names a tool the person allowed", () => {
    expect(allowedLabel("workspace_edit")).toBe("Edit files");
    expect(allowedLabel("workspace_run")).toBe("Run commands");
  });

  it("names one action of an action tool", () => {
    expect(allowedLabel("workspace_git:commit")).toBe("Git commit");
    expect(allowedLabel("workspace_sandbox:start")).toBe("Sandbox start");
  });

  it("names a kind of command, or the exact command, allowed for a shell tool", () => {
    expect(allowedLabel("workspace_run:^git commit")).toBe("Run commands: git commit …");
    expect(allowedLabel("workspace_run:=rm *.pyc")).toBe("Run commands: rm *.pyc");
    expect(allowedLabel("workspace_run:=./scripts/x.sh a:b")).toBe("Run commands: ./scripts/x.sh a:b");
  });

  it("names a connector tool by its server and tool", () => {
    expect(allowedLabel("mcp__github__create_issue")).toBe("github · create_issue");
  });
});

describe("approval preview", () => {
  it("keeps the new-file and truncated flags of an edit prompt", () => {
    const state = reduceActivity(emptyActivity(), {
      type: "approval_request",
      approval_id: "a1",
      tool: "workspace_write",
      preview: { path: "src/App.tsx", diff: "+x", truncated: true, new_file: true },
    });
    expect(state.approvals[0].preview).toEqual({ path: "src/App.tsx", diff: "+x", truncated: true, newFile: true });
  });

  it("drops a preview without a diff", () => {
    const state = reduceActivity(emptyActivity(), {
      type: "approval_request", approval_id: "a2", tool: "workspace_write", preview: { path: "a" },
    });
    expect(state.approvals[0].preview).toBeUndefined();
  });

  it("keeps a pull request's file list and the fast-allow count", () => {
    const state = reduceActivity(emptyActivity(), {
      type: "approval_request", approval_id: "a3", tool: "workspace_pull_request",
      preview: { path: "acme/shop (pull request)", diff: "A new.py", truncated: false, new_file: false },
      fatigue: { quick_allows: 12 },
    });
    expect(state.approvals[0].preview?.diff).toBe("A new.py");
    expect(state.approvals[0].quickAllows).toBe(12);
  });
});

describe("MIZAN's question before acting", () => {
  it("keeps the kind, the waiting action and what it needs", () => {
    const state = reduceActivity(emptyActivity(), {
      type: "elicitation", id: "q1", kind: "question", server: "MIZAN", tool: "send_email", argument: "to",
      message: "Which address?", schema: { type: "object" },
    });
    expect(state.elicitations[0]).toMatchObject({ kind: "question", tool: "send_email", argument: "to" });
  });

  it("leaves a connector's question as it was", () => {
    const state = reduceActivity(emptyActivity(), { type: "elicitation", id: "e1", server: "github", message: "Repo?" });
    expect(state.elicitations[0].kind).toBeUndefined();
  });
});
