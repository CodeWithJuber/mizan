/**
 * Coding sessions (FR-001, FR-002): the person's chats bound to a project, with the live
 * status Standup gives each one. Grouping and words are pure; the queries reuse the
 * sessions list (`projects_only`) and Standup's own view.
 */
import { useQuery } from "@tanstack/react-query";
import { config } from "../../config";
import { authFetch } from "../../utils/authFetch";

export interface CodingSession {
  session_id: string;
  title?: string | null;
  first_message?: string;
  last_message_at?: string;
  workspace_id?: string | null;
}

export type LiveState = "needs_you" | "working";

export interface LiveRunLike {
  session?: string;
  status: string;
  parent?: string | null;
}

/** Each chat's top-level live run (sub-agents are part of their caller's run). A run
 * that waits on the person is "needs_you"; one still going is "working"; a finished one
 * is no longer live. */
export function liveStatus(live: LiveRunLike[]): Map<string, LiveState> {
  const found = new Map<string, LiveState>();
  for (const run of live) {
    if (run.parent || !run.session) continue;
    if (run.status === "needs_you") found.set(run.session, "needs_you");
    else if (run.status !== "done" && !found.has(run.session)) found.set(run.session, "working");
  }
  return found;
}

/** The marker a chat row shows: Standup's status for its live run, or "working" for the
 * open chat while it streams (Standup is polled, so a run it has not seen yet still shows). */
export function chatMarker(
  live: Map<string, LiveState>,
  sessionId: string,
  open: { current?: string | null; streaming: boolean },
): LiveState | undefined {
  const known = live.get(sessionId);
  if (known) return known;
  return open.streaming && sessionId === open.current ? "working" : undefined;
}

export interface SessionGroups {
  needsYou: CodingSession[];
  working: CodingSession[];
  recent: CodingSession[];
}

/** One group per chat, in the list's own order (newest first). */
export function groupSessions(sessions: CodingSession[], live: Map<string, LiveState>): SessionGroups {
  const groups: SessionGroups = { needsYou: [], working: [], recent: [] };
  for (const session of sessions) {
    if (!session.workspace_id) continue;
    const status = live.get(session.session_id);
    if (status === "needs_you") groups.needsYou.push(session);
    else if (status === "working") groups.working.push(session);
    else groups.recent.push(session);
  }
  return groups;
}

export function statusWord(status?: LiveState): string {
  if (status === "needs_you") return "Needs you";
  if (status === "working") return "Working";
  return "Idle";
}

export function sessionTitle(session: CodingSession): string {
  return (session.title || session.first_message || "New session").trim() || "New session";
}

async function getJson<T>(path: string): Promise<T> {
  const response = await authFetch(`${config.API_URL}${path}`);
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  return (await response.json()) as T;
}

/** The person's coding sessions across projects, newest first. */
export function useCodingSessions(limit = 30) {
  return useQuery({
    queryKey: ["code", "sessions", limit],
    queryFn: async () => {
      const params = new URLSearchParams({ projects_only: "true", limit: String(limit) });
      const body = await getJson<{ sessions?: CodingSession[] }>(`/chat/sessions/list?${params}`);
      return Array.isArray(body.sessions) ? body.sessions : [];
    },
  });
}

/** One project's chats, newest first. */
export function useProjectSessions(projectId: string, limit = 20) {
  return useQuery({
    queryKey: ["code", "project-sessions", projectId, limit],
    queryFn: async () => {
      const params = new URLSearchParams({ workspace_id: projectId, limit: String(limit) });
      const body = await getJson<{ sessions?: CodingSession[] }>(`/chat/sessions/list?${params}`);
      return Array.isArray(body.sessions) ? body.sessions : [];
    },
  });
}

/** Standup's view of the person's own runs, polled only while the page is visible. */
export function useLiveRuns() {
  const query = useQuery({
    queryKey: ["standup", "mine"],
    queryFn: () => getJson<{ live?: LiveRunLike[] }>("/standup"),
    refetchInterval: 5000,
    refetchIntervalInBackground: false,
  });
  return liveStatus(Array.isArray(query.data?.live) ? query.data.live : []);
}
