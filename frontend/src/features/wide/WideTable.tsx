/**
 * The live table of a wide research run (docs/wide-research.md): a row per item, its
 * status (waiting, working, done, failed, skipped) and, per column, the value with the
 * page and the sentence it came from, or "not found". It asks again every 2 seconds
 * while helpers work; Stop, Retry and the CSV export act on the run.
 */
import { useEffect, useReducer, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, RotateCcw, Square } from "lucide-react";
import { Button } from "@/components/ui/button";
import { confirmDialog } from "@/components/ui/confirm";
import { addToast } from "../../components/Toast";
import { exportCsv, getRun, retry, stop, WideError, type RunPage } from "./api";
import {
  EMPTY, active, arabic, canStop, cellCheck, cellText, checkWords, finished, gradeWords, host, link, missingWhy, money,
  retryable, retryExtra, rowTone, rowWords, runWords, tableReducer, type Cell, type Column, type Row,
} from "./logic";

function CellView({ cell, column }: { cell: Cell | undefined; column: Column }) {
  if (!cell?.found) {
    return (
      <span className="text-muted-foreground" title={missingWhy(cell)}>
        {cellText(cell, column.type)}<span className="sr-only">: {missingWhy(cell)}</span>
      </span>
    );
  }
  const text = cellText(cell, column.type);
  const href = column.type === "url" ? link(text) : undefined;
  const source = link(cell.source);
  const graded = gradeWords(cell.grades);
  const check = cellCheck(cell);
  return (
    <div className="space-y-0.5">
      {href
        ? <a href={href} target="_blank" rel="noreferrer noopener" className="break-all text-brand underline-offset-4 hover:underline focus-ring">{text}</a>
        : arabic(text)
          ? <p dir="rtl" className="font-arabic text-base leading-loose break-words">{text}</p>
          : <span className="break-words">{text}</span>}
      {cell.reference && (
        <p className="text-xs text-muted-foreground">
          {cell.reference}<span className="sr-only"> (quoted from MIZAN's own {cell.from_source === "hadith" ? "hadith" : "Quran"} source)</span>
        </p>
      )}
      {graded && <p className="text-xs text-muted-foreground">Graded: {graded}</p>}
      {check && (cell.note === "reading"
        ? <p className="text-xs font-medium text-muted-foreground">{check}</p>
        : <span className="sr-only">{check}</span>)}
      {source && (
        <a href={source} target="_blank" rel="noreferrer noopener"
          className="flex min-h-6 items-center text-xs text-muted-foreground underline underline-offset-2 hover:text-foreground focus-ring">
          {host(source)}<span className="sr-only"> (the page this value came from)</span>
        </a>
      )}
      {cell.quote && <p className="line-clamp-2 text-xs text-muted-foreground">“{cell.quote}”</p>}
    </div>
  );
}

function RowView({ row, columns }: { row: Row; columns: Column[] }) {
  return (
    <tr className="border-t border-border align-top">
      <th scope="row" className="p-2 text-left font-medium">
        <span className="break-words">{row.name}</span>
      </th>
      <td className="p-2">
        <span className={`inline-block whitespace-nowrap rounded-full px-2 py-0.5 text-xs ${rowTone(row.status)}`}>{rowWords(row.status)}</span>
        {row.error && row.status !== "done" && <p className="mt-1 text-xs text-muted-foreground">{row.error}</p>}
      </td>
      {columns.map((column) => (
        <td key={column.key ?? column.name} className="min-w-40 p-2">
          {row.status === "done"
            ? <CellView cell={row.cells?.[column.key ?? ""]} column={column} />
            : <span className="text-muted-foreground" aria-label="No value yet">–</span>}
        </td>
      ))}
    </tr>
  );
}

export function WideTable({ runId }: { runId: string }) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ["wide", runId],
    queryFn: () => getRun(runId),
    refetchInterval: (q) => (active(q.state.data?.run) ? 2000 : false),
  });
  const [table, dispatch] = useReducer(tableReducer, EMPTY);
  const [working, setWorking] = useState(false);

  useEffect(() => {
    if (query.data) dispatch({ type: "page", run: query.data.run, rows: query.data.rows });
  }, [query.data]);

  const run = table.run?.id === runId ? table.run : null;
  if (query.isLoading && !run) return <p className="text-sm text-muted-foreground">Loading the table…</p>;
  if (!run) {
    return (
      <p role="alert" className="text-sm text-muted-foreground">
        This run could not be loaded: {query.error instanceof Error ? query.error.message : "not found"}.{" "}
        <button type="button" className="underline focus-ring" onClick={() => void query.refetch()}>Try again</button>
      </p>
    );
  }

  const act = async (what: string, call: () => Promise<{ run: RunPage["run"] } | null>) => {
    setWorking(true);
    try {
      const answer = await call();
      if (!answer) return;
      dispatch({ type: "run", run: answer.run });
      await queryClient.invalidateQueries({ queryKey: ["wide", runId] });
      void queryClient.invalidateQueries({ queryKey: ["wide", "list"] });
    } catch (error) {
      addToast({ type: "error", title: `${what} did not work`, description: error instanceof Error ? error.message : "Network error" });
    } finally {
      setWorking(false);
    }
  };
  // Retry spends from the run's own cap; beyond it the server names the extra, and only
  // the person's yes to that figure sends it.
  const retryRows = async () => {
    try {
      return await retry(runId);
    } catch (error) {
      const extra = error instanceof WideError ? retryExtra(error.detail) : null;
      if (extra === null || !(error instanceof Error)) throw error;
      const yes = await confirmDialog({ title: "Allow more for this run?", description: error.message, confirmLabel: `Allow ${money(extra)} more` });
      return yes ? retry(runId, extra) : null;
    }
  };
  const again = retryable(run);
  const done = finished(run);

  return (
    <section aria-label="Wide research table" className="min-w-0 space-y-3">
      <div className="space-y-1">
        <p className="line-clamp-2 text-sm">“{run.request}”</p>
        <p className="text-sm" aria-live="polite">
          <span className="font-medium">{runWords(run)}</span>
          <span className="text-muted-foreground">
            {" "}· {run.counts.done} of {run.total} rows done
            {run.counts.failed ? ` · ${run.counts.failed} failed` : ""}
            {run.counts.skipped ? ` · ${run.counts.skipped} skipped` : ""}
            {" "}· {money(run.cost_usd)} of {money(run.cap_usd)} spent
          </span>
        </p>
        {active(run) && <p className="text-xs text-muted-foreground">You can close this tab: the run goes on, and MIZAN tells you when it is done.</p>}
        {run.error && <p className="text-sm text-muted-foreground">{run.error}</p>}
      </div>

      <div className="flex flex-wrap gap-2">
        {canStop(run) && (
          <Button size="sm" variant="outline" disabled={working} onClick={async () => {
            if (!(await confirmDialog({ title: "Stop this run?", description: "No waiting row starts, and the helpers that are working stop. Finished rows are kept; Retry tries the rest later.", confirmLabel: "Stop" }))) return;
            void act("Stopping", () => stop(runId));
          }}>
            <Square className="size-4" aria-hidden /> Stop
          </Button>
        )}
        {again > 0 && (
          <Button size="sm" variant="outline" disabled={working} onClick={() => void act("Trying again", retryRows)}>
            <RotateCcw className="size-4" aria-hidden /> Retry {again} row{again === 1 ? "" : "s"}
          </Button>
        )}
        <Button size="sm" variant="outline" disabled={working || done === 0} onClick={async () => {
          try {
            await exportCsv(runId);
          } catch (error) {
            addToast({ type: "error", title: "The CSV was not saved", description: error instanceof Error ? error.message : "Network error" });
          }
        }}>
          <Download className="size-4" aria-hidden /> Export CSV
        </Button>
      </div>

      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full text-sm">
          <caption className="sr-only">One row per item; each value with the page and the sentence it came from</caption>
          <thead className="bg-muted/50 text-left">
            <tr>
              <th scope="col" className="p-2 font-medium">Item</th>
              <th scope="col" className="p-2 font-medium">Status</th>
              {run.columns.map((column) => (
                <th key={column.key ?? column.name} scope="col" className="p-2 font-medium" title={column.description || undefined}>{column.name}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row) => <RowView key={row.idx} row={row} columns={run.columns} />)}
          </tbody>
        </table>
        {table.rows.length === 0 && <p className="p-3 text-sm text-muted-foreground">This run has no rows.</p>}
      </div>
      {checkWords(run) && (
        <div className="space-y-1 text-xs text-muted-foreground">
          <p className="text-sm text-foreground">{checkWords(run)}</p>
          <p>
            In the page's own words: MIZAN found the value in the page's own sentence about the item, on a page the helper
            opened; that sentence is shown under it. The helper's reading: a yes or no the helper read from such a sentence;
            the sentence is shown, but MIZAN did not check the answer. Not verified: no such sentence holds the value, so it
            is left out.
          </p>
        </div>
      )}
    </section>
  );
}

export default WideTable;
