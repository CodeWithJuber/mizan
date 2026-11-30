// Pure helpers for the MIZAN Standup view: the server address, the status bar's words,
// and the rows the view shows. No VS Code API here, so they are tested with node --test.
"use strict";

const ORDER = ["needs_you", "blocked", "stalled", "working", "waiting", "done", "idle"];
const WORDS = {
  needs_you: "needs you",
  blocked: "blocked",
  waiting: "waiting on a sub-agent",
  working: "working",
  stalled: "stalled",
  done: "done",
  idle: "idle",
};

/** The server's base URL, or an error: https, or http only for this computer. */
function serverUrl(raw) {
  const text = String(raw || "").trim().replace(/\/+$/, "").replace(/\/api$/, "");
  if (!text) return { error: "Set your MIZAN server address (MIZAN: Set server address)." };
  let url;
  try {
    url = new URL(text);
  } catch {
    return { error: "The server address is not a URL." };
  }
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  if (url.protocol !== "https:" && !(url.protocol === "http:" && local)) {
    return { error: "Use https:// (http:// only for localhost): the API key travels with each request." };
  }
  if (url.username || url.password) return { error: "Put no name or password in the address." };
  return { url: `${url.origin}${url.pathname.replace(/\/+$/, "")}` };
}

/** Counts of the person's own live runs and their computer's sessions. */
function counts(data) {
  const found = {};
  const add = (status) => {
    if (status && status !== "done" && status !== "idle") found[status] = (found[status] || 0) + 1;
  };
  for (const run of (data && data.live) || []) if (!run.parent) add(run.status);
  for (const computer of (data && data.external) || []) for (const session of computer.sessions || []) add(session.status);
  return found;
}

/** The status bar's text and whether something needs the person. */
function summary(data) {
  const found = counts(data);
  const shown = ORDER.filter((status) => found[status]);
  if (!shown.length) return { text: "MIZAN: quiet", needsYou: false };
  return {
    text: `MIZAN: ${shown.map((status) => `${found[status]} ${WORDS[status]}`).join(" · ")}`,
    needsYou: Boolean(found.needs_you),
  };
}

function seconds(value) {
  const s = Math.max(0, Math.round(Number(value) || 0));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s`;
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}

/** What the view shows, as plain rows (the webview sets them as text, never as HTML). */
function rows(data) {
  const list = [];
  const live = (data && data.live) || [];
  const byParent = new Map();
  for (const run of live) if (run.parent) byParent.set(run.parent, [...(byParent.get(run.parent) || []), run]);
  const ids = new Set(live.map((run) => run.id));
  for (const run of live.filter((item) => !item.parent || !ids.has(item.parent))) {
    const doing = run.doing ? `${run.doing.tool}${run.doing.about ? ` · ${run.doing.about}` : ""} · ${seconds(run.doing.seconds)}` : "";
    list.push({
      group: "MIZAN",
      title: run.agent,
      status: run.status,
      label: WORDS[run.status] || run.status,
      detail: run.request || "",
      doing,
      session: run.status === "needs_you" && /^[A-Za-z0-9_-]{1,100}$/.test(run.session || "") ? run.session : "",
      children: (byParent.get(run.id) || []).map((child) => `${child.agent} · ${WORDS[child.status] || child.status}`),
    });
  }
  for (const computer of (data && data.external) || []) {
    for (const session of computer.sessions || []) {
      list.push({
        group: computer.machine,
        title: session.source === "codex" ? "Codex" : "Claude Code",
        status: session.status,
        label: WORDS[session.status] || session.status,
        detail: [session.project, session.title].filter(Boolean).join(" · "),
        doing: session.tool ? `${session.tool}${session.about ? ` · ${session.about}` : ""} · ${seconds(session.tool_seconds)}` : "",
        session: "",
        children: session.subagents ? [`${session.subagents} sub-agents, ${session.subagents_live} working`] : [],
      });
    }
  }
  return list.sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status));
}

module.exports = { counts, rows, serverUrl, summary, seconds };
