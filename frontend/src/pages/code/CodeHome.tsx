/**
 * /code: the coding home (FR-001). A task box starts a session on a project (an existing
 * one, or a new one made from the name typed); the person's coding sessions are grouped
 * by what they need (needs you, working, recent); the projects list sits below.
 */
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, Hand, Loader2, MessagesSquare } from "lucide-react";
import { PageHeader } from "../../app/PageHeader";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { addToast } from "../../components/Toast";
import { type Project, useProjectActions, useProjects } from "../../features/code/projects";
import {
  type CodingSession, groupSessions, type LiveState, sessionTitle, statusWord, useCodingSessions, useLiveRuns,
} from "../../features/code/sessions";
import ProjectList from "./ProjectList";

const NEW = "__new__";

function when(value?: string): string {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleString();
}

function newest(projects: Project[]): Project[] {
  return [...projects].sort((a, b) => String(b.updated_at ?? "").localeCompare(String(a.updated_at ?? "")));
}

function SessionGroup({ title, sessions, status, names }: {
  title: string;
  sessions: CodingSession[];
  status?: LiveState;
  names: Map<string, string>;
}) {
  if (!sessions.length) return null;
  const headingId = `sessions-${title.toLowerCase().replace(/\s+/g, "-")}`;
  return (
    <section aria-labelledby={headingId} className="space-y-1.5">
      <h3 id={headingId} className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
        {status === "needs_you" && <Hand className="size-3.5 text-brand" aria-hidden />}
        {status === "working" && <Loader2 className="size-3.5" aria-hidden />}
        {title} <span className="tabular-nums">({sessions.length})</span>
      </h3>
      <ul className="divide-y rounded-xl border bg-card">
        {sessions.map((session) => {
          const project = session.workspace_id ?? "";
          return (
            <li key={session.session_id}>
              <Link
                to={`/code/${encodeURIComponent(project)}?chat=${encodeURIComponent(session.session_id)}`}
                className="flex items-center gap-3 rounded-xl px-3 py-2.5 hover:bg-muted/60 focus-ring"
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium">{sessionTitle(session)}</span>
                  <span className="block truncate text-xs text-muted-foreground">
                    {names.get(project) ?? "A project"}{session.last_message_at ? ` · ${when(session.last_message_at)}` : ""}
                  </span>
                </span>
                <span className="shrink-0 rounded-full border px-2 py-0.5 text-xs text-muted-foreground">{statusWord(status)}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export default function CodeHome() {
  const navigate = useNavigate();
  const { data, isLoading: projectsLoading } = useProjects();
  const { create } = useProjectActions();
  const projects = newest((data?.workspaces ?? []).filter((project) => !project.reserved));
  const names = new Map(projects.map((project) => [project.id, project.name]));
  const [task, setTask] = useState("");
  const [picked, setPicked] = useState("");
  const [projectName, setProjectName] = useState("");
  // Nothing is chosen while the projects load: "New project" is only a default once
  // there is none.
  const choice = picked || (projects[0]?.id ?? (projectsLoading ? "" : NEW));
  const sessions = useCodingSessions();
  const live = useLiveRuns();
  // A chat whose project was deleted has nowhere to open, so it is not listed.
  const reachable = (sessions.data ?? []).filter((session) => !data || names.has(session.workspace_id ?? ""));
  const groups = groupSessions(reachable, live);
  const anySession = groups.needsYou.length + groups.working.length + groups.recent.length > 0;

  const open = (projectId: string, words: string) =>
    navigate(`/code/${encodeURIComponent(projectId)}?new=1`, { state: { task: words } });

  const start = () => {
    const words = task.trim();
    if (!words || !choice || create.isPending) return;
    if (choice !== NEW) {
      open(choice, words);
      return;
    }
    // A new project is named as typed, else after the task's first words.
    const name = (projectName.trim() || words.split(/\s+/).slice(0, 6).join(" ")).slice(0, 100);
    create.mutate(name, {
      onSuccess: (project) => open(project.id, words),
      onError: (problem) => addToast({
        type: "error",
        title: "Could not create the project",
        description: problem instanceof Error ? problem.message : undefined,
      }),
    });
  };

  return (
    <div className="page-wrapper">
      <PageHeader title="Code" description="Start a coding session, pick up one that needs you, or open a project." />
      <div className="mx-auto w-full max-w-3xl flex-1 space-y-8 overflow-y-auto px-4 py-6 sm:px-6">
        <form
          aria-label="Start a coding session"
          className="space-y-3 rounded-xl border bg-card p-3 sm:p-4"
          onSubmit={(event) => {
            event.preventDefault();
            start();
          }}
        >
          <Label htmlFor="code-task" className="text-sm font-medium">What should MIZAN build?</Label>
          <Textarea
            id="code-task"
            value={task}
            rows={3}
            maxLength={50_000}
            placeholder="For example: add a dark mode toggle to the settings page, with a test"
            onChange={(event) => setTask(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
                event.preventDefault();
                start();
              }
            }}
          />
          <div className="flex flex-wrap items-end gap-2">
            <div className="min-w-0 flex-1 space-y-1">
              <Label htmlFor="code-project" className="text-xs text-muted-foreground">Project</Label>
              <select
                id="code-project"
                className="h-8 w-full rounded-lg border bg-background px-2 text-sm focus-ring"
                value={choice}
                onChange={(event) => setPicked(event.target.value)}
              >
                {!choice && <option value="" disabled>Loading projects…</option>}
                {projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}
                <option value={NEW}>New project…</option>
              </select>
            </div>
            {choice === NEW && (
              <div className="min-w-0 flex-1 space-y-1">
                <Label htmlFor="code-project-name" className="text-xs text-muted-foreground">New project's name</Label>
                <Input
                  id="code-project-name"
                  value={projectName}
                  maxLength={100}
                  placeholder="Named after the task when empty"
                  onChange={(event) => setProjectName(event.target.value)}
                />
              </div>
            )}
            <Button type="submit" disabled={!task.trim() || !choice || create.isPending}>
              Start <ArrowRight />
            </Button>
          </div>
        </form>

        <section aria-labelledby="sessions-heading" className="space-y-3">
          <h2 id="sessions-heading" className="text-sm font-semibold">Your coding sessions</h2>
          {sessions.isLoading ? (
            <p className="text-sm text-muted-foreground">Loading your sessions…</p>
          ) : sessions.error ? (
            <p role="alert" className="text-sm text-destructive">Could not load your sessions. Reload the page to try again.</p>
          ) : !anySession ? (
            <div className="flex items-center gap-3 rounded-xl border border-dashed p-4 text-sm text-muted-foreground">
              <MessagesSquare className="size-5 shrink-0 text-brand" aria-hidden />
              No coding sessions yet. Describe what to build above and press Start.
            </div>
          ) : (
            <div className="space-y-4">
              <SessionGroup title="Needs you" sessions={groups.needsYou} status="needs_you" names={names} />
              <SessionGroup title="Working" sessions={groups.working} status="working" names={names} />
              <SessionGroup title="Recent" sessions={groups.recent} names={names} />
            </div>
          )}
        </section>

        <ProjectList />
      </div>
    </div>
  );
}
