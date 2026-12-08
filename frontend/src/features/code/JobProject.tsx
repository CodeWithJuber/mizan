/**
 * The project a background job works on (a queued task or a scheduled job): one of the
 * person's own coding projects, or a fresh copy of it each run. The server checks the
 * project is theirs when the job is saved and again when it runs (docs/automation.md).
 */
import { Link } from "react-router-dom";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { useProjects } from "./projects";

export interface JobProject {
  workspace_id: string;
  fresh_copy: boolean;
}

export const NO_JOB_PROJECT: JobProject = { workspace_id: "", fresh_copy: false };

/** The request's fields: nothing without a project, and a copy only of a chosen one. */
export function jobProjectBody(choice: JobProject): { workspace_id?: string; fresh_copy?: boolean } {
  if (!choice.workspace_id) return {};
  return { workspace_id: choice.workspace_id, fresh_copy: choice.fresh_copy };
}

/** A saved job's new project (PATCH): null takes the project off, and a copy needs one. */
export function jobProjectChange(choice: JobProject): { workspace_id: string | null; fresh_copy: boolean } {
  if (!choice.workspace_id) return { workspace_id: null, fresh_copy: false };
  return { workspace_id: choice.workspace_id, fresh_copy: choice.fresh_copy };
}

const field = "h-8 w-full rounded-lg border bg-background px-2 text-sm focus-ring";

export function JobProjectFields({
  idPrefix,
  value,
  onChange,
}: {
  idPrefix: string;
  value: JobProject;
  onChange: (next: JobProject) => void;
}) {
  const { data, isLoading, error } = useProjects();
  const projects = (data?.workspaces ?? []).filter((project) => !project.reserved);
  const selectId = `${idPrefix}-project`;
  const copyId = `${idPrefix}-fresh-copy`;
  const hintId = `${idPrefix}-fresh-copy-hint`;

  return (
    <div className="space-y-2">
      <div className="space-y-1">
        <Label htmlFor={selectId}>
          Project <span className="font-normal text-muted-foreground">(optional)</span>
        </Label>
        {isLoading ? (
          <p className="text-xs text-muted-foreground">Loading your projects…</p>
        ) : error ? (
          <p className="text-xs text-muted-foreground" role="status">
            Your projects could not be loaded, so this runs without one. Reload the page to try again.
          </p>
        ) : projects.length === 0 ? (
          <p className="text-xs text-muted-foreground">
            No projects yet. <Link to="/code" className="text-brand underline">Create one on the Code page</Link> to run this on it.
          </p>
        ) : (
          <select
            id={selectId}
            className={field}
            value={value.workspace_id}
            onChange={(event) =>
              onChange({
                workspace_id: event.target.value,
                fresh_copy: event.target.value ? value.fresh_copy : false,
              })
            }
          >
            <option value="">No project</option>
            {value.workspace_id && !projects.some((project) => project.id === value.workspace_id) && (
              // A saved job's project that was deleted since: shown, so it can be changed.
              <option value={value.workspace_id}>A project that is no longer listed</option>
            )}
            {projects.map((project) => (
              <option key={project.id} value={project.id}>
                {project.name}
              </option>
            ))}
          </select>
        )}
      </div>
      {value.workspace_id && (
        <div className="space-y-1">
          <div className="flex items-center justify-between gap-3">
            <Label htmlFor={copyId} className="font-normal">
              Run on a fresh copy
            </Label>
            <Switch
              id={copyId}
              aria-describedby={hintId}
              checked={value.fresh_copy}
              onCheckedChange={(checked) => onChange({ ...value, fresh_copy: checked })}
            />
          </div>
          <p id={hintId} className="text-xs text-muted-foreground">
            {value.fresh_copy
              ? "Each run copies the project's files into a new project of yours, named for the job and the time, and works there. Copies count against your project limit."
              : "The run works in the project itself, after a checkpoint you can restore. It does not start while a chat or another job is working there, and a chat in the project waits until it finishes."}
          </p>
        </div>
      )}
    </div>
  );
}
