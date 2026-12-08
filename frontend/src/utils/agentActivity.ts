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
  /** Approval fatigue: allows in a row given within seconds (only sent from 10 on). */
  quickAllows?: number;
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
}

export const PERMISSION_MODES = ["auto_edits", "ask", "plan", "auto"] as const;
export type PermissionMode = (typeof PERMISSION_MODES)[number];

export const emptyActivity = (): AgentActivity => ({ tools: [], todos: [], approvals: [], elicitations: [], skills: [] });

export const ACTIVITY_EVENTS = new Set([
  "tool_start", "tool_result", "todo", "approval_request", "approval_resolved", "elicitation", "elicitation_resolved", "skill",
  "note",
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
          ...(quickAllows(event.fatigue) ? { quickAllows: quickAllows(event.fatigue) } : {}),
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
    default:
      return state;
  }
}

export const hasActivity = (state: AgentActivity | undefined): boolean =>
  !!state && (state.tools.length > 0 || state.todos.length > 0 || state.approvals.length > 0
    || (state.elicitations?.length ?? 0) > 0 || state.skills.length > 0);

export const pendingApprovals = (state: AgentActivity): ApprovalRequest[] =>
  state.approvals.filter((a) => !a.decision);

/** Short human label for a tool call, e.g. "Edit src/app.py" or "Run pytest". */
export function toolLabel(call: ToolCall): string {
  const input = (call.input && typeof call.input === "object" ? call.input : {}) as Record<string, unknown>;
  const path = text(input.path) || call.path || "";
  const verbs: Record<string, string> = {
    workspace_read: "Read", workspace_write: "Write", workspace_edit: "Edit", workspace_glob: "Find",
    workspace_grep: "Search", workspace_run: "Run", workspace_tree: "List files", workspace_git: "Git",
    workspace_diff: "Diff", workspace_checkpoint: "Checkpoint", workspace_artifact: "Publish",
    web_search: "Web search", web_browse: "Open", todo_write: "Update plan", activate_skill: "Use skill",
    read_skill_file: "Read skill file",
  };
  const detail = path || text(input.pattern) || text(input.command) || text(input.query) || text(input.url) || text(input.name);
  if (call.name.startsWith("mcp__")) {
    const [, server = "", tool = ""] = call.name.split("__");
    return `${server} · ${tool}`;
  }
  const verb = verbs[call.name] ?? call.name;
  return detail ? `${verb} ${detail.length > 80 ? `${detail.slice(0, 77)}…` : detail}` : verb;
}

const ALLOWED_KINDS: Record<string, string> = {
  workspace_create: "Create projects",
  workspace_write: "Write files",
  workspace_edit: "Edit files",
  workspace_run: "Run commands",
  workspace_checkpoint: "Save checkpoints",
  workspace_artifact: "Publish pages",
  workspace_sandbox: "Sandbox",
};

/**
 * What an "Always in this chat" grant allows, in words: "workspace_git:commit" → "Git commit";
 * a kind of command: "workspace_run:^git commit" → "Run commands: git commit …", exact text
 * "workspace_run:=rm *.pyc" → "Run commands: rm *.pyc".
 */
export function allowedLabel(key: string): string {
  const split = key.indexOf(":");
  const tool = split < 0 ? key : key.slice(0, split);
  const action = split < 0 ? "" : key.slice(split + 1);
  const name = ALLOWED_KINDS[tool] ?? toolLabel({ callId: "", name: tool, input: {}, status: "done" });
  if (action.startsWith("^")) return `${name}: ${action.slice(1)} …`;
  if (action.startsWith("=")) return `${name}: ${action.slice(1)}`;
  return action ? `${name} ${action}` : name;
}
