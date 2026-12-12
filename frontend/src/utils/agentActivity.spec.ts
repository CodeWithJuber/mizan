import { describe, expect, it } from "vitest";
import { allowedLabel, reduceActivity, emptyActivity, toolLabel, type ToolCall } from "./agentActivity";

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
    expect(allowedLabel("mcp__github__create_issue")).toBe("Github: create issue");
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

describe("a text's or a call's card", () => {
  const words = "On my way home\n- Alice Khan, sent with MIZAN. Reply STOP to opt out.";

  it("keeps the number, every word as sent and the price of a text, and that it is always asked", () => {
    const state = reduceActivity(emptyActivity(), {
      type: "approval_request", approval_id: "p1", tool: "send_sms", input: { to: "Mum", text: "On my way home" },
      always_asks: true,
      preview: { kind: "phone_text", to: "+44 7700 900123", name: "Mum", text: words, segments: 1, encoding: "GSM-7", cost_usd: 0.0083 },
    });
    const [asked] = state.approvals;
    expect(asked.phone).toEqual({
      kind: "phone_text", to: "+44 7700 900123", name: "Mum", text: words, segments: 1, encoding: "GSM-7", costUsd: 0.0083,
    });
    expect(asked.preview).toBeUndefined();
    expect(asked.alwaysAsks).toBe(true);
  });

  it("keeps what a call says first, its script, its questions, its length and its most cost", () => {
    const state = reduceActivity(emptyActivity(), {
      type: "approval_request", approval_id: "p2", tool: "place_call", always_asks: true,
      preview: {
        kind: "phone_call", to: "+44 7700 900456", name: "", disclosure: "This is an AI assistant calling for Alice.",
        script: "Are you open on Sunday?", questions: ["What time do you open?", 7, "Can I book?"], language: "en-GB",
        max_minutes: 5, minute_usd: 0.014, max_cost_usd: 0.07,
      },
    });
    expect(state.approvals[0].phone).toEqual({
      kind: "phone_call", to: "+44 7700 900456", name: "", disclosure: "This is an AI assistant calling for Alice.",
      script: "Are you open on Sunday?", questions: ["What time do you open?", "Can I book?"], language: "en-GB",
      maxMinutes: 5, minuteUsd: 0.014, maxCostUsd: 0.07,
    });
  });

  it("drops a phone card with no number, and an always flag that is not true", () => {
    const state = reduceActivity(emptyActivity(), {
      type: "approval_request", approval_id: "p3", tool: "send_sms", always_asks: "yes",
      preview: { kind: "phone_text", to: "", text: "hi", segments: 1, cost_usd: 0.0083 },
    });
    expect(state.approvals[0].phone).toBeUndefined();
    expect(state.approvals[0].alwaysAsks).toBeUndefined();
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

// Every tool name the backend registers, read from the registry on 8 Dec 2026 (BaseAgent and
// the specialised agents' tool tables, every built-in skill's tools, the discovery tool, and
// the research team's "Research" step):
//   PYTHONPATH=backend:. python3 -c "from agents.specialized import create_agent; …"
// (create_agent(kind).tools for super/browser/research/code/communication, plus
// SkillRegistry().load_builtin_skills() → get_all_tools()). A new tool must get a phrase here.
const REGISTERED = [
  "activate_skill", "analyze_csv", "analyze_json", "analyze_text", "arxiv_search", "bash", "browse_url",
  "calendar_add_event", "calendar_read", "check_email", "click_element", "cloud_api_call", "cloud_api_chain",
  "cloud_check_health", "cloud_docker_build", "cloud_docker_list", "cloud_docker_run", "cloud_docker_stop",
  "cloud_git_clone", "cloud_git_commit", "cloud_git_push", "cloud_git_status", "cloud_list_services",
  "cloud_register_service", "cloud_vault_delete", "cloud_vault_list", "cloud_vault_store", "compact_context",
  "create_agent", "delegate_task", "disambiguate_sense", "extract_content", "fact_check", "fill_form",
  "generate_code", "generate_report", "git_operation", "hf_files", "hf_import", "hf_preview", "hf_repos",
  "http_get", "http_post", "install_package", "linode_api", "linode_create", "linode_delete", "linode_get",
  "linode_list", "linode_list_regions", "linode_list_types", "linode_reboot", "linode_reset_password",
  "linode_set_token", "lint_code", "list_files", "majlis_broadcast", "majlis_create_halaqah", "majlis_delegate",
  "majlis_discover", "majlis_heartbeat", "majlis_join_halaqah", "majlis_leaderboard", "majlis_message",
  "majlis_moltbook_audit", "majlis_moltbook_import", "majlis_moltbook_link", "majlis_moltbook_receive",
  "majlis_moltbook_send", "majlis_moltbook_status", "majlis_moltbook_unlink", "majlis_profile", "majlis_rate",
  "majlis_register", "majlis_search_knowledge", "majlis_share_knowledge", "mizan_context_resolve",
  "mizan_discover_tools", "mizan_research_search", "navigate", "notebook_add_cell", "notebook_create",
  "notebook_delete", "notebook_execute_all", "notebook_execute_cell", "notebook_export", "notebook_get",
  "notebook_list", "notebook_update_cell", "python_exec", "query_knowledge", "read_file", "read_result",
  "read_skill_file", "recall_memory", "record_decision", "run_tests", "search_web", "security_history",
  "security_report", "security_scan_code", "security_scan_config", "security_scan_deps", "security_scan_docker",
  "security_scan_full", "security_scan_secrets", "send_notification", "send_webhook", "shahid_read",
  "shahid_submit", "skill_write", "ssh_check_server", "ssh_copy_id", "ssh_download", "ssh_exec",
  "ssh_exec_script", "ssh_keygen", "ssh_list_servers", "ssh_register_server", "ssh_upload", "subtask",
  "suq_clawhub_approve", "suq_clawhub_audit", "suq_clawhub_import", "suq_clawhub_quarantine",
  "suq_clawhub_reject", "suq_clawhub_search", "suq_clawhub_status", "suq_install", "suq_installed", "suq_list",
  "suq_publish", "suq_rate", "suq_scan", "suq_search", "suq_uninstall", "suq_verify", "synthesize_sources",
  "take_screenshot", "todo_add", "todo_write", "wahy_activate", "wahy_create", "wahy_deactivate", "wahy_hooks",
  "wahy_info", "wahy_install", "wahy_list", "wahy_openclaw_approve", "wahy_openclaw_audit",
  "wahy_openclaw_import", "wahy_openclaw_quarantine", "wahy_openclaw_status", "wahy_reload", "wahy_uninstall",
  "wahy_verify", "web_browse", "web_search", "workspace_artifact", "workspace_checkpoint", "workspace_create",
  "workspace_diff", "workspace_docs_check", "workspace_edit", "workspace_git", "workspace_glob",
  "workspace_grep", "workspace_hardware", "workspace_impact", "workspace_list", "workspace_lsp",
  "workspace_pull_request", "workspace_read", "workspace_run", "workspace_sandbox", "workspace_tree",
  "workspace_verify", "workspace_write", "write_file", "Research",
];

const call = (name: string, input: unknown = {}): ToolCall => ({ callId: "c", name, input, status: "running" });

describe("toolLabel: a plain verb phrase for every tool", () => {
  it.each(REGISTERED)("%s reads as words, not its id", (name) => {
    const bare = toolLabel(call(name));
    expect(bare).not.toBe(name);
    expect(bare).not.toMatch(/_/);
    expect(bare).toMatch(/^[A-Z]/);
    expect(bare).toMatch(/^\S+ing\b|^[A-Z][^:]*: /); // a verb in -ing, or "<Service>: …"
  });

  it("names what the step works on", () => {
    expect(toolLabel(call("quran_search", { query: "sabr" }))).toBe("Searching the Quran for 'sabr'");
    // A research angle's objective is a sentence of its own, so it follows a colon.
    expect(toolLabel(call("Research", { query: "Running costs of heat pumps", angle: "angle-1" })))
      .toBe("Researching: Running costs of heat pumps");
    expect(toolLabel(call("workspace_edit", { path: "a.py" }))).toBe("Editing a.py");
    expect(toolLabel(call("run_tests"))).toBe("Running the tests");
    expect(toolLabel(call("web_search", { query: "prayer times" }))).toBe("Searching the web for 'prayer times'");
    expect(toolLabel(call("workspace_run", { command: "npm test" }))).toBe("Running npm test");
    expect(toolLabel(call("web_browse", { url: "https://example.com/a" }))).toBe("Opening example.com/a");
    expect(toolLabel(call("workspace_read"))).toBe("Reading a file");
  });

  it("takes the path a finished step reported", () => {
    expect(toolLabel({ ...call("workspace_write"), path: "src/App.tsx", status: "done" })).toBe("Writing src/App.tsx");
  });

  it("shortens a long detail", () => {
    const label = toolLabel(call("workspace_run", { command: "x".repeat(200) }));
    expect(label.length).toBeLessThanOrEqual(90);
    expect(label.endsWith("…")).toBe(true);
  });

  it("reads a connector tool as its server and the tool in words", () => {
    expect(toolLabel(call("mcp__github__list_issues"))).toBe("Github: list issues");
    expect(toolLabel(call("mcp__my_notes__resources_read"))).toBe("My notes: resources read");
  });

  it("falls back to a humanised name for a tool it does not know, never the raw id", () => {
    expect(toolLabel(call("frobnicate_widget_v2"))).toBe("Frobnicate widget v2");
    expect(toolLabel(call(""))).toBe("A step");
  });
});

describe("approval scope", () => {
  it("keeps where a change happens and whether it can be undone", () => {
    const state = reduceActivity(emptyActivity(), {
      type: "approval_request", approval_id: "s1", tool: "workspace_write", input: { path: "a.py" },
      scope: { where: { kind: "project", name: "todo-app" }, undo: "checkpoint" },
    });
    expect(state.approvals[0].scope).toEqual({ where: { kind: "project", name: "todo-app" }, undo: "checkpoint" });
  });

  it("keeps a command that runs on the server itself, which names no project", () => {
    const state = reduceActivity(emptyActivity(), {
      type: "approval_request", approval_id: "s3", tool: "bash", input: { command: "ls" },
      scope: { where: { kind: "server" }, undo: "none" },
    });
    expect(state.approvals[0].scope).toEqual({ where: { kind: "server" }, undo: "none" });
  });

  it("keeps a command that runs in the person's own Scratch project", () => {
    const state = reduceActivity(emptyActivity(), {
      type: "approval_request", approval_id: "s4", tool: "bash", input: { command: "ls" },
      scope: { where: { kind: "scratch" } },
    });
    expect(state.approvals[0].scope).toEqual({ where: { kind: "scratch" } });
  });

  it("keeps what the server says it cut from the request, and only what it can read", () => {
    const state = reduceActivity(emptyActivity(), {
      type: "approval_request", approval_id: "c1", tool: "python_exec", input: { code: "x" },
      cut: [{ at: "input.code", more: 7232 }, { at: "input.env", more: -3 }, { at: 4, more: 9 }, "nothing"],
    });
    expect(state.approvals[0].cut).toEqual([{ at: "input.code", more: 7232 }]);
    const none = reduceActivity(emptyActivity(), { type: "approval_request", approval_id: "c2", tool: "bash" });
    expect(none.approvals[0].cut).toBeUndefined();
  });

  it("drops a scope it cannot read", () => {
    const state = reduceActivity(emptyActivity(), {
      type: "approval_request", approval_id: "s2", tool: "http_post",
      scope: { where: { kind: "moon", name: 3 }, undo: "maybe" },
    });
    expect(state.approvals[0].scope).toEqual({});
  });
});

describe("a project the run made", () => {
  it("keeps its id and name for the chat's 'Created project' line", () => {
    const state = reduceActivity(emptyActivity(), { type: "project_created", workspace_id: "ws-1", name: "todo-app 2" });
    expect(state.project).toEqual({ id: "ws-1", name: "todo-app 2" });
  });

  it("ignores an event without a project id, and names an unnamed one", () => {
    expect(reduceActivity(emptyActivity(), { type: "project_created", name: "x" }).project).toBeUndefined();
    expect(reduceActivity(emptyActivity(), { type: "project_created", workspace_id: "ws-2" }).project)
      .toEqual({ id: "ws-2", name: "a new project" });
  });
});
