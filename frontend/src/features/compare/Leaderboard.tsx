/**
 * The Compare leaderboard (docs/compare.md): models ranked by blind votes, each with its
 * score (log strength), a 95 % bootstrap interval and its rounds, wins, losses and ties.
 * Your own votes, or (administrators) everyone's. "Delete my votes" removes only yours.
 */

import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import type { ApiClient } from "../../types";
import { ChoiceSelect } from "../../components/ChoiceSelect";
import { Button } from "../../components/ui/button";
import { confirmDialog } from "../../components/ui/confirm";
import { Label } from "../../components/ui/label";
import { Skeleton } from "../../components/ui/skeleton";
import {
  chartRows,
  intervalText,
  parseBoard,
  recordText,
  signed,
  type Board,
  type Scope,
} from "./logic";

const IntervalChart = lazy(() => import("./IntervalChart"));

const SCOPES = [
  { value: "me", label: "My votes" },
  { value: "all", label: "Everyone's votes" },
];

export function Leaderboard({
  api,
  isAdmin,
  onStart,
}: {
  api: ApiClient;
  isAdmin: boolean;
  /** Takes the person to the blind compare form. */
  onStart: () => void;
}) {
  const [scope, setScope] = useState<Scope>("me");
  const [board, setBoard] = useState<Board | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  const load = useCallback(
    () =>
      api
        .get(`/compare/leaderboard?scope=${scope}`)
        .then((data) => {
          setBoard(parseBoard(data));
          setError(null);
        })
        .catch((e: unknown) => {
          setBoard(null);
          setError(e instanceof Error ? e.message : String(e));
        }),
    [api, scope],
  );

  useEffect(() => {
    void load();
  }, [load]);

  async function deleteMine() {
    const ok = await confirmDialog({
      title: "Delete all your votes?",
      description:
        "Your leaderboard starts again from nothing. Nobody else's votes change, and this cannot be undone.",
      confirmLabel: "Delete my votes",
      destructive: true,
    });
    if (!ok) return;
    setDeleting(true);
    setStatus(null);
    try {
      const data = await api.del("/compare/votes");
      const deleted = typeof data.deleted === "number" ? data.deleted : 0;
      setStatus(deleted === 1 ? "Deleted 1 vote." : `Deleted ${deleted} votes.`);
      await load();
    } catch (e) {
      setStatus(`Your votes were not deleted: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setDeleting(false);
    }
  }

  const empty = board !== null && board.models.length === 0 && board.unrated.length === 0;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        {isAdmin ? (
          <div className="w-48 space-y-1">
            <Label htmlFor="compare-scope">Votes</Label>
            <ChoiceSelect
              id="compare-scope"
              value={scope}
              choices={SCOPES}
              onChange={(value) => setScope(value === "all" ? "all" : "me")}
            />
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">Ranked by your own blind votes.</p>
        )}
        <Button variant="destructive" size="sm" disabled={deleting} onClick={deleteMine}>
          {deleting ? "Deleting…" : "Delete my votes"}
        </Button>
      </div>

      {status && <output className="block text-sm text-muted-foreground">{status}</output>}

      {error && (
        <div role="alert" className="space-y-2 rounded-lg border border-destructive/60 p-3 text-sm">
          <p>The leaderboard could not be loaded: {error}</p>
          <Button variant="outline" size="sm" onClick={() => void load()}>
            Try again
          </Button>
        </div>
      )}

      {board === null && !error && (
        <div className="space-y-2" aria-busy="true" aria-label="Loading the leaderboard">
          <Skeleton className="h-6 w-full" />
          <Skeleton className="h-6 w-full" />
          <Skeleton className="h-6 w-2/3" />
        </div>
      )}

      {empty && (
        <div className="space-y-2 rounded-lg border border-border bg-card p-4 text-sm">
          <p className="font-medium">Compare two models and vote to start the leaderboard</p>
          <p className="text-muted-foreground">
            Send one prompt to two to four models, read the answers without their names, and
            pick the better one before you reveal them. Only that first vote counts.
          </p>
          <Button variant="outline" size="sm" onClick={onStart}>
            Start a comparison
          </Button>
        </div>
      )}

      {board !== null && board.models.length > 0 && (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="sr-only">
                Models ranked by {board.scope === "all" ? "everyone's" : "your"} blind votes
              </caption>
              <thead className="text-left text-xs text-muted-foreground">
                <tr>
                  <th scope="col" className="py-1 pr-3 font-medium">Model</th>
                  <th scope="col" className="py-1 pr-3 font-medium">Score</th>
                  <th scope="col" className="py-1 pr-3 font-medium">95 % interval</th>
                  <th scope="col" className="py-1 pr-3 font-medium">Rounds</th>
                  <th scope="col" className="py-1 font-medium">W / L / T</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {board.models.map((row) => (
                  <tr key={row.model}>
                    <th scope="row" className="py-1.5 pr-3 text-left font-medium break-all">
                      {row.model}
                    </th>
                    <td className="py-1.5 pr-3 tabular-nums">{signed(row.score)}</td>
                    <td className="py-1.5 pr-3 text-xs tabular-nums whitespace-nowrap">{intervalText(row)}</td>
                    <td className="py-1.5 pr-3 tabular-nums">{row.rounds}</td>
                    <td className="py-1.5 tabular-nums whitespace-nowrap">{recordText(row)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <Suspense fallback={<Skeleton className="h-32 w-full" />}>
            <IntervalChart rows={chartRows(board)} />
          </Suspense>

          <p className="text-xs text-muted-foreground">
            {board.rounds} {board.rounds === 1 ? "round" : "rounds"} · tie parameter ν{" "}
            {board.tie_param.toFixed(2)}. A score 0.69 higher means a model beats the other about
            twice as often as it loses to it. Intervals come from resampling the votes, so they
            are approximate.
          </p>
          {board.pseudo_count && (
            <p className="text-xs text-muted-foreground">
              Some models have not yet both won and lost against the others, so every score is
              pulled a little toward the average until they have.
            </p>
          )}
        </>
      )}

      {board !== null && board.unrated.length > 0 && (
        <div className="space-y-1 text-sm">
          <p className="font-medium">Not rated yet</p>
          <p className="text-xs text-muted-foreground">
            A model needs a win or a tie before it can be given a score.
          </p>
          <ul className="space-y-0.5 text-xs">
            {board.unrated.map((row) => (
              <li key={row.model}>
                <span className="font-medium break-all">{row.model}</span>{" "}
                <span className="text-muted-foreground tabular-nums">
                  · {row.rounds} {row.rounds === 1 ? "round" : "rounds"} · W / L / T {recordText(row)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
