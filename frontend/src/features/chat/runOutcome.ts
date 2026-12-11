/**
 * How a run ended, read from what its message holds (the Stop the person pressed, an
 * interruption, an error, the server's completion_status), so the run timeline never
 * says "Done" with a check mark for a run that did not finish; and what a run had
 * already done when it ended, so a Stop note never says "Nothing was changed" after a
 * step that could change something started.
 */
import { type AgentActivity, type ToolCall, toolLabel } from "../../utils/agentActivity";
import type { MessageUsageMeta } from "../../types";

export type RunOutcome = "done" | "stopped" | "interrupted" | "failed" | "review" | "incomplete" | "ended";

export const OUTCOME_LABELS: Record<RunOutcome, string> = {
  done: "Done",
  stopped: "Stopped by you",
  interrupted: "Interrupted",
  failed: "Failed",
  review: "Needs your review",
  incomplete: "Incomplete",
  // No status, or one this page does not know: it ended, and nothing more is claimed.
  ended: "Ended",
};

/** The statuses of an answer the run finished (api/main.py completion_status). */
const DONE = new Set(["verified_by_mizan", "evidence_observed", "unverified_answer", "abstained", "reviewed_memory"]);
const INCOMPLETE = new Set(["incomplete", "empty_response", "missing_receipt", "tool_request"]);

export function runOutcome(message: {
  stopped?: boolean;
  interrupted?: boolean;
  error?: unknown;
  meta?: Pick<MessageUsageMeta, "completion_status">;
}): RunOutcome {
  if (message.stopped) return "stopped";
  if (message.interrupted) return "interrupted";
  const status = message.meta?.completion_status;
  if (message.error || status === "failed") return "failed";
  if (status === "stopped") return "stopped";
  if (status === "human_review_required") return "review";
  if (status && INCOMPLETE.has(status)) return "incomplete";
  return status && DONE.has(status) ? "done" : "ended";
}

/** Tools that only observe: the server's own list (backend/security/approvals.py
 *  READ_ONLY_TOOLS; runOutcome.spec.ts keeps the two equal). */
export const READ_ONLY_TOOLS: ReadonlySet<string> = new Set([
  "mizan_discover_tools", "recall_memory", "query_knowledge", "disambiguate_sense", "compact_context",
  "read_result", "todo_write", "record_decision", "web_browse", "web_search", "workspace_list",
  "workspace_tree", "workspace_read", "workspace_glob", "workspace_grep", "workspace_diff",
  "activate_skill", "read_skill_file", "list_files", "read_file", "http_get", "shahid_read", "calendar_read",
]);
/** Other steps that change nothing: the project's reads (skills/builtin/coding_workspace.py
 *  PROJECT_READS), MIZAN's reads of its own sources (tadbir/engine.py), Hugging Face reads,
 *  a research angle (agents/research.py) and a checkpoint, which only saves a restore point. */
const ALSO_READS = new Set([
  "workspace_impact", "workspace_docs_check", "workspace_lsp", "quran_text", "quran_index", "hadith_text",
  "oeis_search", "hf_repos", "hf_files", "hf_preview", "Research", "workspace_checkpoint",
]);
/** Tools with an action parameter whose some actions only observe (approvals.READ_ACTIONS). */
const READ_ACTIONS: Record<string, readonly string[]> = {
  workspace_git: ["status", "diff", "log"],
  workspace_sandbox: ["status", "logs"],
};

const fields = (call: ToolCall): Record<string, unknown> =>
  call.input && typeof call.input === "object" ? (call.input as Record<string, unknown>) : {};

/** A step that cannot have changed anything (approvals.tool_category "read"). A tool this
 *  page does not know is taken as one that may have. */
export function onlyReads(call: ToolCall): boolean {
  if (READ_ONLY_TOOLS.has(call.name) || ALSO_READS.has(call.name)) return true;
  const actions = READ_ACTIONS[call.name];
  if (actions) return actions.includes(String(fields(call).action || "status"));
  // An explore sub-agent runs in plan mode: it can only read.
  if (call.name === "subtask") return String(fields(call).profile || "explore") === "explore";
  return false;
}

/** Tools whose finished call changed a file of the project or sandbox. */
const FILE_CHANGES = new Set(["workspace_write", "workspace_edit", "write_file"]);
/** Tools that ran a command: Rewind puts files back, not what a command did elsewhere. */
const COMMANDS = new Set([
  "workspace_run", "workspace_verify", "workspace_sandbox", "bash", "python_exec", "run_tests", "ssh_exec", "ssh_exec_script",
]);
const isCommand = (call: ToolCall) => COMMANDS.has(call.name) && !onlyReads(call);

/** What a run had already changed when it ended: each file once, in order, and how
 *  many commands it ran. */
export function changesMade(activity: AgentActivity | undefined): { files: string[]; commands: number } {
  const files: string[] = [];
  let commands = 0;
  for (const call of activity?.tools ?? []) {
    if (call.status !== "done") continue;
    if (isCommand(call)) commands += 1;
    if (!FILE_CHANGES.has(call.name)) continue;
    const input = fields(call);
    const path = typeof input.path === "string" && input.path ? input.path : call.path;
    if (path && !files.includes(path)) files.push(path);
  }
  return { files, commands };
}

/** Beyond the files and commands: steps that finished acting outside the project's files
 *  (a request sent, a connector's tool, a pull request, a project made), steps still going
 *  when the run ended (they may have partly happened), steps that failed after they
 *  started, and whether every step only read. */
export function sideEffects(activity: AgentActivity | undefined): {
  outside: string[];
  unfinishedCommands: number;
  unfinished: string[];
  failed: string[];
  rewindable: boolean;
  onlyRead: boolean;
} {
  const tools = activity?.tools ?? [];
  const acting = tools.filter((call) => !onlyReads(call));
  const outside: string[] = [];
  const unfinished: string[] = [];
  const failed: string[] = [];
  let unfinishedCommands = 0;
  let rewindable = false;
  for (const call of acting) {
    const inFiles = FILE_CHANGES.has(call.name) || isCommand(call);
    if (call.status === "running") {
      if (inFiles) rewindable = true;
      if (isCommand(call)) unfinishedCommands += 1;
      else unfinished.push(toolLabel(call));
    } else if (call.status === "failed") {
      failed.push(toolLabel(call));
    } else if (!inFiles) {
      outside.push(toolLabel(call));
    }
  }
  return { outside, unfinishedCommands, unfinished, failed, rewindable, onlyRead: tools.length > 0 && acting.length === 0 };
}
