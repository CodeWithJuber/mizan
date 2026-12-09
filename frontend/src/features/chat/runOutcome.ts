/**
 * How a run ended, read from what its message holds (the Stop the person pressed, an
 * interruption, an error, the server's completion_status), so the run timeline never
 * says "Done" with a check mark for a run that did not finish.
 */
import type { AgentActivity } from "../../utils/agentActivity";
import type { MessageUsageMeta } from "../../types";

export type RunOutcome = "done" | "stopped" | "interrupted" | "failed" | "review" | "incomplete";

export const OUTCOME_LABELS: Record<RunOutcome, string> = {
  done: "Done",
  stopped: "Stopped by you",
  interrupted: "Interrupted",
  failed: "Failed",
  review: "Needs your review",
  incomplete: "Incomplete",
};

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
  if (status === "human_review_required") return "review";
  if (status && INCOMPLETE.has(status)) return "incomplete";
  return "done";
}

/** Tools whose finished call changed a file of the project or sandbox. */
const FILE_CHANGES = new Set(["workspace_write", "workspace_edit", "write_file"]);
/** Tools that ran a command: Rewind puts files back, not what a command did elsewhere. */
const COMMANDS = new Set(["workspace_run", "bash", "python_exec", "run_tests", "ssh_exec", "ssh_exec_script"]);

/** What a run had already changed when it ended: each file once, in order, and how
 *  many commands it ran. */
export function changesMade(activity: AgentActivity | undefined): { files: string[]; commands: number } {
  const files: string[] = [];
  let commands = 0;
  for (const call of activity?.tools ?? []) {
    if (call.status !== "done") continue;
    if (COMMANDS.has(call.name)) commands += 1;
    if (!FILE_CHANGES.has(call.name)) continue;
    const input = call.input && typeof call.input === "object" ? (call.input as Record<string, unknown>) : {};
    const path = typeof input.path === "string" && input.path ? input.path : call.path;
    if (path && !files.includes(path)) files.push(path);
  }
  return { files, commands };
}
