import {
  emptyActivity, hasActivity, latestNote, pendingApprovals, reduceActivity, toolLabel,
} from "./agentActivity.ts";

let checks = 0;
function check(name: string, condition: boolean) {
  if (!condition) throw new Error(name);
  checks++;
}

let state = emptyActivity();
check("empty state has no activity", !hasActivity(state));
state = reduceActivity(state, { type: "tool_start", call_id: "c1", name: "workspace_edit", input: { path: "src/app.py" } });
state = reduceActivity(state, { type: "tool_start", call_id: "c1", name: "workspace_edit", input: {} });
check("tool start is recorded once", state.tools.length === 1 && state.tools[0].status === "running");
state = reduceActivity(state, { type: "tool_result", call_id: "c1", name: "workspace_edit", ok: true, diff: "+x", duration_ms: 12 });
check("tool result pairs by call id", state.tools[0].status === "done" && state.tools[0].diff === "+x" && state.tools[0].durationMs === 12);
state = reduceActivity(state, { type: "tool_result", call_id: "c2", name: "workspace_run", ok: false, summary: "exit 1" });
check("result without start still appears as failed", state.tools[1].status === "failed" && state.tools[1].summary === "exit 1");
state = reduceActivity(state, { type: "todo", todos: [{ content: "Read", status: "completed" }, { content: "", status: "pending" }, { content: "Fix", status: "weird" }] });
check("todos keep valid items and default status", state.todos.length === 2 && state.todos[1].status === "pending");
state = reduceActivity(state, { type: "approval_request", approval_id: "a1", tool: "workspace_run", input: { command: "pytest" }, category: "execute" });
check("approval pending", pendingApprovals(state).length === 1);
state = reduceActivity(state, { type: "approval_resolved", approval_id: "a1", decision: "allow" });
check("approval resolved", pendingApprovals(state).length === 0 && state.approvals[0].decision === "allow");
state = reduceActivity(state, { type: "skill", name: "web-app-builder" });
state = reduceActivity(state, { type: "skill", name: "web-app-builder" });
check("skills deduplicated", state.skills.length === 1);
check("unknown events ignored", reduceActivity(state, { type: "chat_stream", chunk: "x" }) === state);
let noted = reduceActivity(emptyActivity(), { type: "note", text: "  Reading the config next. " });
noted = reduceActivity(noted, { type: "note", text: "" });
check("a note the model wrote is kept, trimmed, empty ones dropped",
  noted.notes?.length === 1 && latestNote(noted) === "Reading the config next.");
for (let i = 0; i < 30; i++) noted = reduceActivity(noted, { type: "note", text: `n${i}` });
check("only the last 20 notes are kept", noted.notes?.length === 20 && latestNote(noted) === "n29");
check("activity saved before notes reads as none", latestNote(emptyActivity()) === undefined);
check("labels are readable", toolLabel(state.tools[0]) === "Editing src/app.py");
check("connector labels show server and tool", toolLabel({ callId: "x", name: "mcp__github__list_issues", input: {}, status: "done" }) === "Github: list issues");

const previewed = reduceActivity(state, {
  type: "approval_request", approval_id: "a2", tool: "workspace_edit", input: { path: "app.js" }, category: "edit",
  preview: { path: "app.js", diff: "-a\n+b\n", truncated: false, new_file: false },
});
check("an edit prompt keeps the diff it would make",
  previewed.approvals[1].preview?.diff === "-a\n+b\n" && previewed.approvals[1].preview?.newFile === false);
check("a malformed preview is dropped", !reduceActivity(state, {
  type: "approval_request", approval_id: "a3", tool: "workspace_edit", input: {}, category: "edit", preview: { diff: 1 },
}).approvals.slice(-1)[0]?.preview);

console.log(`${checks} agent activity checks passed`);
