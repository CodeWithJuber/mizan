/**
 * A finished file MIZAN made (docs/files.md), under the answer that made it: what it
 * is, its size, and a download for each form it was made in, its own form first.
 */
import { useState } from "react";
import { Download, FileText, ImageIcon, LoaderCircle, Presentation, Sheet } from "lucide-react";
import { Button } from "@/components/ui/button";
import { describeFile, downloadFile, formLabel, type FileInfo } from "./fileForms";

const ICONS = { slides: Presentation, spreadsheet: Sheet, image: ImageIcon } as const;

export function FileCard({ file }: { file: FileInfo }) {
  const Icon = ICONS[file.format as keyof typeof ICONS] ?? FileText;
  const [busy, setBusy] = useState<string | null>(null);
  const [failure, setFailure] = useState("");

  const download = async (form: string) => {
    setBusy(form);
    setFailure("");
    try {
      await downloadFile(file, form);
    } catch (error) {
      const reason = error instanceof Error && error.message ? error.message : "The download failed.";
      setFailure(`Could not download ${file.title} as ${formLabel(form)}: ${reason} Try again, or find it on the Files page.`);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="flex w-full max-w-md flex-col gap-2 rounded-xl border border-border bg-card p-3">
      <div className="flex min-w-0 items-center gap-3">
        <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-muted text-brand" aria-hidden="true">
          <Icon className="size-5" />
        </span>
        <div className="min-w-0">
          <p className="truncate text-sm font-medium" title={file.title}>
            {file.title}
          </p>
          <p className="text-xs text-muted-foreground">{describeFile(file)}</p>
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        {file.forms.map((form, index) => (
          <Button
            key={form}
            variant={index === 0 ? "outline" : "ghost"}
            size="sm"
            disabled={busy !== null}
            aria-label={`Download ${file.title} as ${formLabel(form)}`}
            onClick={() => void download(form)}
          >
            {busy === form ? <LoaderCircle className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <Download aria-hidden="true" />}
            {formLabel(form)}
          </Button>
        ))}
      </div>
      {failure ? (
        <p role="alert" className="text-xs text-destructive">
          {failure}
        </p>
      ) : null}
    </div>
  );
}
