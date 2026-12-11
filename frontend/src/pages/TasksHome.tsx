/**
 * /tasks: the Tasks home. A task box starts a chat with the task as its first message;
 * the person's runs are grouped by what they need (needs you, working, done), each
 * opening its chat. The chats come from the sidebar's own list, the live state from
 * Standup (polled every 5 s while the page is visible), and how a recent run ended from
 * the runs Katib recorded in the last 12 hours.
 */
import { type ReactNode, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Hand, ListTodo, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import { useChatSessions } from "../features/chat/sessions";
import { groupTasks, type LiveTaskRun, type RecentRun, type TaskRow } from "../features/tasks/logic";

interface StandupView {
  live?: LiveTaskRun[];
  recent?: RecentRun[];
}

function useStandup() {
  return useQuery({
    queryKey: ["standup", "mine"],
    queryFn: async (): Promise<StandupView> => {
      const response = await authFetch(`${config.API_URL}/standup`);
      if (!response.ok) throw new Error(`Request failed (${response.status})`);
      return (await response.json()) as StandupView;
    },
    refetchInterval: 5000,
    refetchIntervalInBackground: false,
  });
}

function when(at?: number): string {
  return at === undefined ? "" : new Date(at).toLocaleString();
}

const STATUS_WORDS = { needs_you: "Needs you", working: "Working" } as const;

function TaskGroup({ title, rows, icon }: { title: string; rows: TaskRow[]; icon: ReactNode }) {
  if (!rows.length) return null;
  const headingId = `tasks-${title.toLowerCase().replace(/\s+/g, "-")}`;
  return (
    <section aria-labelledby={headingId} className="space-y-1.5">
      <h3 id={headingId} className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
        {icon}
        {title} <span className="tabular-nums">({rows.length})</span>
      </h3>
      <ul className="divide-y rounded-xl border bg-card">
        {rows.map((row) => {
          const chip = row.status === "done" ? row.outcome : STATUS_WORDS[row.status];
          return (
            <li key={row.session}>
              <Link
                to={`/chat/${encodeURIComponent(row.session)}`}
                className="flex items-center gap-3 rounded-xl px-3 py-2.5 hover:bg-muted/60 focus-ring"
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium" dir="auto">{row.title}</span>
                  {row.at !== undefined && (
                    <span className="block truncate text-xs text-muted-foreground">{when(row.at)}</span>
                  )}
                </span>
                {chip && (
                  <span className="shrink-0 rounded-full border px-2 py-0.5 text-xs text-muted-foreground">{chip}</span>
                )}
              </Link>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export default function TasksHome() {
  const navigate = useNavigate();
  const [task, setTask] = useState("");
  const chats = useChatSessions("");
  const standup = useStandup();
  const rows = chats.data?.pages.flatMap((page) => page.sessions) ?? [];
  const groups = groupTasks(
    rows,
    Array.isArray(standup.data?.live) ? standup.data.live : [],
    Array.isArray(standup.data?.recent) ? standup.data.recent : [],
  );
  const any = groups.needsYou.length + groups.working.length + groups.done.length > 0;

  const start = () => {
    const words = task.trim();
    if (!words) return;
    navigate("/chat?new=1", { state: { task: words } });
  };

  return (
    <div className="page-wrapper">
      {/* The Tasks section above holds the title and the tab row. */}
      <div className="mx-auto w-full max-w-3xl flex-1 space-y-8 overflow-y-auto px-4 py-6 sm:px-6">
        <p className="page-description">Give MIZAN a task, answer what needs you, and open what it finished.</p>
        <form
          aria-label="Start a task"
          className="space-y-3 rounded-xl border bg-card p-3 sm:p-4"
          onSubmit={(event) => {
            event.preventDefault();
            start();
          }}
        >
          <Label htmlFor="task-words" className="text-sm font-medium">What should MIZAN do?</Label>
          <Textarea
            id="task-words"
            value={task}
            rows={3}
            maxLength={50_000}
            placeholder="For example: read the attached report and list what changed since last quarter"
            onChange={(event) => setTask(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
                event.preventDefault();
                start();
              }
            }}
          />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-muted-foreground">It starts a new chat; you can attach files there.</p>
            <Button type="submit" disabled={!task.trim()}>
              Start <ArrowRight />
            </Button>
          </div>
        </form>

        <section aria-labelledby="tasks-heading" className="space-y-3">
          <h2 id="tasks-heading" className="text-sm font-semibold">Your tasks</h2>
          {standup.error && (
            <p className="text-xs text-muted-foreground">
              What is running right now could not be read, so a working task may be listed as done. It retries by itself.
            </p>
          )}
          {chats.isLoading ? (
            <p className="text-sm text-muted-foreground">Loading your tasks…</p>
          ) : chats.error ? (
            <p role="alert" className="text-sm text-destructive">Could not load your chats. Reload the page to try again.</p>
          ) : !any ? (
            <div className="flex items-center gap-3 rounded-xl border border-dashed p-4 text-sm text-muted-foreground">
              <ListTodo className="size-5 shrink-0 text-brand" aria-hidden />
              No tasks yet. Describe one above and press Start.
            </div>
          ) : (
            <div className="space-y-4">
              <TaskGroup title="Needs you" rows={groups.needsYou} icon={<Hand className="size-3.5 text-brand" aria-hidden />} />
              <TaskGroup title="Working" rows={groups.working} icon={<Loader2 className="size-3.5" aria-hidden />} />
              <TaskGroup title="Done" rows={groups.done} icon={<CheckCircle2 className="size-3.5" aria-hidden />} />
              {chats.hasNextPage && (
                <Button
                  variant="outline"
                  size="sm"
                  disabled={chats.isFetchingNextPage}
                  onClick={() => void chats.fetchNextPage()}
                >
                  {chats.isFetchingNextPage ? "Loading…" : "Show more"}
                </Button>
              )}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
