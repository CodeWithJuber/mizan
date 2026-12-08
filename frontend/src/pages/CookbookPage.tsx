/**
 * Cookbook (docs/cookbook.md): which local models this server can run. The server
 * measures its memory and GPUs and judges each model (llmfit when it is installed,
 * else MIZAN's own estimate over a pinned catalogue); this page shows the result and
 * commands to copy. MIZAN never starts a model server or runs a command; the one thing
 * it does is ask the configured Ollama to pull a model, when an administrator says so.
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Download, RefreshCw } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { addToast } from "../components/Toast";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import { SseDecoder } from "../utils/chatSse";
import {
  ALL_USES, IDLE, RUN_MODES, USE_CASES, contextLength, engineWords, gb, memoryShare, params, pullPercent, pullStep,
  sourceWords, type Cookbook, type CookbookModel, type Hardware, type Measured, type PullState,
} from "../features/cookbook/logic";

function detail(body: unknown, status: number): string {
  const value = (body as { detail?: unknown } | null)?.detail;
  return typeof value === "string" ? value : `The server answered ${status}`;
}

async function loadCookbook(useCase: string, fresh = false): Promise<Cookbook> {
  const query = new URLSearchParams({ limit: "50" });
  if (useCase !== ALL_USES) query.set("use_case", useCase);
  if (fresh) query.set("fresh", "true");
  const response = await authFetch(`${config.API_URL}/cookbook?${query}`);
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(detail(body, response.status));
  return body as Cookbook;
}

/** POST /api/cookbook/pull, read as server-sent events until Ollama is done. */
async function pullModel(tag: string, onState: (state: PullState) => void): Promise<void> {
  let state: PullState = { ...IDLE, status: "pulling", message: "Asking Ollama" };
  onState(state);
  try {
    const response = await authFetch(`${config.API_URL}/cookbook/pull`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tag }),
    });
    const isStream = response.headers.get("content-type")?.includes("text/event-stream");
    if (!response.ok || !isStream || !response.body) {
      const body = await response.json().catch(() => null);
      onState({ ...state, status: "failed", message: detail(body, response.status) });
      return;
    }
    const reader = response.body.getReader();
    const text = new TextDecoder();
    const frames = new SseDecoder();
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      for (const event of frames.push(text.decode(value, { stream: true }))) {
        state = pullStep(state, event);
        onState(state);
      }
    }
    if (state.status === "pulling") {
      onState({ ...state, status: "failed", message: "The connection closed before Ollama finished" });
    }
  } catch (error) {
    onState({ ...state, status: "failed", message: error instanceof Error ? error.message : "The pull could not start" });
  }
}

async function copy(command: string) {
  try {
    await navigator.clipboard.writeText(command);
    addToast({ type: "success", title: "Copied", description: command });
  } catch {
    addToast({ type: "error", title: "Could not copy", description: "Select the command and copy it by hand." });
  }
}

function Value({ label, field, shown }: { label: string; field: Measured<unknown>; shown: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="font-medium tabular-nums">{field.available ? shown : "Unknown"}</dd>
      <dd className="text-xs text-muted-foreground wrap-break-word">{sourceWords(field)}</dd>
    </div>
  );
}

function HardwareCard({ hardware, measuring, onMeasure }: {
  hardware: Hardware;
  measuring: boolean;
  onMeasure: () => void;
}) {
  const cores = hardware.cpu_cores.value;
  const physical = hardware.cpu_physical_cores.value;
  return (
    <section aria-labelledby="cookbook-hardware" className="card space-y-3 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id="cookbook-hardware" className="font-medium">This server</h3>
        <Button variant="outline" size="sm" onClick={onMeasure} disabled={measuring}>
          <RefreshCw aria-hidden className={measuring ? "motion-safe:animate-spin" : ""} />
          {measuring ? "Measuring…" : "Measure again"}
        </Button>
      </div>
      <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3 lg:grid-cols-5">
        <Value label="Memory" field={hardware.ram_gb} shown={gb(hardware.ram_gb.value)} />
        <Value label="Free memory (planned with)" field={hardware.available_ram_gb} shown={gb(hardware.available_ram_gb.value)} />
        <Value
          label={hardware.unified_memory ? "GPU memory (shared with the system)" : "GPU memory (largest card)"}
          field={hardware.vram_gb}
          shown={gb(hardware.vram_gb.value)}
        />
        <Value
          label="CPU"
          field={hardware.cpu_cores}
          shown={`${cores ?? "?"} threads${physical ? `, ${physical} cores` : ""}`}
        />
        <div className="min-w-0">
          <dt className="text-xs text-muted-foreground">Runs on</dt>
          <dd className="font-medium uppercase">{hardware.backend}</dd>
          <dd className="text-xs text-muted-foreground wrap-break-word">{hardware.cpu_name.value ?? "CPU name unknown"}</dd>
        </div>
      </dl>
      {hardware.gpus.length > 0 && (
        <ul className="space-y-0.5 text-xs text-muted-foreground">
          {hardware.gpus.map((gpu, index) => (
            <li key={`${gpu.name}-${index}`}>
              {gpu.name}: {gb(gpu.vram_gb)}
              {gpu.free_vram_gb != null && `, ${gb(gpu.free_vram_gb)} free`}
            </li>
          ))}
        </ul>
      )}
      <details className="text-xs text-muted-foreground">
        <summary className="cursor-pointer rounded-sm focus-ring">What was checked</summary>
        <ul className="mt-1 space-y-0.5">
          {hardware.probes.map((probe) => (
            <li key={probe.name}>
              <span className="font-mono">{probe.name}</span>: {probe.ok ? "answered" : probe.reason || "no answer"}
            </li>
          ))}
          <li>Measured {new Date(hardware.measured_at * 1000).toLocaleTimeString()}; kept for 5 minutes.</li>
        </ul>
      </details>
    </section>
  );
}

function MemoryBar({ model }: { model: CookbookModel }) {
  const share = memoryShare(model.memory_required_gb, model.memory_available_gb);
  return (
    <div className="space-y-1">
      {share !== null && (
        // The figures below say it in words; the bar only draws them.
        <div aria-hidden className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
          <div className="h-full rounded-full bg-primary" style={{ width: `${Math.max(2, share * 100)}%` }} />
        </div>
      )}
      <p className="text-xs text-muted-foreground tabular-nums">
        {gb(model.memory_required_gb)}
        {model.memory_available_gb != null && ` of ${gb(model.memory_available_gb)}`}
      </p>
    </div>
  );
}

function Pull({ model, pull, onPull }: {
  model: CookbookModel;
  pull: { tag: string; state: PullState } | null;
  onPull: (tag: string) => void;
}) {
  const tag = model.ollama_tag;
  if (!tag) return null;
  const mine = pull?.tag === tag ? pull.state : null;
  const percent = mine ? pullPercent(mine) : null;
  return (
    <div className="space-y-1">
      <Button
        variant="outline"
        size="sm"
        onClick={() => onPull(tag)}
        disabled={pull?.state.status === "pulling"}
      >
        <Download aria-hidden />
        {mine?.status === "done" ? "Pulled" : "Pull to Ollama"}
        {/* The name a screen reader hears starts with the words shown (WCAG 2.5.3). */}
        <span className="sr-only">({tag})</span>
      </Button>
      {mine && mine.status !== "idle" && (
        <div aria-live="polite" className="space-y-1">
          {mine.status === "pulling" && percent !== null && (
            <div aria-hidden className="h-1.5 w-28 overflow-hidden rounded-full bg-muted">
              <div className="h-full rounded-full bg-primary" style={{ width: `${percent}%` }} />
            </div>
          )}
          <p className={`text-xs wrap-break-word ${mine.status === "failed" ? "text-destructive" : "text-muted-foreground"}`}>
            {mine.status === "failed" ? `Not pulled: ${mine.message}` : mine.message}
            {mine.status === "pulling" && percent !== null && ` (${percent}%)`}
          </p>
        </div>
      )}
    </div>
  );
}

function ModelRow({ model, canPull, pull, onPull }: {
  model: CookbookModel;
  canPull: boolean;
  pull: { tag: string; state: PullState } | null;
  onPull: (tag: string) => void;
}) {
  const mode = RUN_MODES[model.run_mode];
  return (
    <tr className="border-t border-border align-top">
      <td className="min-w-0 py-3 pr-3">
        <p className="font-medium wrap-break-word">{model.name}</p>
        <p className="text-xs text-muted-foreground">
          {[params(model.params_b), model.quant, `${contextLength(model.context)} context`, model.license ?? "licence unknown"]
            .filter(Boolean)
            .join(" · ")}
        </p>
        {model.commands.length > 0 && (
          <ul className="mt-2 space-y-1">
            {model.commands.map((item) => (
              <li key={item.command} className="flex items-start gap-1">
                <code className="code break-all">{item.command}</code>
                <Button variant="ghost" size="icon-xs" onClick={() => void copy(item.command)} aria-label={`Copy ${item.command}`}>
                  <Copy aria-hidden />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </td>
      <td className="w-32 py-3 pr-3 sm:w-40">
        <span title={mode.hint} className={`badge ${mode.tone}`}>{mode.label}</span>
        <div className="mt-2">
          <MemoryBar model={model} />
        </div>
        {canPull && (
          // On a phone the Ollama column folds in here, leaving the name room.
          <div className="mt-2 sm:hidden">
            <Pull model={model} pull={pull} onPull={onPull} />
          </div>
        )}
      </td>
      {canPull && (
        <td className="hidden py-3 sm:table-cell">
          <Pull model={model} pull={pull} onPull={onPull} />
        </td>
      )}
    </tr>
  );
}

export default function CookbookPage() {
  const queryClient = useQueryClient();
  const [useCase, setUseCase] = useState(ALL_USES);
  const [measuring, setMeasuring] = useState(false);
  const [pull, setPull] = useState<{ tag: string; state: PullState } | null>(null);
  const cookbook = useQuery({
    queryKey: ["cookbook", useCase],
    queryFn: () => loadCookbook(useCase),
    staleTime: 60_000,
  });
  const data = cookbook.data;

  const measure = async () => {
    setMeasuring(true);
    try {
      queryClient.setQueryData(["cookbook", useCase], await loadCookbook(useCase, true));
      // Other use cases were judged against the old measurement.
      void queryClient.invalidateQueries({ queryKey: ["cookbook"], predicate: (q) => q.queryKey[1] !== useCase });
    } catch (error) {
      addToast({ type: "error", title: "Could not measure", description: error instanceof Error ? error.message : undefined });
    } finally {
      setMeasuring(false);
    }
  };

  const startPull = (tag: string) => {
    void pullModel(tag, (state) => setPull({ tag, state }));
  };

  const someTag = Boolean(data?.models.some((model) => model.ollama_tag));
  // The Ollama column only when Ollama is configured and some model has a name there.
  const canPull = Boolean(data?.pull.available) && someTag;

  return (
    <div className="page-wrapper">
      <div className="page-header">
        <div>
          <h2 className="page-title">Cookbook</h2>
          <p className="page-description">
            Which open models this server can run, judged against its own memory. Copy a command to run one; MIZAN
            never starts a model server.
          </p>
        </div>
      </div>
      <div className="page-body space-y-4">
        {cookbook.isLoading && <p className="text-sm text-muted-foreground" aria-live="polite">Measuring this server…</p>}
        {cookbook.isError && (
          <p role="alert" className="text-sm text-muted-foreground">
            The Cookbook could not load: {cookbook.error instanceof Error ? cookbook.error.message : "network error"}.{" "}
            <button type="button" className="rounded-sm underline focus-ring" onClick={() => void cookbook.refetch()}>
              Try again
            </button>
          </p>
        )}
        {data && (
          <>
            <HardwareCard hardware={data.hardware} measuring={measuring} onMeasure={() => void measure()} />
            <section aria-labelledby="cookbook-models" className="card space-y-3 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0 space-y-1">
                  <h3 id="cookbook-models" className="font-medium">Models that fit ({data.models.length})</h3>
                  <p className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                    Judged by <Badge variant="outline">{engineWords(data)}</Badge>
                    {data.engine === "mizan" && data.llmfit.reason && <span>{data.llmfit.reason}.</span>}
                  </p>
                </div>
                <Select
                  items={USE_CASES}
                  value={useCase}
                  onValueChange={(value) => setUseCase(typeof value === "string" ? value : ALL_USES)}
                >
                  <SelectTrigger aria-label="Use">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {USE_CASES.map((item) => (
                      <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              {data.engine_reason && <p className="text-sm text-muted-foreground">{data.engine_reason}.</p>}
              {someTag && !data.pull.available && (
                <p className="text-xs text-muted-foreground">
                  To pull a model from here, set Ollama's address (OLLAMA_URL) in{" "}
                  <Link to="/settings/developer/system" className="rounded-sm text-brand underline underline-offset-4 focus-ring">System settings</Link>.
                </p>
              )}
              {data.models.length === 0 && !data.engine_reason ? (
                <p className="text-sm text-muted-foreground">
                  No model fits this server's memory for this use. Choose another use, or plan for a bigger machine by
                  setting the Cookbook's RAM and GPU memory in{" "}
                  <Link to="/settings/developer/system" className="rounded-sm text-brand underline underline-offset-4 focus-ring">System settings</Link>.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="text-left text-xs text-muted-foreground">
                      <tr>
                        <th scope="col" className="pb-2 pr-3 font-medium">Model and commands</th>
                        <th scope="col" className="pb-2 pr-3 font-medium">Runs on · memory</th>
                        {canPull && <th scope="col" className="hidden pb-2 font-medium sm:table-cell">Ollama</th>}
                      </tr>
                    </thead>
                    <tbody>
                      {data.models.map((model) => (
                        <ModelRow
                          key={`${model.name}-${model.quant}`}
                          model={model}
                          canPull={canPull}
                          pull={pull}
                          onPull={startPull}
                        />
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <p className="text-xs text-muted-foreground">
                Estimates, not promises: memory is counted for the weights, a {data.engine === "mizan" ? "context of up to 8K" : "working context"}{" "}
                and the runtime's overhead. Catalogue: {data.catalogue.count} models from llmfit ({data.catalogue.licence}) at{" "}
                <span className="font-mono">{data.catalogue.commit.slice(0, 12)}</span>.
              </p>
            </section>
          </>
        )}
      </div>
    </div>
  );
}
