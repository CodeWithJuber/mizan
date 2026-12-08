/**
 * Add a task to the background queue (`POST /api/queue/tasks`): an agent's task, run once
 * as you, optionally on one of your coding projects or a fresh copy of it.
 */
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import type { ApiClient } from "../types";
import { addToast } from "./Toast";
import {
  JobProjectFields,
  NO_JOB_PROJECT,
  jobProjectBody,
  type JobProject,
} from "../features/code/JobProject";

const PRIORITIES = [
  { value: "dharurah", label: "Critical" },
  { value: "hajah", label: "Need" },
  { value: "tahsiniyyah", label: "Standard" },
  { value: "takmiliyyah", label: "Low" },
] as const;

const field = "h-8 w-full rounded-lg border bg-background px-2 text-sm focus-ring";

export function QueueTaskForm({ api, onQueued }: { api: ApiClient; onQueued?: () => void }) {
  const [task, setTask] = useState("");
  const [priority, setPriority] = useState<string>("tahsiniyyah");
  const [project, setProject] = useState<JobProject>(NO_JOB_PROJECT);
  const [sending, setSending] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!task.trim() || sending) return;
    setSending(true);
    try {
      await api.post("/queue/tasks", { task: task.trim(), priority, ...jobProjectBody(project) });
      addToast({ type: "success", title: "Task queued", description: "It runs once, as you, when a worker is free." });
      setTask("");
      setProject(NO_JOB_PROJECT);
      onQueued?.();
    } catch (problem) {
      addToast({
        type: "error",
        title: "The task was not queued",
        description: problem instanceof Error ? problem.message : undefined,
      });
    } finally {
      setSending(false);
    }
  };

  return (
    <form onSubmit={submit} aria-labelledby="queue-add-heading" className="space-y-3 rounded-lg border bg-card p-4">
      <h3 id="queue-add-heading" className="text-sm font-semibold">Add a task</h3>
      <div className="space-y-1">
        <Label htmlFor="queue-task">Task</Label>
        <Textarea
          id="queue-task"
          value={task}
          maxLength={10000}
          placeholder="Fix the failing tests and explain what changed"
          onChange={(event) => setTask(event.target.value)}
        />
      </div>
      <div className="space-y-1">
        <Label htmlFor="queue-priority">Priority</Label>
        <select id="queue-priority" className={field} value={priority} onChange={(event) => setPriority(event.target.value)}>
          {PRIORITIES.map((item) => (
            <option key={item.value} value={item.value}>{item.label}</option>
          ))}
        </select>
      </div>
      <JobProjectFields idPrefix="queue" value={project} onChange={setProject} />
      <Button type="submit" size="sm" disabled={!task.trim() || sending} title={task.trim() ? undefined : "Enter a task first"}>
        {sending ? "Queuing…" : "Queue task"}
      </Button>
    </form>
  );
}
