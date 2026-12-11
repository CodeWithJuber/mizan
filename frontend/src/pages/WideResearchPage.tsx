/**
 * Wide research (docs/wide-research.md): the same few facts about many items, each item
 * researched by its own read-only helper, every value with the page and the sentence it
 * came from. Plan a table (items from your words, a pasted table or a CSV), check the
 * items, columns and cost on the card, start it, and come back to the live table.
 */
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { getRun, listRuns, plan } from "../features/wide/api";
import { WideCard } from "../features/wide/WideCard";
import { WideTable } from "../features/wide/WideTable";
import { money, runWords, type Run } from "../features/wide/logic";

const CSV_BYTES = 1024 * 1024;

function PlanForm({ onPlanned }: { onPlanned: (id: string) => void }) {
  const [request, setRequest] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!request.trim()) {
      setError("Say what to find, for example “Find the founders, funding and pricing of these companies: …”.");
      return;
    }
    if (file && file.size > CSV_BYTES) {
      setError("The CSV is larger than 1 MB: keep the items' column and a few more.");
      return;
    }
    setSending(true);
    try {
      const csv = file ? await file.text() : undefined;
      const planned = await plan({ request: request.trim(), ...(csv !== undefined ? { csv } : {}) });
      onPlanned(planned.run.id);
    } catch (failed) {
      setError(failed instanceof Error ? failed.message : "Network error: try again");
    } finally {
      setSending(false);
    }
  };

  return (
    <form onSubmit={(event) => void submit(event)} className="space-y-3 rounded-xl border border-border bg-card p-4" aria-labelledby="wide-plan-title">
      <h2 id="wide-plan-title" className="font-medium">Plan a table</h2>
      <div className="space-y-1.5">
        <label htmlFor="wide-request" className="text-sm">What to find, and for which items</label>
        <Textarea
          id="wide-request"
          rows={5}
          value={request}
          disabled={sending}
          onChange={(event) => setRequest(event.target.value)}
          placeholder={"Find the founders, funding and pricing of these companies:\n- Stripe\n- Plaid\n- Ramp"}
        />
        <p className="text-xs text-muted-foreground">
          Name the items in a list, paste a table, or attach a CSV. With no items named, MIZAN searches once and marks what it found.
        </p>
      </div>
      <div className="space-y-1.5">
        <label htmlFor="wide-csv" className="text-sm">Or attach a CSV of the items (the first column names them)</label>
        <input
          id="wide-csv"
          type="file"
          accept=".csv,text/csv"
          disabled={sending}
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          className="block w-full text-sm text-muted-foreground file:mr-3 file:min-h-8 file:rounded-lg file:border file:border-border file:bg-background file:px-3 file:text-sm file:text-foreground focus-ring"
        />
      </div>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <Button type="submit" disabled={sending}>{sending ? "Planning…" : "Plan the table"}</Button>
      <p className="text-xs text-muted-foreground">Nothing runs yet: you check the items, the columns and the cost first.</p>
    </form>
  );
}

function RunLine({ run }: { run: Run }) {
  return (
    <li className="border-t border-border first:border-t-0">
      <Link to={`/research/wide?run=${run.id}`} className="block space-y-0.5 p-3 hover:bg-muted/40 focus-ring">
        <span className="line-clamp-2 text-sm">{run.request}</span>
        <span className="block text-xs text-muted-foreground">
          {runWords(run)} · {run.counts.done} of {run.total} rows done · {money(run.cost_usd)}
        </span>
      </Link>
    </li>
  );
}

function Runs() {
  const query = useQuery({ queryKey: ["wide", "list"], queryFn: listRuns });
  const runs = query.data?.runs ?? [];
  return (
    <section aria-labelledby="wide-runs-title" className="space-y-2">
      <h2 id="wide-runs-title" className="font-medium">Your runs</h2>
      {query.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
      {query.isError && (
        <p role="alert" className="text-sm text-muted-foreground">
          Your runs could not be loaded: {query.error instanceof Error ? query.error.message : "network error"}.{" "}
          <button type="button" className="underline focus-ring" onClick={() => void query.refetch()}>Try again</button>
        </p>
      )}
      {query.isSuccess && runs.length === 0 && (
        <p className="text-sm text-muted-foreground">No runs yet. Plan a table above, or ask for one in a chat.</p>
      )}
      {runs.length > 0 && <ul className="rounded-xl border border-border bg-card">{runs.map((run) => <RunLine key={run.id} run={run} />)}</ul>}
    </section>
  );
}

function OneRun({ runId }: { runId: string }) {
  // The card and the table share this query: once Start answers, the table shows.
  const query = useQuery({ queryKey: ["wide", runId], queryFn: () => getRun(runId) });
  if (query.isLoading) return <p className="text-sm text-muted-foreground">Loading…</p>;
  if (query.data?.run.state === "proposed") return <WideCard runId={runId} table={false} />;
  return <WideTable runId={runId} />;
}

export default function WideResearchPage() {
  const [params, setParams] = useSearchParams();
  const runId = params.get("run");
  return (
    <div className="page-body space-y-4">
      <p className="page-description">
        The same facts about many items, as a table. Each item is researched by its own helper with a fresh start, and every value comes with the page and the sentence it was read from.
      </p>
      {runId ? (
        <>
          <Link to="/research/wide" className="inline-flex min-h-6 items-center gap-1 text-sm text-muted-foreground hover:text-foreground focus-ring">
            <ArrowLeft className="size-4" aria-hidden /> All runs
          </Link>
          <OneRun key={runId} runId={runId} />
        </>
      ) : (
        <>
          <PlanForm onPlanned={(id) => setParams({ run: id })} />
          <Runs />
        </>
      )}
    </div>
  );
}
