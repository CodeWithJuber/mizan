/**
 * The harness A/B test on the AGI test page (backend/imtihan/ab.py,
 * docs/imtihan.md#harness-ab-test): one model, MIZAN's arm only, each task under
 * profile A and profile B, paired per task and decided by an e-value at 40. Priced
 * before it starts; one test at a time, in the background, with its history.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import type { ApiClient } from "../types";
import {
  CURRENT,
  abBody,
  decisionText,
  estimatePath,
  estimateText,
  passAtText,
  profileChoices,
  rateText,
  shortDigest,
  type AbArm,
  type AbDecision,
  type AbEstimate,
  type Choice,
  type HarnessProfile,
} from "../utils/harness";
import { ChoiceSelect } from "./ChoiceSelect";
import { Button } from "./ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "./ui/card";
import { confirmDialog } from "./ui/confirm";
import { Label } from "./ui/label";

interface Named {
  name: string;
  digest: string | null;
}

interface AbSummary {
  id: string;
  created_at: number;
  status: "running" | "complete" | "failed" | "cancelled";
  model?: string | null;
  repeats?: number;
  lite?: boolean;
  a?: Named;
  b?: Named;
  decision?: string | null;
  fingerprint?: string | null;
  error?: string | null;
  progress?: { done: number; total: number; current?: string } | null;
}

interface AbDetail extends AbSummary {
  result?: {
    model: string | null;
    tasks: { id: string; block: string }[];
    repeats: number;
    lite: boolean;
    arms: { A: AbArm; B: AbArm };
    pairs: { b_wins: number; a_wins: number; ties: number };
    decision: AbDecision;
    fingerprint: { A: { digest: string }; B: { digest: string }; digest: string };
  };
}

const REPEATS: Choice[] = [1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: String(n) }));

function message(exc: unknown, fallback: string): string {
  return exc instanceof Error && exc.message ? exc.message : fallback;
}

function AbReport({ run }: { run: AbDetail }) {
  const result = run.result;
  if (!result) return null;
  const { arms, pairs, decision, fingerprint } = result;
  return (
    <div className="space-y-3" aria-live="polite">
      <p className="text-sm font-medium">{decisionText(decision)}</p>
      <p className="text-xs text-muted-foreground">
        B passed more on {pairs.b_wins} tasks, A on {pairs.a_wins}, the same on {pairs.ties}. Each e-value counts
        only the tasks that differed; {result.tasks.length} tasks × {result.repeats} attempts on{" "}
        {result.lite ? "the lite set" : "the chosen blocks"}, model {result.model ?? "unknown"}.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-muted-foreground">
            <tr>
              <th className="py-1 pr-3 font-medium">Arm</th>
              <th className="py-1 pr-3 font-medium">Profile</th>
              <th className="py-1 pr-3 font-medium">Pass rate</th>
              <th className="py-1 pr-3 font-medium">pass@k</th>
              <th className="py-1 pr-3 font-medium">Errors</th>
              <th className="py-1 pr-3 font-medium">Tokens</th>
              <th className="py-1 pr-3 font-medium">Cost</th>
              <th className="py-1 font-medium">Model calls</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {(["A", "B"] as const).map((label) => {
              const arm = arms[label];
              return (
                <tr key={label}>
                  <td className="py-1.5 pr-3 font-medium">{label}</td>
                  <td className="py-1.5 pr-3">
                    {arm.profile.name}{" "}
                    <code className="text-xs text-muted-foreground" title={arm.profile.digest ?? undefined}>
                      {shortDigest(arm.profile.digest)}
                    </code>
                  </td>
                  <td className="py-1.5 pr-3 tabular-nums">{rateText(arm)}</td>
                  <td className="py-1.5 pr-3 text-xs tabular-nums">{passAtText(arm.pass_at_k) || "—"}</td>
                  <td className="py-1.5 pr-3 tabular-nums">{arm.errors}</td>
                  <td className="py-1.5 pr-3 text-xs tabular-nums">
                    {arm.input_tokens.toLocaleString("en-US")} in · {arm.output_tokens.toLocaleString("en-US")} out
                  </td>
                  <td className="py-1.5 pr-3 tabular-nums">
                    {arm.cost_usd == null ? "—" : `$${arm.cost_usd.toFixed(2)}`}
                  </td>
                  <td className="py-1.5 tabular-nums">{arm.model_calls}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted-foreground">
        Harness fingerprints: A <code>{shortDigest(fingerprint.A.digest)}</code> · B{" "}
        <code>{shortDigest(fingerprint.B.digest)}</code> · this test <code>{shortDigest(fingerprint.digest)}</code>
      </p>
    </div>
  );
}

export default function HarnessAB({ api, blocks }: { api: ApiClient; blocks: string[] }) {
  const [profiles, setProfiles] = useState<HarnessProfile[]>([]);
  const [profilesError, setProfilesError] = useState("");
  const [a, setA] = useState(CURRENT);
  const [b, setB] = useState(CURRENT);
  const [repeats, setRepeats] = useState(1);
  const [lite, setLite] = useState(true);
  const [priced, setPriced] = useState<{ path: string; estimate?: AbEstimate; error?: string } | null>(null);
  const [runs, setRuns] = useState<AbSummary[] | null>(null);
  const [selected, setSelected] = useState<AbDetail | null>(null);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);
  const blocksKey = blocks.join(",");

  useEffect(() => {
    api
      .get("/harness/profiles")
      .then((data) => {
        const list = (data.profiles as HarnessProfile[]) ?? [];
        setProfiles(list);
        if (list[0]) setB(list[0].name);
      })
      .catch((exc) => setProfilesError(message(exc, "MIZAN could not be reached")));
  }, [api]);

  const loadRuns = useCallback(
    () =>
      api
        .get("/imtihan/ab/runs")
        .then((data) => setRuns((data.runs as AbSummary[]) ?? []))
        .catch((exc) => {
          setError(`The A/B history could not be loaded: ${message(exc, "MIZAN could not be reached")}.`);
          setRuns([]);
        }),
    [api],
  );

  useEffect(() => {
    void loadRuns();
  }, [loadRuns]);

  const select = useCallback(
    (id: string) =>
      api
        .get(`/imtihan/ab/runs/${id}`)
        .then((data) => setSelected(data as unknown as AbDetail))
        .catch((exc) => setError(`That A/B test could not be loaded: ${message(exc, "MIZAN could not be reached")}.`)),
    [api],
  );

  const running = runs?.find((run) => run.status === "running");
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => void loadRuns(), 3000);
    return () => clearInterval(timer);
  }, [running, loadRuns]);

  useEffect(() => {
    const latest = runs?.find((run) => run.status === "complete");
    if (latest && (!selected || (selected.status === "running" && selected.id === latest.id))) void select(latest.id);
  }, [runs, selected, select]);

  // The estimate is kept with the request it answers, so a changed choice shows
  // "Pricing…" until its own answer arrives instead of an older price.
  const noBlocks = !lite && blocks.length === 0;
  const pricePath = noBlocks ? null : estimatePath({ repeats, lite, blocks: blocksKey ? blocksKey.split(",") : [] });
  useEffect(() => {
    if (!pricePath) return;
    let current = true;
    api
      .get(pricePath)
      .then((data) => current && setPriced({ path: pricePath, estimate: data as unknown as AbEstimate }))
      .catch((exc) => current && setPriced({ path: pricePath, error: message(exc, "MIZAN could not be reached") }));
    return () => {
      current = false;
    };
  }, [api, pricePath]);
  const answer = priced && priced.path === pricePath ? priced : null;
  const estimate = answer?.estimate ?? null;
  const estimateError = answer?.error ?? "";

  const choices = useMemo(() => profileChoices(profiles), [profiles]);
  const same = a === b;
  const ready = Boolean(estimate) && !same && !noBlocks && !running && !starting;

  const start = async () => {
    if (!estimate) return;
    const ok = await confirmDialog({
      title: "Run the harness A/B test?",
      description: `${estimateText(estimate)} The model calls are charged to you.`,
      confirmLabel: "Start the A/B test",
    });
    if (!ok) return;
    setError("");
    setStarting(true);
    try {
      await api.post("/imtihan/ab", abBody({ a, b, repeats, lite, blocks }));
      await loadRuns();
    } catch (exc) {
      setError(`The A/B test did not start: ${message(exc, "MIZAN could not be reached")}.`);
    } finally {
      setStarting(false);
    }
  };

  const cancel = async (id: string) => {
    try {
      await api.post(`/imtihan/ab/runs/${id}/cancel`);
    } catch (exc) {
      setError(`The A/B test was not cancelled: ${message(exc, "MIZAN could not be reached")}.`);
    }
    await loadRuns();
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Harness A/B</CardTitle>
        <CardDescription>
          One model, MIZAN only, under two harness profiles. Each task is paired across the two; a profile is
          called better only when its e-value reaches 40.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {profilesError && (
          <p className="text-sm text-muted-foreground">
            The saved profiles could not be loaded ({profilesError}); only the current harness can be chosen.
          </p>
        )}
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="space-y-1.5">
            <Label htmlFor="ab-a">Profile A</Label>
            <ChoiceSelect id="ab-a" value={a} choices={choices} onChange={setA} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="ab-b">Profile B</Label>
            <ChoiceSelect id="ab-b" value={b} choices={choices} onChange={setB} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="ab-tasks">Tasks</Label>
            <ChoiceSelect
              id="ab-tasks"
              value={lite ? "lite" : "blocks"}
              choices={[
                { value: "lite", label: "Lite set" },
                { value: "blocks", label: `Blocks chosen above (${blocks.length})` },
              ]}
              onChange={(value) => setLite(value === "lite")}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="ab-repeats">Attempts per task</Label>
            <ChoiceSelect
              id="ab-repeats"
              value={String(repeats)}
              choices={REPEATS}
              onChange={(value) => setRepeats(Number(value))}
            />
          </div>
        </div>

        <div className="space-y-1 text-sm" aria-live="polite">
          {same && (
            <p className="text-muted-foreground">
              Choose two different profiles: a harness compared with itself shows nothing. Save one under Harness
              profiles first if there is none.
            </p>
          )}
          {noBlocks ? (
            <p className="text-muted-foreground">Choose at least one block above, or use the lite set.</p>
          ) : estimateError ? (
            <p role="alert">The test cannot be priced: {estimateError}.</p>
          ) : estimate ? (
            <p className="text-muted-foreground">{estimateText(estimate)}</p>
          ) : (
            <p className="text-muted-foreground">Pricing the test…</p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <Button disabled={!ready} onClick={() => void start()}>
            {running ? "A test is running…" : starting ? "Starting…" : "Start the A/B test"}
          </Button>
        </div>

        {running?.progress && (
          <div className="space-y-1">
            <div className="h-2 overflow-hidden rounded bg-muted">
              <div
                className="h-full bg-primary"
                style={{ width: `${Math.round((running.progress.done / Math.max(1, running.progress.total)) * 100)}%` }}
              />
            </div>
            <div className="flex items-center text-xs text-muted-foreground">
              <span>
                {running.progress.done} / {running.progress.total} · {running.progress.current ?? ""}
              </span>
              <Button
                variant="ghost"
                size="xs"
                className="ml-auto"
                aria-label="Cancel the A/B test"
                onClick={() => void cancel(running.id)}
              >
                Cancel
              </Button>
            </div>
          </div>
        )}

        {error && (
          <p role="alert" className="text-sm">
            {error}
          </p>
        )}

        {runs === null ? (
          <p className="text-sm text-muted-foreground">Loading A/B tests…</p>
        ) : runs.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No A/B test yet. Choose two profiles and start one; it runs in the background.
          </p>
        ) : (
          <div className="space-y-1">
            <h3 className="text-sm font-semibold">A/B tests</h3>
            <ul className="divide-y divide-border">
              {runs.map((run) => (
                <li key={run.id}>
                  <button
                    type="button"
                    disabled={run.status === "running"}
                    onClick={() => void select(run.id)}
                    aria-current={selected?.id === run.id || undefined}
                    className={`flex w-full flex-wrap items-center gap-x-3 rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${selected?.id === run.id ? "bg-muted" : ""}`}
                  >
                    <span>{new Date(run.created_at * 1000).toLocaleString()}</span>
                    <span className="text-xs text-muted-foreground">{run.status}</span>
                    <span className="text-xs">
                      {run.a?.name ?? "?"} vs {run.b?.name ?? "?"}
                    </span>
                    {run.error && <span className="text-xs text-muted-foreground">{run.error}</span>}
                    {run.decision && <span className="ml-auto text-xs">{run.decision}</span>}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        {selected?.result && <AbReport run={selected} />}
      </CardContent>
    </Card>
  );
}
