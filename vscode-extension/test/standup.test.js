"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { rows, serverUrl, summary, seconds } = require("../standup");

const data = {
  live: [
    { id: "r1", parent: null, agent: "Coder", status: "needs_you", session: "chat-1", request: "Deploy", doing: { tool: "bash", about: "npm", seconds: 42 } },
    { id: "r2", parent: null, agent: "Lead", status: "waiting", doing: { tool: "subtask", seconds: 5 } },
    { id: "r3", parent: "r2", agent: "Explorer", status: "working", doing: null },
    { id: "r4", parent: null, agent: "Writer", status: "done", doing: null },
  ],
  external: [{ machine: "laptop", sessions: [{ source: "codex", status: "stalled", project: "shop", title: "", tool: "exec_command", about: "", tool_seconds: 130, subagents: 0, subagents_live: 0 }] }],
};

test("the server address must be https, or http for this computer only", () => {
  assert.deepEqual(serverUrl("https://mizan.example.com/api/"), { url: "https://mizan.example.com" });
  assert.deepEqual(serverUrl("http://localhost:8000"), { url: "http://localhost:8000" });
  assert.ok(serverUrl("http://mizan.example.com").error);
  assert.ok(serverUrl("https://user:pw@mizan.example.com").error);
  assert.ok(serverUrl("javascript:alert(1)").error);
  assert.ok(serverUrl("").error);
});

test("the status bar counts what is live and says when something needs you", () => {
  assert.deepEqual(summary(data), { text: "MIZAN: 1 needs you · 1 stalled · 1 waiting on a sub-agent", needsYou: true });
  assert.deepEqual(summary({ live: [], external: [] }), { text: "MIZAN: quiet", needsYou: false });
  assert.deepEqual(summary(null), { text: "MIZAN: quiet", needsYou: false });
});

test("rows put what needs you first, sub-agents under their callers, computers by name", () => {
  const list = rows(data);
  assert.equal(list[0].title, "Coder");
  assert.equal(list[0].session, "chat-1");
  assert.equal(list[0].doing, "bash · npm · 42s");
  const lead = list.find((row) => row.title === "Lead");
  assert.deepEqual(lead.children, ["Explorer · working"]);
  assert.equal(list.find((row) => row.title === "Codex").group, "laptop");
  assert.ok(!list.some((row) => row.title === "Explorer")); // shown under Lead only
});

test("a chat id that is not plain is never linked", () => {
  const odd = { live: [{ id: "x", parent: null, agent: "A", status: "needs_you", session: "../../evil" }] };
  assert.equal(rows(odd)[0].session, "");
});

test("durations read plainly", () => {
  assert.equal(seconds(5), "5s");
  assert.equal(seconds(125), "2m 5s");
  assert.equal(seconds(3700), "1h 1m");
  assert.equal(seconds(-3), "0s");
});
