/** A fresh-copy job's old copies: what the server lists and what deleting them did. */
import type { ToastInput } from "../../components/Toast";

export interface JobCopy {
  id: string;
  name: string | null;
  created_at: string | null;
}

/** `GET /api/automation/jobs/{id}/copies`: newest first; `kept` is the newest. */
export interface JobCopies {
  copies: JobCopy[];
  kept: string | null;
}

/** `DELETE /api/automation/jobs/{id}/copies`. */
export interface CopiesDeleted {
  deleted: string[];
  kept: string | null;
  busy: string[];
  failed: string[];
}

/** The copies "Delete old copies" removes: every one but the newest. */
export function oldCopies(list: JobCopies): JobCopy[] {
  return list.copies.filter((item) => item.id !== list.kept);
}

function count(n: number): string {
  return `${n} ${n === 1 ? "copy" : "copies"}`;
}

/** The toast after a delete: what went, what stayed and why, and what to do next. */
export function copiesDeletedToast(result: CopiesDeleted): Pick<ToastInput, "type" | "title" | "description"> {
  const { deleted, busy, failed } = result;
  const notes: string[] = [];
  if (busy.length) {
    const [is, was] = busy.length === 1 ? ["is", "was"] : ["are", "were"];
    notes.push(`${count(busy.length)} ${is} in use by a run and ${was} left. Try again once it ends.`);
  }
  if (failed.length) {
    return {
      type: "error",
      title: `${count(failed.length)} could not be deleted`,
      description: [
        deleted.length ? `Deleted ${count(deleted.length)}.` : "",
        ...notes,
        "Try again, or delete them from Code → Projects.",
      ].filter(Boolean).join(" "),
    };
  }
  if (!deleted.length && !busy.length) {
    return { type: "info", title: "Nothing to delete", description: "Only the newest copy is left." };
  }
  return {
    type: busy.length ? "warning" : "success",
    title: deleted.length ? `Deleted ${deleted.length} old ${deleted.length === 1 ? "copy" : "copies"}` : "No copy deleted",
    description: [...notes, "The newest copy is kept."].join(" "),
  };
}
