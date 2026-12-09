/**
 * Documents (docs/documents.md): an invoice read into fields MIZAN checks. A model
 * proposes each value with the words it read it from; MIZAN checks that the words are
 * in the document, the value in the words, and that the numbers add up. What does not
 * pass waits for the person: correct a value (checked again) or confirm what is shown.
 */
import { PageTitle } from "../app/PageTitle";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check as CheckIcon, FileUp, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { confirmDialog } from "@/components/ui/confirm";
import { addToast } from "../components/Toast";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import {
  ACCEPT, LINE_FIELDS, TOP_FIELDS, busy, checksFor, failedCount, generalChecks, label, shown, size,
  statusTone, statusWords, withValue, type Check, type Doc, type Fields, type LineField, type TopField,
} from "../features/documents/logic";

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await authFetch(`${config.API_URL}${path}`, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${response.status})`);
  }
  return body as T;
}

function json(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

function Status({ doc }: { doc: Pick<Doc, "status" | "reviewed_by"> }) {
  return (
    <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs ${statusTone(doc.status)}`}>{statusWords(doc)}</span>
  );
}

function Outcome({ check }: { check: Check }) {
  return (
    <li className="flex gap-1 text-xs">
      {check.ok
        ? <CheckIcon className="size-4 shrink-0 text-success" aria-hidden />
        : <X className="size-4 shrink-0 text-destructive" aria-hidden />}
      <span>
        <span className="font-medium">{check.ok ? "Passed" : "Failed"}</span>
        <span className="text-muted-foreground">: {check.check}</span>
        {check.detail && <span className="text-muted-foreground"> ({check.detail})</span>}
      </span>
    </li>
  );
}

function Upload({ onDone }: { onDone: (doc: Doc) => void }) {
  const [sending, setSending] = useState(false);
  const upload = async (file: File) => {
    setSending(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const doc = await call<Doc>("/documents", { method: "POST", body: form });
      addToast(doc.duplicate
        ? { type: "info", title: "You uploaded this file before", description: "Showing the first copy." }
        : { type: "success", title: "Received", description: "MIZAN is reading it now." });
      onDone(doc);
    } catch (error) {
      addToast({ type: "error", title: "The file was not uploaded", description: error instanceof Error ? error.message : "Network error" });
    } finally {
      setSending(false);
    }
  };
  return (
    <label
      className={`flex cursor-pointer items-center justify-center gap-2 rounded-xl border-2 border-dashed p-5 text-sm text-muted-foreground transition-colors hover:border-ring/60 hover:bg-muted/40 focus-within:ring-2 focus-within:ring-ring ${sending ? "pointer-events-none opacity-50" : ""}`}
    >
      <input
        type="file"
        accept={ACCEPT}
        className="sr-only"
        disabled={sending}
        aria-label="Upload an invoice"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) void upload(file);
          event.target.value = "";
        }}
      />
      <FileUp className="size-4" aria-hidden />
      {sending ? "Uploading…" : "Choose an invoice: PDF, image, CSV or text, up to 20 MB"}
    </label>
  );
}

function FieldRow({
  name, field, checks, onChange, disabled,
}: {
  name: string;
  field: { value: unknown; quote: string } | undefined;
  checks: Check[];
  onChange: (value: string) => void;
  disabled: boolean;
}) {
  const id = `field-${name.replace(/ /g, "-")}`;
  return (
    <div className="grid gap-1 border-b border-border py-2 last:border-b-0 sm:grid-cols-[10rem_1fr]">
      <label htmlFor={id} className="pt-1.5 text-sm font-medium">{label(name.split(" ").pop() ?? name)}</label>
      <div className="space-y-1">
        <Input id={id} value={shown(field?.value)} onChange={(event) => onChange(event.target.value)} disabled={disabled} />
        {field?.quote
          ? <p className="text-xs text-muted-foreground">Read from: “{field.quote}”</p>
          : field && <p className="text-xs text-muted-foreground">Not quoted from the document</p>}
        {checks.length > 0 && <ul className="space-y-0.5">{checks.map((check) => <Outcome key={check.check} check={check} />)}</ul>}
      </div>
    </div>
  );
}

async function download(doc: Doc) {
  try {
    const response = await authFetch(`${config.API_URL}/documents/${doc.id}/file`);
    if (!response.ok) throw new Error(`Request failed (${response.status})`);
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = doc.name;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
  } catch (error) {
    addToast({ type: "error", title: "The original could not be downloaded", description: error instanceof Error ? error.message : "Network error" });
  }
}

function Detail({ id, onGone }: { id: string; onGone: () => void }) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ["documents", id],
    queryFn: () => call<Doc>(`/documents/${id}`),
    refetchInterval: (q) => (busy(q.state.data?.status) ? 2000 : false),
  });
  const doc = query.data;
  // A draft belongs to the version it was made from: a fresh reading replaces it.
  const [edit, setEdit] = useState<{ of: number; fields: Fields } | null>(null);
  const draft = edit && edit.of === doc?.updated ? edit.fields : null;
  const setDraft = (next: Fields | null) => setEdit(next && doc ? { of: doc.updated, fields: next } : null);
  const [working, setWorking] = useState(false);
  const fields = draft ?? doc?.fields ?? null;

  const act = async (what: string, run: () => Promise<Doc | { removed: boolean }>) => {
    setWorking(true);
    try {
      const result = await run();
      if ("removed" in result) {
        onGone();
      } else {
        queryClient.setQueryData(["documents", id], result);
        setDraft(null);
      }
      void queryClient.invalidateQueries({ queryKey: ["documents", "list"] });
    } catch (error) {
      addToast({ type: "error", title: `${what} did not work`, description: error instanceof Error ? error.message : "Network error" });
    } finally {
      setWorking(false);
    }
  };

  if (query.isLoading) return <p className="text-sm text-muted-foreground">Loading…</p>;
  if (query.isError || !doc) {
    return <p className="text-sm text-muted-foreground">This document could not be loaded: {query.error instanceof Error ? query.error.message : "not found"}.</p>;
  }
  const failed = failedCount(doc.checks);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="min-w-0 truncate font-medium">{doc.name}</h2>
        <Status doc={doc} />
        <span className="text-xs text-muted-foreground">{size(doc.size)}</span>
      </div>

      {busy(doc.status) && <p className="text-sm text-muted-foreground" aria-live="polite">MIZAN is reading this document. This page updates by itself.</p>}
      {doc.status === "failed" && (
        <div role="alert" className="space-y-2 rounded-lg border border-destructive/30 bg-destructive/8 p-3 text-sm">
          <p className="font-medium">{doc.error ?? "It could not be read."}</p>
          <Button size="sm" variant="outline" disabled={working} onClick={() => void act("Reading it again", () => call<Doc>(`/documents/${id}/retry`, { method: "POST" }))}>
            Read it again
          </Button>
        </div>
      )}
      {doc.text_source === "model" && (
        <p className="rounded-lg border border-warning/30 bg-warning/8 p-3 text-sm">
          A model copied the words out of this image, so MIZAN cannot check them against the file itself. Compare them with the original before you confirm.
        </p>
      )}

      {fields && (
        <section aria-labelledby="fields-title" className="space-y-2">
          <h3 id="fields-title" className="text-sm font-medium">
            Fields {failed > 0 ? `(${failed} check${failed === 1 ? "" : "s"} failed)` : "(every check passed)"}
          </h3>
          <div>
            {TOP_FIELDS.map((name: TopField) => (
              <FieldRow
                key={name}
                name={name}
                field={fields[name]}
                checks={checksFor(doc.checks, name)}
                disabled={working}
                onChange={(value) => setDraft(withValue(fields, name, value))}
              />
            ))}
          </div>
          {(fields.lines ?? []).map((line, index) => (
            <fieldset key={index} className="rounded-lg border border-border px-3 pt-1">
              <legend className="px-1 text-xs text-muted-foreground">Line {index + 1}</legend>
              {LINE_FIELDS.map((name: LineField) => (
                <FieldRow
                  key={name}
                  name={`line ${index + 1} ${name}`}
                  field={line[name]}
                  checks={checksFor(doc.checks, `line ${index + 1} ${name}`)}
                  disabled={working}
                  onChange={(value) => setDraft(withValue(fields, [index, name], value))}
                />
              ))}
            </fieldset>
          ))}
          {generalChecks(doc.checks, fields).length > 0 && (
            <ul className="space-y-0.5">{generalChecks(doc.checks, fields).map((check) => <Outcome key={check.check} check={check} />)}</ul>
          )}
          <div className="flex flex-wrap gap-2 pt-2">
            {draft && (
              <Button size="sm" variant="outline" disabled={working} onClick={() => void act("Checking your corrections", () => call<Doc>(`/documents/${id}`, json("PATCH", { fields: draft })))}>
                Check my corrections
              </Button>
            )}
            {doc.status !== "validated" || draft ? (
              <Button size="sm" disabled={working} onClick={() => void act("Confirming", () => call<Doc>(`/documents/${id}/confirm`, json("POST", { fields: draft })))}>
                Confirm {draft ? "with my corrections" : "these fields"}
              </Button>
            ) : null}
            {draft && <Button size="sm" variant="ghost" disabled={working} onClick={() => setDraft(null)}>Undo my changes</Button>}
          </div>
          {failed > 0 && !draft && (
            <p className="text-xs text-muted-foreground">Confirming keeps the failed checks listed beside the document.</p>
          )}
        </section>
      )}

      {doc.text && (
        <details className="rounded-lg border border-border p-3">
          <summary className="cursor-pointer text-sm font-medium">The text MIZAN read</summary>
          <pre className="mt-2 max-h-80 overflow-auto text-xs whitespace-pre-wrap">{doc.text}</pre>
        </details>
      )}

      <div className="flex flex-wrap gap-2 border-t border-border pt-3">
        <Button size="sm" variant="outline" onClick={() => void download(doc)}>Download the original</Button>
        <Button
          size="sm"
          variant="destructive"
          disabled={working}
          onClick={async () => {
            if (!(await confirmDialog({ title: `Delete ${doc.name}?`, description: "The file and everything read from it are forgotten.", destructive: true, confirmLabel: "Delete" }))) return;
            void act("Deleting", () => call<{ removed: boolean }>(`/documents/${id}`, { method: "DELETE" }));
          }}
        >
          Delete
        </Button>
      </div>
    </div>
  );
}

export default function DocumentsPage() {
  const queryClient = useQueryClient();
  const [params, setParams] = useSearchParams();
  const selected = params.get("doc");
  const list = useQuery({
    queryKey: ["documents", "list"],
    queryFn: () => call<{ documents: Doc[] }>("/documents"),
    refetchInterval: (q) => (q.state.data?.documents.some((doc) => busy(doc.status)) ? 2000 : false),
  });
  const documents = list.data?.documents ?? [];
  const open = (id: string | null) => setParams(id ? { doc: id } : {}, { replace: true });

  return (
    <div className="page-body space-y-4">
      <div>
        <PageTitle>Documents</PageTitle>
        <p className="page-description">
          Invoices read into fields. Every value must be in the document's own words and the numbers must add up; what does not pass waits for you.
        </p>
      </div>
      <Upload
        onDone={(doc) => {
          void queryClient.invalidateQueries({ queryKey: ["documents", "list"] });
          open(doc.id);
        }}
      />
      <div className="grid gap-4 lg:grid-cols-[20rem_1fr]">
        <section aria-labelledby="documents-title" className="card space-y-2 p-3">
          <h2 id="documents-title" className="font-medium">Your documents ({documents.length})</h2>
          {list.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
          {list.isError && (
            <p role="alert" className="text-sm text-muted-foreground">
              Your documents could not be loaded: {list.error instanceof Error ? list.error.message : "network error"}.{" "}
              <button type="button" className="underline" onClick={() => void list.refetch()}>Try again</button>
            </p>
          )}
          {list.data && documents.length === 0 && (
            <p className="text-sm text-muted-foreground">None yet. Upload an invoice above and MIZAN reads it for you.</p>
          )}
          <ul className="space-y-1">
            {documents.map((doc) => (
              <li key={doc.id}>
                <button
                  type="button"
                  onClick={() => open(doc.id)}
                  aria-current={doc.id === selected ? "true" : undefined}
                  className={`flex w-full flex-col gap-1 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none ${doc.id === selected ? "bg-muted" : ""}`}
                >
                  <span className="truncate font-medium">{doc.name}</span>
                  <span className="flex items-center gap-2">
                    <Status doc={doc} />
                    <span className="text-xs text-muted-foreground">{new Date(doc.created * 1000).toLocaleDateString()}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
        <section aria-label="The document" className="card min-w-0 p-4">
          {selected
            ? <Detail key={selected} id={selected} onGone={() => open(null)} />
            : <p className="text-sm text-muted-foreground">Choose a document to see its fields and the checks MIZAN ran on them.</p>}
        </section>
      </div>
    </div>
  );
}
