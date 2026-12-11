/**
 * The Tasks home (/tasks): the person's runs grouped by what they need. Live runs come
 * from Standup (a top-level run waiting on the person "needs you", any other live one is
 * "working"); every other chat, and each run of the last 12 hours Katib recorded, is
 * "done", with how its latest run ended.
 */
import { type LiveState, liveStatus } from "../code/sessions";

export interface TaskChat {
  session_id: string;
  title?: string | null;
  first_message?: string;
  last_message_at?: string;
  workspace_id?: string | null;
}

export interface LiveTaskRun {
  session?: string;
  status: string;
  parent?: string | null;
  request?: string;
  started?: number;
}

export interface RecentRun {
  session?: string;
  request?: string;
  status?: string;
  started?: number;
}

export type TaskStatus = LiveState | "done";

export interface TaskRow {
  session: string;
  title: string;
  status: TaskStatus;
  /** Milliseconds since the epoch: the chat's last message, else when its run started. */
  at?: number;
  outcome?: string;
}

export interface TaskGroups {
  needsYou: TaskRow[];
  working: TaskRow[];
  done: TaskRow[];
}

const OUTCOMES: Record<string, string> = {
  complete: "Finished",
  failed: "Failed",
  raised: "Failed",
  stopped: "Stopped",
  interrupted: "Interrupted",
};

/** How a finished run ended, in words (Katib's statuses: complete, failed, raised, stopped,
 * and interrupted for a run a restart cut off). */
export function outcomeWord(status?: string): string | undefined {
  return status ? OUTCOMES[status] : undefined;
}

function chatTitle(chat?: TaskChat, fallback?: string): string {
  const words = (chat?.title || chat?.first_message || fallback || "").trim();
  return words || "A task";
}

function millis(value?: string): number | undefined {
  const time = value ? Date.parse(value) : Number.NaN;
  return Number.isNaN(time) ? undefined : time;
}

export function groupTasks(chats: TaskChat[], live: LiveTaskRun[], recent: RecentRun[]): TaskGroups {
  const groups: TaskGroups = { needsYou: [], working: [], done: [] };
  const byId = new Map(chats.map((chat) => [chat.session_id, chat]));
  const states = liveStatus(live);
  for (const [session, status] of states) {
    const run = live.find((item) => item.session === session && !item.parent);
    const row: TaskRow = {
      session,
      status,
      title: chatTitle(byId.get(session), run?.request),
      at: run?.started ? run.started * 1000 : millis(byId.get(session)?.last_message_at),
    };
    (status === "needs_you" ? groups.needsYou : groups.working).push(row);
  }
  // Katib lists the newest run first: the first one seen for a chat is its latest.
  const latest = new Map<string, RecentRun>();
  for (const run of recent) if (run.session && !latest.has(run.session)) latest.set(run.session, run);
  for (const chat of chats) {
    if (states.has(chat.session_id)) continue;
    groups.done.push({
      session: chat.session_id,
      status: "done",
      title: chatTitle(chat),
      at: millis(chat.last_message_at),
      outcome: outcomeWord(latest.get(chat.session_id)?.status),
    });
  }
  // A run whose chat is past the loaded page of chats is still listed.
  for (const [session, run] of latest) {
    if (states.has(session) || byId.has(session)) continue;
    groups.done.push({
      session,
      status: "done",
      title: chatTitle(undefined, run.request),
      at: run.started ? run.started * 1000 : undefined,
      outcome: outcomeWord(run.status),
    });
  }
  groups.done.sort((a, b) => (b.at ?? -Infinity) - (a.at ?? -Infinity));
  return groups;
}
