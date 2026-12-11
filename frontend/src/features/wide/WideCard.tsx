/**
 * The confirm card of a wide research run (docs/wide-research.md): the items, the columns
 * and the cost estimate, before anything runs. A proposed run's items and columns can be
 * changed here (the estimate is redone); Start puts it on the task queue, or is refused
 * with the numbers when it would cost more than the money left. Once a run has started
 * the card shows its progress and a link to the live table. The chat shows this card
 * under a wide_research answer; the page /research/wide shows it for a proposed run.
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { edit, getRun, start, WideError, type RunPage } from "./api";
import {
  COLUMN_TYPES, active, columnsOut, deenWords, estimateWords, finished, foundWords, itemsFrom, money, runWords, scriptureColumnWords, sourcesWords,
  type Column, type ColumnType, type Run,
} from "./logic";

const field = "rounded-lg border border-input bg-background px-2 py-1.5 text-sm focus-ring";
const SHOWN = 12;

function sameColumns(a: Column[], b: Column[]): boolean {
  return JSON.stringify(columnsOut(a)) === JSON.stringify(columnsOut(b));
}

function ColumnsEditor({ columns, onChange, disabled }: { columns: Column[]; onChange: (next: Column[]) => void; disabled: boolean }) {
  const change = (index: number, patch: Partial<Column>) => onChange(columns.map((column, n) => (n === index ? { ...column, ...patch } : column)));
  return (
    <div className="space-y-2">
      {columns.map((column, index) => (
        <div key={index} className="grid gap-2 rounded-lg border border-border p-2 sm:grid-cols-[1fr_8rem_auto]">
          <Input aria-label={`Column ${index + 1} name`} value={column.name} maxLength={60} disabled={disabled}
            onChange={(event) => change(index, { name: event.target.value })} />
          <select aria-label={`Column ${index + 1} type`} className={field} value={column.type} disabled={disabled}
            onChange={(event) => change(index, { type: event.target.value as ColumnType })}>
            {COLUMN_TYPES.map((type) => <option key={type} value={type}>{type}</option>)}
          </select>
          <Button size="sm" variant="ghost" aria-label={`Remove column ${column.name || index + 1}`} disabled={disabled}
            onClick={() => onChange(columns.filter((_, n) => n !== index))}>
            <X className="size-4" aria-hidden />
          </Button>
          <Input className="sm:col-span-3" aria-label={`Column ${index + 1} description`} placeholder="What goes in it (optional)"
            value={column.description} maxLength={200} disabled={disabled}
            onChange={(event) => change(index, { description: event.target.value })} />
        </div>
      ))}
      {columns.length === 0 && <p className="text-sm text-muted-foreground">No columns yet. Add one for each thing to find about every item.</p>}
      {columns.length < 12 && (
        <Button size="sm" variant="outline" disabled={disabled}
          onClick={() => onChange([...columns, { name: "", type: "text", description: "" }])}>
          <Plus className="size-4" aria-hidden /> Add a column
        </Button>
      )}
    </div>
  );
}

function Progress({ run }: { run: Run }) {
  const done = finished(run);
  return (
    <div className="space-y-2">
      <p className="text-sm" aria-live="polite">
        <span className="font-medium">{runWords(run)}</span>
        <span className="text-muted-foreground"> · {run.counts.done} of {run.total} rows done · {money(run.cost_usd)} spent</span>
      </p>
      <progress
        aria-label="Rows finished"
        value={done}
        max={Math.max(1, run.total)}
        className="block h-2 w-full appearance-none overflow-hidden rounded-full bg-muted [&::-moz-progress-bar]:bg-primary [&::-webkit-progress-bar]:bg-muted [&::-webkit-progress-value]:bg-primary"
      />
    </div>
  );
}

export function WideCard({ runId, onStarted, table = true }: { runId: string; onStarted?: (run: Run) => void; table?: boolean }) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ["wide", runId],
    queryFn: () => getRun(runId),
    refetchInterval: (q) => (active(q.state.data?.run) ? 2000 : false),
  });
  const data = query.data;
  // A draft belongs to the version of the run it was made from.
  const [draft, setDraft] = useState<{ of: number; columns: Column[] } | null>(null);
  const [itemsDraft, setItemsDraft] = useState<{ of: number; text: string } | null>(null);
  const [working, setWorking] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);

  if (query.isLoading) return <p className="text-sm text-muted-foreground">Loading the plan…</p>;
  if (query.isError || !data) {
    return (
      <p role="alert" className="text-sm text-muted-foreground">
        This run could not be loaded: {query.error instanceof Error ? query.error.message : "not found"}.{" "}
        <button type="button" className="underline focus-ring" onClick={() => void query.refetch()}>Try again</button>
      </p>
    );
  }
  const { run, rows } = data;
  const columns = draft && draft.of === run.updated ? draft.columns : run.columns;
  const columnsChanged = !sameColumns(columns, run.columns);
  const itemsText = itemsDraft && itemsDraft.of === run.updated ? itemsDraft.text : null;

  const update = (next: Partial<RunPage>) => {
    queryClient.setQueryData<RunPage>(["wide", runId], (old) => (old ? { ...old, ...next } : old));
    void queryClient.invalidateQueries({ queryKey: ["wide", "list"] });
  };
  const act = async (what: () => Promise<void>) => {
    setWorking(true);
    setRefusal(null);
    try {
      await what();
    } catch (error) {
      setRefusal(error instanceof Error ? error.message : "Network error: try again");
    } finally {
      setWorking(false);
    }
  };
  const saveColumns = () => act(async () => {
    const planned = await edit(runId, { columns: columnsOut(columns) });
    update({ run: planned.run, rows: planned.rows });
    setDraft(null);
  });
  const saveItems = (text: string) => act(async () => {
    const items = itemsFrom(text);
    if (items.length === 0) throw new WideError("Give at least one item, one per line", 422, "wide_no_items");
    const planned = await edit(runId, { items });
    update({ run: planned.run, rows: planned.rows, total: planned.run.total });
    setItemsDraft(null);
  });
  const begin = () => act(async () => {
    const started = await start(runId);
    update({ run: started.run });
    onStarted?.(started.run);
  });

  if (run.state !== "proposed") {
    return (
      <section aria-label="Wide research" className="space-y-3 rounded-xl border border-border bg-card p-4">
        <h2 className="font-medium">Wide research</h2>
        <p className="line-clamp-2 text-sm text-muted-foreground">{run.request}</p>
        <Progress run={run} />
        {run.error && <p className="text-sm text-muted-foreground">{run.error}</p>}
        {table && (
          <Link to={`/research/wide?run=${run.id}`} className="inline-flex min-h-6 items-center text-sm text-brand underline-offset-4 hover:underline focus-ring">
            Open the table
          </Link>
        )}
      </section>
    );
  }

  const estimate = run.estimate;
  const empty = columns.length === 0 || columns.some((column) => !column.name.trim());
  return (
    <section aria-label="Wide research plan" className="space-y-4 rounded-xl border border-border bg-card p-4">
      <div className="space-y-1">
        <h2 className="font-medium">Check the plan, then start</h2>
        <p className="text-sm text-muted-foreground">
          One helper with a fresh start researches each item. A value counts as checked only when MIZAN finds it in a sentence about the item on a page the helper opened; a yes or no is shown as the helper's reading; anything else reads “not verified” or “not found”.
        </p>
        <p className="line-clamp-3 text-sm">“{run.request}”</p>
        {deenWords(run) && <p className="rounded-lg border border-border bg-muted/50 p-2 text-sm">{deenWords(run)}</p>}
        {scriptureColumnWords(run) && <p className="rounded-lg border border-border bg-muted/50 p-2 text-sm">{scriptureColumnWords(run)}</p>}
        {sourcesWords(run) && <p className="rounded-lg border border-border bg-muted/50 p-2 text-sm">{sourcesWords(run)}</p>}
      </div>

      <div className="space-y-2">
        <h3 className="text-sm font-medium">Items ({run.total})</h3>
        {itemsText === null ? (
          <>
            <ul className="flex flex-wrap gap-1.5">
              {rows.slice(0, SHOWN).map((row) => (
                <li key={row.idx}
                  className={row.origin === "found" ? "rounded-full border border-dashed border-border px-2 py-0.5 text-xs" : "rounded-full bg-muted px-2 py-0.5 text-xs"}>
                  {row.name}
                  {row.origin === "found" && <span className="text-muted-foreground"> · found</span>}
                </li>
              ))}
              {run.total > SHOWN && <li className="px-1 py-0.5 text-xs text-muted-foreground">and {run.total - SHOWN} more</li>}
            </ul>
            {foundWords(rows) && <p className="text-sm text-muted-foreground">{foundWords(rows)}</p>}
            <Button size="sm" variant="outline" disabled={working}
              onClick={() => setItemsDraft({ of: run.updated, text: rows.map((row) => row.name).join("\n") })}>
              Change the items
            </Button>
          </>
        ) : (
          <div className="space-y-2">
            <label htmlFor={`wide-items-${run.id}`} className="text-sm">Items, one per line</label>
            <Textarea id={`wide-items-${run.id}`} rows={6} value={itemsText} disabled={working}
              onChange={(event) => setItemsDraft({ of: run.updated, text: event.target.value })} />
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="outline" disabled={working} onClick={() => void saveItems(itemsText)}>Save the items</Button>
              <Button size="sm" variant="ghost" disabled={working} onClick={() => setItemsDraft(null)}>Cancel</Button>
            </div>
          </div>
        )}
      </div>

      <div className="space-y-2">
        <h3 className="text-sm font-medium">Columns</h3>
        <ColumnsEditor columns={columns} disabled={working} onChange={(next) => setDraft({ of: run.updated, columns: next })} />
        {columnsChanged && (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" disabled={working || empty} onClick={() => void saveColumns()}>Save the columns</Button>
            <Button size="sm" variant="ghost" disabled={working} onClick={() => setDraft(null)}>Undo my changes</Button>
          </div>
        )}
      </div>

      {estimate && (
        <div className="space-y-1">
          <h3 className="text-sm font-medium">Cost</h3>
          <p className="text-sm">{estimateWords(estimate)}</p>
          {estimate.refused && (
            <p className="rounded-lg border border-warning/40 bg-warning/8 p-2 text-sm">
              That is more than the money you have left, so Start will be refused: remove items, or raise your limit in Settings → Spending.
            </p>
          )}
        </div>
      )}

      {refusal && <p role="alert" className="rounded-lg border border-destructive/40 p-2 text-sm text-destructive">{refusal}</p>}

      <div className="flex flex-wrap items-center gap-2">
        <Button disabled={working || columnsChanged || itemsText !== null || run.columns.length === 0} onClick={() => void begin()}>
          {working ? "Working…" : `Start: ${run.total} row${run.total === 1 ? "" : "s"}`}
        </Button>
        {(columnsChanged || itemsText !== null) && <span className="text-xs text-muted-foreground">Save or undo your changes first.</span>}
        {run.columns.length === 0 && !columnsChanged && <span className="text-xs text-muted-foreground">Add at least one column first.</span>}
      </div>
    </section>
  );
}

export default WideCard;
