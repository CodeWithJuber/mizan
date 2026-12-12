/** Live agent activity for one chat run: tool calls, todo list, approvals, questions from connectors, skills. */

export type ToolCallStatus = "running" | "done" | "failed";

export interface ToolCall {
  callId: string;
  name: string;
  input: unknown;
  status: ToolCallStatus;
  summary?: string;
  diff?: string;
  path?: string;
  durationMs?: number;
}

export type TodoStatus = "pending" | "in_progress" | "completed";

export interface TodoItem {
  content: string;
  status: TodoStatus;
}

export interface ApprovalRequest {
  approvalId: string;
  tool: string;
  input: unknown;
  category: string;
  reason: string;
  decision?: string;
  /** The diff a project edit or write would make, sent with the prompt. */
  preview?: { path: string; diff: string; truncated: boolean; newFile: boolean };
  /** A text's or a call's card (send_sms, place_call): the number, every word, the price. */
  phone?: PhonePreview;
  /** Asked every time, in every mode (a text, a call, a pull request…): no "Always". */
  alwaysAsks?: boolean;
  /** Approval fatigue: allows in a row given within seconds (only sent from 10 on). */
  quickAllows?: number;
  /** Where the action happens and whether it can be taken back (sent by the server). */
  scope?: ApprovalScope;
  /** What the server left out of the request before it reached the page (a value longer
   *  than one event carries), so the card says so instead of cutting silently. */
  cut?: CutAt[];
  /** An address the model put together itself after the run read outside text (sent by
   *  the server's composed-address rule): the card shows it as text and offers the host. */
  composed?: ComposedAddress;
}

/** The address a composed-address prompt is about, and the host "Always" would cover. */
export interface ComposedAddress {
  address: string;
  host: string;
  /** "data": the call sends a body, payload, form values or headers after outside text was
   *  read; "command": an administrator's host shell or python MIZAN cannot read in full;
   *  asked every time, so no "Always for this site". */
  kind?: "data" | "command";
  /** What would be sent, as bounded text (never a link). */
  data?: string;
}

/** What a text would send, as the server shows it before asking (phone/service.py). */
export interface PhoneTextPreview {
  kind: "phone_text";
  to: string;
  name: string;
  /** Every word as sent, the person's name and the STOP line included. */
  text: string;
  segments: number;
  encoding: string;
  costUsd: number | null;
}

/** What a call would say and cost, as the server shows it before asking (phone/calls.py). */
export interface PhoneCallPreview {
  kind: "phone_call";
  to: string;
  name: string;
  disclosure: string;
  script: string;
  questions: string[];
  language: string;
  maxMinutes: number;
  minuteUsd: number | null;
  maxCostUsd: number | null;
}

export type PhonePreview = PhoneTextPreview | PhoneCallPreview;

/** A place something was left out ("input.code", "preview.diff") and how many characters. */
export interface CutAt {
  at: string;
  more: number;
}

/** Where an asked-for action happens, and whether it can be taken back:
 *  checkpoint = Rewind puts the project's files back; files_only = the files come back
 *  but not what a command did outside them; none = it cannot be taken back. A project,
 *  web host or connector is named; "server" (an administrator's command run on the
 *  server itself, not in a project) and "scratch" (the person's own Scratch project,
 *  where a chat with no project runs their commands) name nothing. */
export interface ApprovalScope {
  where?: { kind: "project" | "host" | "connector"; name: string } | { kind: "server" | "scratch"; name?: undefined };
  undo?: "checkpoint" | "files_only" | "none";
}

const WHERE_KINDS = ["project", "host", "connector"] as const;
const UNDO_KINDS = ["checkpoint", "files_only", "none"] as const;

function parseScope(value: unknown): ApprovalScope | undefined {
  if (!value || typeof value !== "object") return undefined;
  const item = value as Record<string, unknown>;
  const scope: ApprovalScope = {};
  const where = item.where as Record<string, unknown> | undefined;
  if (where && typeof where === "object" && (where.kind === "server" || where.kind === "scratch")) {
    scope.where = { kind: where.kind };
  } else if (where && typeof where === "object" && (WHERE_KINDS as readonly unknown[]).includes(where.kind)
    && typeof where.name === "string" && where.name.trim()) {
    scope.where = { kind: where.kind as (typeof WHERE_KINDS)[number], name: where.name.trim().slice(0, 200) };
  }
  if ((UNDO_KINDS as readonly unknown[]).includes(item.undo)) scope.undo = item.undo as ApprovalScope["undo"];
  return scope;
}

function parseCut(value: unknown): CutAt[] | undefined {
  if (!Array.isArray(value)) return undefined;
  const cut = value
    .filter((item): item is { at: string; more: number } => !!item && typeof item === "object"
      && typeof item.at === "string" && typeof item.more === "number" && Number.isFinite(item.more) && item.more > 0)
    .slice(0, 500)
    .map((item) => ({ at: item.at, more: Math.round(item.more) }));
  return cut.length ? cut : undefined;
}

export function parseComposed(value: unknown): ComposedAddress | undefined {
  if (!value || typeof value !== "object") return undefined;
  const record = value as Record<string, unknown>;
  const address = typeof record.address === "string" ? record.address : "";
  const host = typeof record.host === "string" ? record.host : "";
  if (!address || !host) return undefined;
  return record.kind === "data" || record.kind === "command"
    ? { address, host, kind: record.kind, data: typeof record.data === "string" ? record.data : "" }
    : { address, host };
}

function quickAllows(value: unknown): number | undefined {
  if (!value || typeof value !== "object") return undefined;
  const count = (value as Record<string, unknown>).quick_allows;
  return typeof count === "number" && count > 0 ? count : undefined;
}

function parsePreview(value: unknown): ApprovalRequest["preview"] {
  if (!value || typeof value !== "object") return undefined;
  const item = value as Record<string, unknown>;
  if (typeof item.diff !== "string" || typeof item.path !== "string") return undefined;
  return { path: item.path, diff: item.diff, truncated: item.truncated === true, newFile: item.new_file === true };
}

const usd = (value: unknown): number | null => (typeof value === "number" && Number.isFinite(value) ? value : null);
const whole = (value: unknown, fallback: number): number =>
  typeof value === "number" && Number.isFinite(value) && value > 0 ? Math.round(value) : fallback;

function parsePhone(value: unknown): PhonePreview | undefined {
  if (!value || typeof value !== "object") return undefined;
  const item = value as Record<string, unknown>;
  const to = text(item.to).trim();
  if (!to) return undefined;
  const name = text(item.name).trim();
  if (item.kind === "phone_text" && typeof item.text === "string") {
    return {
      kind: "phone_text", to, name, text: item.text, segments: whole(item.segments, 1),
      encoding: text(item.encoding), costUsd: usd(item.cost_usd),
    };
  }
  if (item.kind === "phone_call") {
    const questions = Array.isArray(item.questions) ? item.questions.filter((q): q is string => typeof q === "string" && !!q.trim()) : [];
    return {
      kind: "phone_call", to, name, disclosure: text(item.disclosure), script: text(item.script), questions,
      language: text(item.language), maxMinutes: whole(item.max_minutes, 1), minuteUsd: usd(item.minute_usd),
      maxCostUsd: usd(item.max_cost_usd),
    };
  }
  return undefined;
}

/** A connector (MCP elicitation) asks the person for some values mid-run, or MIZAN
 *  asks one question before an action it would otherwise guess (Tabayyun, kind "question"). */
export interface ElicitationRequest {
  id: string;
  server: string;
  message: string;
  schema: unknown;
  kind?: "question";
  /** For a question: the action waiting for the answer, and what it needs. */
  tool?: string;
  argument?: string;
  /** accept | decline | cancel, or expired when the answer could not be delivered. */
  decision?: string;
}

export interface AgentActivity {
  tools: ToolCall[];
  todos: TodoItem[];
  approvals: ApprovalRequest[];
  elicitations: ElicitationRequest[];
  skills: string[];
  /** Short notes the model wrote between tool calls (what it found, what it does next);
   *  never part of the answer. Absent on activity saved before notes existed. */
  notes?: string[];
  /** The project this run made (the server's `workspace` event with `created`). */
  project?: { id: string; name: string };
}

export const PERMISSION_MODES = ["auto_edits", "ask", "plan", "auto"] as const;
export type PermissionMode = (typeof PERMISSION_MODES)[number];

export const emptyActivity = (): AgentActivity => ({ tools: [], todos: [], approvals: [], elicitations: [], skills: [] });

export const ACTIVITY_EVENTS = new Set([
  "tool_start", "tool_result", "todo", "approval_request", "approval_resolved", "elicitation", "elicitation_resolved", "skill",
  "note", "project_created",
]);

/** The newest note the model wrote, for the live status line. */
export const latestNote = (state: AgentActivity | undefined): string | undefined => {
  const notes = state?.notes;
  return notes && notes.length > 0 ? notes[notes.length - 1] : undefined;
};

const text = (value: unknown, fallback = ""): string => typeof value === "string" ? value : fallback;
const TODO_STATUSES: TodoStatus[] = ["pending", "in_progress", "completed"];

/** Pure reducer: returns a new state for one server event (unknown events are ignored). */
export function reduceActivity(state: AgentActivity, event: Record<string, unknown>): AgentActivity {
  switch (event.type) {
    case "tool_start": {
      const callId = text(event.call_id);
      if (!callId || state.tools.some((t) => t.callId === callId)) return state;
      return {
        ...state,
        tools: [
          ...state.tools,
          { callId, name: text(event.name, "tool"), input: event.input, status: "running" as const },
        ].slice(-100),
      };
    }
    case "tool_result": {
      const callId = text(event.call_id);
      const update = (tool: ToolCall): ToolCall => tool.callId !== callId ? tool : {
        ...tool,
        status: event.ok === false ? "failed" : "done",
        summary: text(event.summary),
        diff: text(event.diff) || undefined,
        path: text(event.path) || undefined,
        durationMs: typeof event.duration_ms === "number" ? event.duration_ms : undefined,
      };
      if (!state.tools.some((t) => t.callId === callId)) {
        return reduceActivity(reduceActivity(state, { ...event, type: "tool_start" }), event);
      }
      return { ...state, tools: state.tools.map(update) };
    }
    case "todo": {
      const raw = Array.isArray(event.todos) ? event.todos : [];
      const todos = raw.flatMap((item): TodoItem[] => {
        if (!item || typeof item !== "object") return [];
        const record = item as Record<string, unknown>;
        const status = TODO_STATUSES.includes(record.status as TodoStatus) ? record.status as TodoStatus : "pending";
        const content = text(record.content).trim();
        return content ? [{ content, status }] : [];
      });
      return { ...state, todos };
    }
    case "approval_request": {
      const approvalId = text(event.approval_id);
      if (!approvalId || state.approvals.some((a) => a.approvalId === approvalId)) return state;
      return {
        ...state,
        approvals: [...state.approvals, {
          approvalId, tool: text(event.tool, "tool"), input: event.input,
          category: text(event.category, "execute"), reason: text(event.reason),
          ...(parsePreview(event.preview) ? { preview: parsePreview(event.preview) } : {}),
          ...(parsePhone(event.preview) ? { phone: parsePhone(event.preview) } : {}),
          ...(event.always_asks === true ? { alwaysAsks: true } : {}),
          ...(quickAllows(event.fatigue) ? { quickAllows: quickAllows(event.fatigue) } : {}),
          ...(parseScope(event.scope) ? { scope: parseScope(event.scope) } : {}),
          ...(parseCut(event.cut) ? { cut: parseCut(event.cut) } : {}),
          ...(parseComposed(event.composed) ? { composed: parseComposed(event.composed) } : {}),
        }],
      };
    }
    case "approval_resolved": {
      const approvalId = text(event.approval_id);
      return {
        ...state,
        approvals: state.approvals.map((a) => a.approvalId === approvalId ? { ...a, decision: text(event.decision, "deny") } : a),
      };
    }
    case "elicitation": {
      const id = text(event.id) || text(event.elicitation_id);
      const known = state.elicitations ?? [];
      if (!id || known.some((item) => item.id === id)) return state;
      return {
        ...state,
        elicitations: [...known, {
          id, server: text(event.server, "A connector"), message: text(event.message), schema: event.schema ?? null,
          ...(event.kind === "question" ? { kind: "question" as const, tool: text(event.tool), argument: text(event.argument) } : {}),
        }],
      };
    }
    case "elicitation_resolved": {
      const id = text(event.id) || text(event.elicitation_id);
      const known = state.elicitations ?? [];
      if (!known.some((item) => item.id === id && !item.decision)) return state;
      return {
        ...state,
        elicitations: known.map((item) => (item.id === id ? { ...item, decision: text(event.action) || text(event.decision, "cancel") } : item)),
      };
    }
    case "skill": {
      const name = text(event.name);
      return name && !state.skills.includes(name) ? { ...state, skills: [...state.skills, name] } : state;
    }
    case "note": {
      const note = text(event.text).trim();
      return note ? { ...state, notes: [...(state.notes ?? []), note].slice(-20) } : state;
    }
    case "project_created": {
      const id = text(event.workspace_id);
      return id ? { ...state, project: { id, name: text(event.name).trim() || "a new project" } } : state;
    }
    default:
      return state;
  }
}

export const hasActivity = (state: AgentActivity | undefined): boolean =>
  !!state && (state.tools.length > 0 || state.todos.length > 0 || state.approvals.length > 0
    || (state.elicitations?.length ?? 0) > 0 || state.skills.length > 0 || Boolean(state.project));

export const pendingApprovals = (state: AgentActivity): ApprovalRequest[] =>
  state.approvals.filter((a) => !a.decision);

/**
 * What a step does, in words: [the verb phrase, the input it names, the words when it
 * names none]. Every tool the backend registers has one (agentActivity.spec.ts holds the
 * list); "query" details read as "… for 'x'", the others follow the phrase.
 */
type Phrase = readonly [string, Detail?, string?];
type Detail = "path" | "query" | "url" | "command" | "pattern" | "name" | "topic";

const PHRASES: Record<string, Phrase> = {
  // The chat's project
  workspace_read: ["Reading", "path", "a file"],
  workspace_write: ["Writing", "path", "a file"],
  workspace_edit: ["Editing", "path", "a file"],
  workspace_glob: ["Finding files like", "pattern", "in the project"],
  workspace_grep: ["Searching the project", "query"],
  workspace_run: ["Running", "command", "a command"],
  workspace_tree: ["Listing the project's files"],
  workspace_list: ["Listing your projects"],
  workspace_create: ["Creating the project", "name"],
  workspace_git: ["Using Git in the project"],
  workspace_diff: ["Comparing the project's changes"],
  workspace_checkpoint: ["Saving a checkpoint of the project"],
  workspace_artifact: ["Publishing a page"],
  workspace_sandbox: ["Using the project's sandbox"],
  workspace_verify: ["Checking the project's tests and build"],
  workspace_impact: ["Weighing what a change reaches"],
  workspace_docs_check: ["Checking the docs against the code"],
  workspace_lsp: ["Asking the language server about", "path", "the code"],
  workspace_hardware: ["Reading the server's hardware"],
  workspace_pull_request: ["Opening a pull request"],
  todo_write: ["Updating the plan"],
  // Files and commands on the sandbox or host
  read_file: ["Reading", "path", "a file"],
  write_file: ["Writing", "path", "a file"],
  list_files: ["Listing files in", "path", "a folder"],
  bash: ["Running", "command", "a command"],
  python_exec: ["Running Python code"],
  run_tests: ["Running the tests"],
  lint_code: ["Checking the code's style"],
  generate_code: ["Writing code"],
  install_package: ["Installing", "name", "a package"],
  git_operation: ["Using Git"],
  // The web and sources
  quran_search: ["Searching the Quran", "query"],
  web_search: ["Searching the web", "query"],
  search_web: ["Searching the web", "query"],
  arxiv_search: ["Searching arXiv", "query"],
  mizan_research_search: ["Searching the research archive", "query"],
  web_browse: ["Opening", "url", "a page"],
  browse_url: ["Opening", "url", "a page"],
  navigate: ["Opening", "url", "a page"],
  shahid_read: ["Reading", "url", "a page in the browser"],
  shahid_submit: ["Submitting a form on", "url", "a page"],
  click_element: ["Clicking on the page"],
  fill_form: ["Filling in a form"],
  take_screenshot: ["Taking a screenshot"],
  extract_content: ["Reading the page's content"],
  http_get: ["Fetching", "url", "a link"],
  http_post: ["Sending data to", "url", "a link"],
  fact_check: ["Checking a claim"],
  synthesize_sources: ["Bringing the sources together"],
  generate_report: ["Writing a report"],
  analyze_text: ["Reading the text closely"],
  analyze_csv: ["Reading the table"],
  analyze_json: ["Reading the data"],
  disambiguate_sense: ["Weighing what a word means here"],
  Research: ["Researching", "topic"],
  // Memory, skills, helpers
  recall_memory: ["Remembering", "query"],
  query_knowledge: ["Searching your knowledge", "query"],
  record_decision: ["Writing down a decision"],
  compact_context: ["Tidying the conversation so far"],
  read_result: ["Reading an earlier result"],
  mizan_discover_tools: ["Looking for the right tool"],
  mizan_context_resolve: ["Reading the context"],
  activate_skill: ["Using the skill", "name"],
  read_skill_file: ["Reading a skill's file"],
  skill_write: ["Saving a new skill"],
  subtask: ["Handing a part to a helper"],
  delegate_task: ["Handing a part to another agent"],
  create_agent: ["Making a new agent"],
  // Messages, calendar, to-dos
  check_email: ["Checking email"],
  send_notification: ["Sending a notification"],
  send_webhook: ["Sending a webhook"],
  calendar_read: ["Reading your calendar"],
  calendar_add_event: ["Adding an event to your calendar"],
  todo_add: ["Adding a to-do"],
  // Hugging Face
  hf_repos: ["Searching Hugging Face", "query"],
  hf_files: ["Listing a Hugging Face repository's files"],
  hf_preview: ["Previewing a Hugging Face file"],
  hf_import: ["Importing from Hugging Face"],
  // Notebooks
  notebook_list: ["Listing notebooks"],
  notebook_get: ["Opening a notebook"],
  notebook_create: ["Creating a notebook"],
  notebook_delete: ["Deleting a notebook"],
  notebook_export: ["Exporting a notebook"],
  notebook_add_cell: ["Adding a notebook cell"],
  notebook_update_cell: ["Changing a notebook cell"],
  notebook_execute_cell: ["Running a notebook cell"],
  notebook_execute_all: ["Running the whole notebook"],
  // Security scans (Raqib)
  security_scan_code: ["Scanning the code for security problems"],
  security_scan_config: ["Scanning the settings for security problems"],
  security_scan_deps: ["Scanning the dependencies for known problems"],
  security_scan_docker: ["Scanning the container for security problems"],
  security_scan_secrets: ["Looking for leaked secrets"],
  security_scan_full: ["Running a full security scan"],
  security_report: ["Writing the security report"],
  security_history: ["Reading earlier security scans"],
  // Remote servers
  ssh_list_servers: ["Listing your servers"],
  ssh_register_server: ["Adding a server"],
  ssh_check_server: ["Checking a server"],
  ssh_exec: ["Running", "command", "a command on a server"],
  ssh_exec_script: ["Running a script on a server"],
  ssh_upload: ["Uploading a file to a server"],
  ssh_download: ["Downloading a file from a server"],
  ssh_keygen: ["Making an SSH key"],
  ssh_copy_id: ["Adding an SSH key to a server"],
  linode_api: ["Calling Linode"],
  linode_list: ["Listing your Linode servers"],
  linode_get: ["Reading a Linode server"],
  linode_create: ["Creating a Linode server"],
  linode_delete: ["Deleting a Linode server"],
  linode_reboot: ["Restarting a Linode server"],
  linode_reset_password: ["Resetting a Linode server's password"],
  linode_set_token: ["Saving the Linode key"],
  linode_list_regions: ["Listing Linode regions"],
  linode_list_types: ["Listing Linode server sizes"],
  cloud_api_call: ["Calling a cloud service"],
  cloud_api_chain: ["Calling cloud services in turn"],
  cloud_check_health: ["Checking a cloud service"],
  cloud_list_services: ["Listing cloud services"],
  cloud_register_service: ["Adding a cloud service"],
  cloud_docker_build: ["Building a container"],
  cloud_docker_list: ["Listing containers"],
  cloud_docker_run: ["Starting a container"],
  cloud_docker_stop: ["Stopping a container"],
  cloud_git_clone: ["Cloning a repository"],
  cloud_git_commit: ["Committing changes"],
  cloud_git_push: ["Pushing changes"],
  cloud_git_status: ["Reading a repository's status"],
  cloud_vault_list: ["Listing saved secrets"],
  cloud_vault_store: ["Saving a secret"],
  cloud_vault_delete: ["Deleting a saved secret"],
  // Agent network (Majlis)
  majlis_register: ["Joining the agent network"],
  majlis_profile: ["Reading an agent's profile"],
  majlis_discover: ["Finding agents in the network"],
  majlis_heartbeat: ["Telling the network MIZAN is here"],
  majlis_message: ["Messaging an agent"],
  majlis_broadcast: ["Messaging the agent network"],
  majlis_delegate: ["Handing a task to a network agent"],
  majlis_rate: ["Rating an agent"],
  majlis_leaderboard: ["Reading the agents' ratings"],
  majlis_create_halaqah: ["Starting a study circle"],
  majlis_join_halaqah: ["Joining a study circle"],
  majlis_share_knowledge: ["Sharing knowledge with the network"],
  majlis_search_knowledge: ["Searching the network's knowledge", "query"],
  majlis_moltbook_link: ["Linking a Moltbook account"],
  majlis_moltbook_unlink: ["Unlinking a Moltbook account"],
  majlis_moltbook_status: ["Checking the Moltbook link"],
  majlis_moltbook_send: ["Posting to Moltbook"],
  majlis_moltbook_receive: ["Reading from Moltbook"],
  majlis_moltbook_import: ["Importing from Moltbook"],
  majlis_moltbook_audit: ["Checking Moltbook imports"],
  // Skill market (Suq) and plugins (Wahy)
  suq_search: ["Searching the skill market", "query"],
  suq_list: ["Listing market skills"],
  suq_installed: ["Listing installed skills"],
  suq_install: ["Installing a skill"],
  suq_uninstall: ["Removing a skill"],
  suq_publish: ["Publishing a skill"],
  suq_rate: ["Rating a skill"],
  suq_scan: ["Scanning a skill for problems"],
  suq_verify: ["Checking a skill's signature"],
  suq_clawhub_search: ["Searching ClawHub", "query"],
  suq_clawhub_import: ["Importing a skill from ClawHub"],
  suq_clawhub_audit: ["Checking ClawHub imports"],
  suq_clawhub_status: ["Checking ClawHub imports"],
  suq_clawhub_approve: ["Approving a ClawHub skill"],
  suq_clawhub_reject: ["Rejecting a ClawHub skill"],
  suq_clawhub_quarantine: ["Setting a ClawHub skill aside"],
  wahy_list: ["Listing plugins"],
  wahy_info: ["Reading a plugin"],
  wahy_hooks: ["Listing plugin hooks"],
  wahy_create: ["Creating a plugin"],
  wahy_install: ["Installing a plugin"],
  wahy_uninstall: ["Removing a plugin"],
  wahy_activate: ["Turning a plugin on"],
  wahy_deactivate: ["Turning a plugin off"],
  wahy_reload: ["Reloading plugins"],
  wahy_verify: ["Checking a plugin"],
  wahy_openclaw_import: ["Importing an OpenClaw plugin"],
  wahy_openclaw_audit: ["Checking OpenClaw imports"],
  wahy_openclaw_status: ["Checking OpenClaw imports"],
  wahy_openclaw_approve: ["Approving an OpenClaw plugin"],
  wahy_openclaw_quarantine: ["Setting an OpenClaw plugin aside"],
};

/** "some_new_tool" → "Some new tool": words, never the raw id. */
export function humanise(name: string): string {
  const words = name.replace(/[_\-.]+/g, " ").replace(/\s+/g, " ").trim();
  return words ? words[0].toUpperCase() + words.slice(1) : "";
}

/** Characters of a detail a one-line label shows. */
const LINE_ROOM = 72;
const clip = (value: string, room = LINE_ROOM) => (value.length > room ? `${value.slice(0, room - 1)}…` : value);

function detailOf(kind: Detail, input: Record<string, unknown>, path?: string): string {
  if (kind === "path") return text(input.path) || text(input.file) || path || "";
  if (kind === "url") return (text(input.url) || text(input.link)).replace(/^https?:\/\//, "").replace(/\/$/, "");
  if (kind === "command") return text(input.command) || text(input.cmd);
  if (kind === "pattern") return text(input.pattern) || text(input.glob);
  if (kind === "name") return text(input.name) || text(input.package);
  if (kind === "topic") return text(input.objective) || text(input.query);
  return text(input.query) || text(input.pattern) || text(input.q) || text(input.objective);
}

/** What a step does, in words: "Editing a.py", "Searching the Quran for 'sabr'". */
export function toolLabel(call: ToolCall): string {
  const input = (call.input && typeof call.input === "object" ? call.input : {}) as Record<string, unknown>;
  if (call.name.startsWith("mcp__")) {
    const [, server = "", ...rest] = call.name.split("__");
    return `${humanise(server) || "A connector"}: ${humanise(rest.join(" ")).toLowerCase() || "a tool"}`;
  }
  const phrase = PHRASES[call.name];
  if (!phrase) return humanise(call.name) || "A step";
  const [doing, kind, otherwise] = phrase;
  const detail = kind ? clip(detailOf(kind, input, call.path).trim()) : "";
  if (kind === "query") return detail ? `${doing} for '${detail}'` : doing;
  if (kind === "topic") return detail ? `${doing}: ${detail}` : doing;
  if (detail) return `${doing} ${detail}`;
  return otherwise ? `${doing} ${otherwise}` : doing;
}

const ALLOWED_KINDS: Record<string, string> = {
  workspace_create: "Create projects",
  workspace_write: "Write files",
  workspace_edit: "Edit files",
  workspace_run: "Run commands",
  workspace_checkpoint: "Save checkpoints",
  workspace_artifact: "Publish pages",
  workspace_sandbox: "Sandbox",
  workspace_git: "Git",
  bash: "Run commands",
};

/**
 * What an "Always in this chat" grant allows, in words: "workspace_git:commit" → "Git commit";
 * a kind of command: "workspace_run:^git commit" → "Run commands: git commit …", exact text
 * "workspace_run:=rm *.pyc" → "Run commands: rm *.pyc".
 */
/** The prefix of a chat's "Always for this site" grant (security/composed.py SITE_PREFIX). */
export const SITE_GRANT = "site:";

export function allowedLabel(key: string): string {
  // A site grant from a composed-address prompt: addresses MIZAN puts together on this host.
  if (key.startsWith(SITE_GRANT)) return `Addresses on ${key.slice(SITE_GRANT.length)}`;
  const split = key.indexOf(":");
  const tool = split < 0 ? key : key.slice(0, split);
  const action = split < 0 ? "" : key.slice(split + 1);
  const name = ALLOWED_KINDS[tool]
    ?? (tool.startsWith("mcp__") ? toolLabel({ callId: "", name: tool, input: {}, status: "done" }) : humanise(tool) || "A step");
  if (action.startsWith("^")) return `${name}: ${action.slice(1)} …`;
  if (action.startsWith("=")) return `${name}: ${action.slice(1)}`;
  return action ? `${name} ${action}` : name;
}

/** What an asked-for action does, as an instruction: "Write src/Todo.jsx", "Run npm test". */
const IMPERATIVES: Record<string, readonly [string, Detail?]> = {
  workspace_write: ["Write", "path"],
  write_file: ["Write", "path"],
  workspace_edit: ["Edit", "path"],
  workspace_create: ["Create the project", "name"],
  workspace_checkpoint: ["Save a checkpoint of the project"],
  workspace_artifact: ["Publish a page"],
  workspace_run: ["Run", "command"],
  workspace_sandbox: ["Use the project's sandbox"],
  workspace_git: ["Use Git in the project"],
  workspace_pull_request: ["Open a pull request"],
  bash: ["Run", "command"],
  ssh_exec: ["Run on a server:", "command"],
  python_exec: ["Run Python code"],
  install_package: ["Install", "name"],
  git_operation: ["Use Git"],
  http_get: ["Fetch", "url"],
  http_post: ["Send data to", "url"],
  send_webhook: ["Send a webhook to", "url"],
  send_notification: ["Send a notification"],
  shahid_submit: ["Submit a form on", "url"],
  calendar_add_event: ["Add an event to your calendar"],
  todo_add: ["Add a to-do"],
  send_sms: ["Send a text"],
  place_call: ["Place a call"],
  delegate_task: ["Hand a part to another agent"],
  subtask: ["Hand a part to a helper"],
};

/** A card's title when the exact value is shown below it in a block of its own. */
const BLOCK_TITLES: Partial<Record<Detail, (verb: string) => string>> = {
  command: (verb) => (verb === "Run" ? "Run this command" : "Run this command on a server"),
  url: (verb) => `${verb} this address`,
  path: (verb) => `${verb} this file`,
};

/** One piece of what an approval card shows whole, and how many characters of it never
 *  reached the page (the server cut a value longer than one event carries). */
export interface ExactPart {
  text: string;
  more?: number;
}

export interface ApprovalShown {
  title: string;
  /** What the person allows, whole, in a block of its own. */
  exact?: ExactPart[];
  /** Characters cut from parts of the request the card does not show. */
  unshown?: number;
  /** Characters cut from the change (the diff) shown with it. */
  changeCut?: number;
}

/** Ids the server binds itself; the project's id only once the card's scope line names
 *  the project instead (a chat with no project bound acts in the one it names). */
const boundIds = (projectNamed: boolean) => new Set(projectNamed ? ["workspace_id", "session_id"] : ["session_id"]);

/** A value as a person reads it: text as written, anything else as indented JSON. */
function readable(value: unknown): string {
  if (typeof value === "string") return value;
  try {
    return JSON.stringify(value, null, 2) ?? String(value);
  } catch {
    return String(value);
  }
}

type Piece = { text: string; at?: string };

/** "key: value", one per argument, each with the place in the request it shows. */
function argumentLines(fields: Record<string, unknown>, skip: (key: string) => boolean = () => false): Piece[] {
  return Object.entries(fields)
    .filter(([key]) => !skip(key))
    .map(([key, value]) => ({ text: `${key}: ${readable(value)}`, at: `input.${key}` }));
}

const under = (at: string, place: string) => at === place || at.startsWith(`${place}.`) || at.startsWith(`${place}[`);

/** What the person allows, before the server's cuts are placed on it. */
function approvalPieces(
  tool: string, input: unknown, changeShown: boolean, projectNamed: boolean,
): { title: string; pieces: Piece[] } {
  // A request too large even for a shortened event arrives as a summary in words.
  if (typeof input === "string") return { title: approvalHeadline(tool, {}), pieces: [{ text: input, at: "input" }] };
  const fields = (input && typeof input === "object" ? input : {}) as Record<string, unknown>;
  if (tool.startsWith("mcp__")) return { title: approvalHeadline(tool, fields), pieces: argumentLines(fields) };
  const bound = boundIds(projectNamed);
  const ours = (key: string) => bound.has(key);
  if (tool === "python_exec") {
    const code = text(fields.code);
    return {
      title: code.trim() ? "Run this Python code" : "Run Python code",
      pieces: [...(code ? [{ text: code, at: "input.code" }] : []), ...argumentLines(fields, (key) => key === "code" || ours(key))],
    };
  }
  if (tool === "http_post") {
    // As the request goes out: the method and address, its headers, then its body.
    const url = text(fields.url);
    const headers = fields.headers && typeof fields.headers === "object" ? fields.headers as Record<string, unknown> : {};
    return {
      title: "Send this request",
      pieces: [
        { text: `POST ${url}`, at: "input.url" },
        ...Object.entries(headers).map(([key, value]) => ({ text: `${key}: ${readable(value)}`, at: `input.headers.${key}` })),
        // The body: `data`, sent as JSON (agents/base.py _tool_http_post).
        ...(fields.data === undefined ? [] : [{ text: `\n${readable(fields.data)}`, at: "input.data" }]),
        ...argumentLines(fields, (key) => ["url", "headers", "data"].includes(key) || ours(key)),
      ],
    };
  }
  if (tool === "workspace_git") {
    const action = text(fields.action);
    const inline = !!action && action.length <= LINE_ROOM && !action.includes("\n");
    return {
      title: inline ? `Use Git in the project: ${action}` : "Use Git in the project",
      pieces: argumentLines(fields, (key) => (inline && key === "action") || ours(key)),
    };
  }
  const known = IMPERATIVES[tool];
  const kind = known?.[1];
  // No one value to name: every argument, one line each.
  if (!known || !kind) return { title: approvalHeadline(tool, fields), pieces: argumentLines(fields, ours) };
  const verb = known[0];
  // The argument the title names (as detailOf reads it), and the others, one line each:
  // a file's new text only when no diff shows it.
  const key = VALUE_KEYS[kind].find((name) => text(fields[name]).trim());
  const others = kind === "path" && changeShown ? [] : argumentLines(fields, (name) => name === key || ours(name));
  // The address as it will be contacted, scheme and all.
  const value = key ? (kind === "url" ? text(fields[key]) : detailOf(kind, fields)) : "";
  if (!value.trim()) return { title: verb, pieces: others };
  if (value.length <= LINE_ROOM && !value.includes("\n")) return { title: `${verb} ${value.trim()}`, pieces: others };
  return { title: BLOCK_TITLES[kind]?.(verb) ?? verb, pieces: [{ text: value, at: `input.${key}` }, ...others] };
}

/** The arguments detailOf reads each kind of value from, in its order. */
const VALUE_KEYS: Record<Detail, readonly string[]> = {
  path: ["path", "file"],
  url: ["url", "link"],
  command: ["command", "cmd"],
  pattern: ["pattern", "glob"],
  name: ["name", "package"],
  topic: ["objective", "query"],
  query: ["query", "pattern", "q", "objective"],
};

/**
 * What an approval card shows of the action it asks about: a title, and what the person
 * allows whole: the command, address or path; the Python code; a request's method,
 * address and body; a connector's or any other tool's arguments as "key: value" lines.
 * A command, address or path that fits one line is part of the title ("Run npm test");
 * a file's new text is left to the diff when one is shown (`changeShown`); the project's
 * id only when the card's scope line names the project (`projectNamed`).
 * Nothing is cut here; where the server cut a value before it reached the page
 * (`cut`), the count rides on the part it belongs to, or on `unshown`/`changeCut`, so
 * the card says so in words (the one-line label of a decided action, approvalHeadline,
 * may be short).
 */
export function approvalParts(
  tool: string,
  input: unknown,
  cut: CutAt[] = [],
  { changeShown = false, projectNamed = false }: { changeShown?: boolean; projectNamed?: boolean } = {},
): ApprovalShown {
  const { title, pieces } = approvalPieces(tool, input, changeShown, projectNamed);
  const parts: ExactPart[] = pieces.map((piece) => ({ text: piece.text }));
  let unshown = 0;
  let changeCut = 0;
  for (const item of cut) {
    if (under(item.at, "preview")) {
      changeCut += item.more;
      continue;
    }
    const index = pieces.findIndex((piece) => piece.at !== undefined && under(item.at, piece.at));
    if (index < 0) unshown += item.more;
    else parts[index].more = (parts[index].more ?? 0) + item.more;
  }
  return {
    title,
    ...(parts.length ? { exact: parts } : {}),
    ...(unshown ? { unshown } : {}),
    ...(changeCut ? { changeCut } : {}),
  };
}

export function approvalHeadline(tool: string, input: unknown): string {
  const fields = (input && typeof input === "object" ? input : {}) as Record<string, unknown>;
  if (tool.startsWith("mcp__")) return toolLabel({ callId: "", name: tool, input: fields, status: "running" });
  const known = IMPERATIVES[tool];
  if (!known) return humanise(tool) || "An action";
  const [verb, kind] = known;
  const detail = kind ? clip(detailOf(kind, fields).trim()) : "";
  return detail ? `${verb} ${detail}` : verb;
}
