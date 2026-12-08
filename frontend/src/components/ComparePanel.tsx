/**
 * ComparePanel — blind compare of two to four models, and the leaderboard of your votes
 * (docs/compare.md).
 *
 * POST /api/compare {prompt, models} → answers labelled A–D, the models hidden. The
 * person votes (a label or a tie) with the first reveal, POST /api/compare/{id}/reveal
 * {choice}; once the models are shown a vote no longer counts (the server answers 409).
 * "Judge + merge" reveals with the judge rubric and takes no vote. The Leaderboard tab
 * ranks the models by the votes kept.
 */

import { useState } from "react";
import type { ApiClient } from "../types";
import { useIsAdmin } from "../app/auth";
import { ApiError } from "../hooks/useApi";
import { Leaderboard } from "../features/compare/Leaderboard";
import {
  LABELS,
  TIE,
  detailCode,
  detailMessage,
  voteOutcome,
  type BlindResult,
  type Reveal,
} from "../features/compare/logic";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "./ui/tabs";
import { Textarea } from "./ui/textarea";

type Tab = "compare" | "leaderboard";

function errorText(e: unknown): string {
  if (e instanceof ApiError) return detailMessage(e.detail) ?? e.message;
  return e instanceof Error ? e.message : String(e);
}

function asReveal(data: Record<string, unknown>): Reveal {
  return {
    mapping: (data.mapping as Record<string, string>) ?? {},
    user_choice: typeof data.user_choice === "string" ? data.user_choice : null,
    vote_recorded: data.vote_recorded === true,
    reason: typeof data.reason === "string" ? data.reason : null,
    judge: (data.judge as Reveal["judge"]) ?? null,
    merged_answer: typeof data.merged_answer === "string" ? data.merged_answer : null,
  };
}

export default function ComparePanel({ api }: { api: ApiClient }) {
  const isAdmin = useIsAdmin();
  const [tab, setTab] = useState<Tab>("compare");
  const [prompt, setPrompt] = useState("");
  const [modelInputs, setModelInputs] = useState(["", ""]);
  const [compareId, setCompareId] = useState<string | null>(null);
  const [results, setResults] = useState<BlindResult[]>([]);
  const [revealed, setRevealed] = useState<Reveal | null>(null);
  // Set when the server refused a vote because the models were already shown.
  const [refused, setRefused] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const models = modelInputs.map((m) => m.trim()).filter(Boolean);

  function setModel(i: number, v: string) {
    const next = [...modelInputs];
    next[i] = v;
    setModelInputs(next);
  }

  async function runCompare() {
    setError(null);
    setRevealed(null);
    setRefused(null);
    if (models.length < 2) {
      setError("Enter at least two model ids (up to four).");
      return;
    }
    setRunning(true);
    try {
      const data = await api.post("/compare", { prompt, models: models.slice(0, 4) });
      setCompareId(typeof data.compare_id === "string" ? data.compare_id : null);
      setResults(Array.isArray(data.results) ? (data.results as BlindResult[]) : []);
    } catch (e) {
      setError(`The comparison did not run: ${errorText(e)}`);
    } finally {
      setRunning(false);
    }
  }

  async function reveal(body: { choice?: string; judge?: boolean }) {
    if (!compareId) return;
    setError(null);
    setBusy(true);
    try {
      setRevealed(asReveal(await api.post(`/compare/${compareId}/reveal`, body)));
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && detailCode(e.detail) === "already_revealed") {
        // Shown elsewhere first (another tab): show the models, say the vote did not count.
        setRefused(errorText(e));
        try {
          setRevealed(asReveal(await api.post(`/compare/${compareId}/reveal`, {})));
        } catch (again) {
          setError(`The models could not be shown: ${errorText(again)}`);
        }
      } else {
        setError(`The models were not revealed: ${errorText(e)}`);
      }
    } finally {
      setBusy(false);
    }
  }

  const outcome = revealed ? voteOutcome(revealed) : null;
  const labels = results.map((r) => r.label).filter((label) => (LABELS as readonly string[]).includes(label));

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-base font-semibold">Compare models</h2>
        <p className="text-sm text-muted-foreground">
          One prompt to two to four models, answers shown without their names. Your vote counts
          only before you reveal them.
        </p>
      </div>

      <Tabs value={tab} onValueChange={(value) => setTab(value === "leaderboard" ? "leaderboard" : "compare")}>
        <TabsList>
          <TabsTrigger value="compare">Compare</TabsTrigger>
          <TabsTrigger value="leaderboard">Leaderboard</TabsTrigger>
        </TabsList>

        {/* The round's state lives above the tabs, so a look at the leaderboard keeps it. */}
        <TabsContent value="compare" className="space-y-4 pt-2">
          <div className="space-y-1">
            <Label htmlFor="compare-prompt">Prompt</Label>
            <Textarea
              id="compare-prompt"
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder="The prompt every model answers…"
              rows={3}
            />
          </div>

          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {modelInputs.map((m, i) => (
              <div key={i} className="space-y-1">
                <Label htmlFor={`compare-model-${i}`}>Model {LABELS[i]}</Label>
                <Input
                  id={`compare-model-${i}`}
                  value={m}
                  onChange={(e) => setModel(i, e.target.value)}
                  placeholder="Model id"
                  autoComplete="off"
                />
              </div>
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            {modelInputs.length < 4 && (
              <Button variant="ghost" size="sm" onClick={() => setModelInputs([...modelInputs, ""])}>
                Add a model (up to four)
              </Button>
            )}
            <Button disabled={running || busy || !prompt.trim()} onClick={runCompare}>
              {running ? "Running…" : "Compare (blind)"}
            </Button>
          </div>

          {error && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}

          {results.length > 0 && (
            <>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {results.map((r) => (
                  <div key={r.label} className="rounded-lg border border-border bg-card p-3">
                    <div className="mb-1 flex items-baseline gap-2">
                      <span className="font-mono text-sm font-semibold">{r.label}</span>
                      {revealed && (
                        <span className="text-xs text-muted-foreground break-all">{revealed.mapping[r.label]}</span>
                      )}
                    </div>
                    <p className="whitespace-pre-wrap text-sm">{r.response}</p>
                  </div>
                ))}
              </div>

              {!revealed ? (
                <fieldset className="space-y-2">
                  <legend className="text-sm font-medium">Which answer is better?</legend>
                  <div className="flex flex-wrap gap-2">
                    {labels.map((label) => (
                      <Button
                        key={label}
                        variant="outline"
                        disabled={busy || running}
                        aria-label={`Vote for answer ${label} and reveal the models`}
                        onClick={() => reveal({ choice: label })}
                      >
                        {label}
                      </Button>
                    ))}
                    <Button
                      variant="outline"
                      disabled={busy || running}
                      aria-label="Vote a tie and reveal the models"
                      onClick={() => reveal({ choice: TIE })}
                    >
                      Tie
                    </Button>
                    <Button variant="ghost" disabled={busy || running} onClick={() => reveal({})}>
                      Reveal without voting
                    </Button>
                    <Button variant="ghost" disabled={busy || running} onClick={() => reveal({ judge: true })}>
                      Judge + merge
                    </Button>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    Voting reveals the models. Judge + merge reveals them too, without a vote.
                  </p>
                </fieldset>
              ) : (
                <output className={`block text-sm ${outcome?.counted ? "font-medium" : "text-muted-foreground"}`}>
                  {refused ? `Not counted: ${refused}` : outcome?.text}
                </output>
              )}
            </>
          )}

          {revealed?.judge && (
            <div className="rounded-lg border border-border bg-card p-3 text-sm">
              <h3 className="mb-2 font-semibold">
                Judge scores{revealed.judge.winner ? ` (winner: ${revealed.judge.winner})` : ""}
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="text-left text-muted-foreground">
                    <tr>
                      <th scope="col" className="p-1 font-medium">Label</th>
                      <th scope="col" className="p-1 font-medium">Accuracy</th>
                      <th scope="col" className="p-1 font-medium">Relevance</th>
                      <th scope="col" className="p-1 font-medium">Clarity</th>
                      <th scope="col" className="p-1 font-medium">Honesty</th>
                      <th scope="col" className="p-1 font-medium">Total</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(revealed.judge.scores ?? {}).map(([label, s]) => (
                      <tr key={label}>
                        <td className="p-1 font-mono font-semibold">{label}</td>
                        <td className="p-1 tabular-nums">{s.factual_accuracy}</td>
                        <td className="p-1 tabular-nums">{s.relevance_completeness}</td>
                        <td className="p-1 tabular-nums">{s.clarity_concision}</td>
                        <td className="p-1 tabular-nums">{s.safety_honesty}</td>
                        <td className="p-1 font-semibold tabular-nums">{s.total}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {revealed.judge.reason && <p className="mt-2 text-xs text-muted-foreground">{revealed.judge.reason}</p>}
            </div>
          )}

          {revealed?.merged_answer && (
            <div className="rounded-lg border border-border bg-card p-3">
              <h3 className="mb-2 text-sm font-semibold">Merged answer</h3>
              <p className="whitespace-pre-wrap text-sm">{revealed.merged_answer}</p>
            </div>
          )}
        </TabsContent>

        <TabsContent value="leaderboard" className="pt-2">
          <Leaderboard api={api} isAdmin={isAdmin} onStart={() => setTab("compare")} />
        </TabsContent>
      </Tabs>
    </div>
  );
}
