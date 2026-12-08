/** "Change project" for one of your scheduled jobs: the project it works on, or a fresh
 * copy of it each run. The server checks the project is yours before it saves; on a
 * refusal its words stay in the dialog and the job is unchanged. */
import { useState } from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { addToast } from "../../components/Toast";
import type { ApiClient } from "../../types";
import { JobProjectFields, jobProjectChange, type JobProject } from "../code/JobProject";

export interface JobWithProject {
  id: string;
  name: string;
  workspace_id?: string | null;
  fresh_copy?: boolean;
}

export function JobProjectDialog({
  api,
  job,
  onClose,
  onSaved,
}: {
  api: ApiClient;
  job: JobWithProject;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [choice, setChoice] = useState<JobProject>({
    workspace_id: job.workspace_id ?? "",
    fresh_copy: Boolean(job.workspace_id && job.fresh_copy),
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const unchanged =
    choice.workspace_id === (job.workspace_id ?? "") &&
    choice.fresh_copy === Boolean(job.workspace_id && job.fresh_copy);

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      await api.patch(`/automation/jobs/${encodeURIComponent(job.id)}`, jobProjectChange(choice));
      addToast({
        type: "success",
        title: choice.workspace_id ? "Project changed" : "Project taken off",
        description: "The job's next run uses it.",
      });
      onSaved();
      onClose();
    } catch (e) {
      setError((e as Error).message || "The server did not answer");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open onOpenChange={(open) => !open && !saving && onClose()}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Change project · {job.name}</DialogTitle>
          <DialogDescription>
            The project this job works on from its next run. A run already working keeps its
            project; copies made before stay listed under Delete old copies.
          </DialogDescription>
        </DialogHeader>
        <JobProjectFields idPrefix={`job-${job.id}`} value={choice} onChange={setChoice} />
        <div aria-live="polite">
          {error && (
            <p className="text-sm text-destructive">
              Not saved: {error}. The job keeps its project; choose another or try again.
            </p>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" disabled={saving} onClick={onClose}>Cancel</Button>
          <Button disabled={saving || unchanged} onClick={() => void save()}>
            {saving ? "Saving…" : "Save project"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
