/**
 * The Cookbook (docs/cookbook.md): this server's memory and GPUs, and the local models
 * that fit them. Pure helpers for the page; the server measures and judges, the page
 * only shows. GB here are GiB (1024³ bytes), as the server and llmfit report them.
 */

export type RunMode = "gpu" | "cpu_offload" | "cpu";

/** A measured value with where it came from; `value` is null when it could not be read. */
export interface Measured<T> {
  value: T | null;
  source: "probe" | "override";
  available: boolean;
  reason: string | null;
}

export interface Gpu {
  name: string;
  vendor: string;
  vram_gb: number;
  free_vram_gb: number | null;
}

export interface Hardware {
  ram_gb: Measured<number>;
  available_ram_gb: Measured<number>;
  vram_gb: Measured<number>;
  cpu_cores: Measured<number>;
  cpu_physical_cores: Measured<number>;
  cpu_name: Measured<string>;
  gpus: Gpu[];
  unified_memory: boolean;
  backend: string;
  probes: { name: string; ok: boolean; reason: string }[];
  measured_at: number;
}

export interface CookbookModel {
  name: string;
  params_b: number;
  quant: string;
  run_mode: RunMode;
  memory_required_gb: number;
  memory_available_gb: number | null;
  context: number;
  license: string | null;
  ollama_tag: string | null;
  gguf_repo: string | null;
  category: string;
  commands: { runtime: string; command: string }[];
}

export interface Cookbook {
  hardware: Hardware;
  engine: "llmfit" | "mizan";
  engine_version: string;
  engine_reason: string;
  llmfit: { available: boolean; reason: string };
  catalogue: { source: string; commit: string; sha256: string; licence: string; count: number };
  models: CookbookModel[];
  pull: { available: boolean };
}

/** The use-case filter's value for every use (sent as no filter). */
export const ALL_USES = "all";

export const USE_CASES: { value: string; label: string }[] = [
  { value: ALL_USES, label: "Every use" },
  { value: "general", label: "General" },
  { value: "coding", label: "Coding" },
  { value: "reasoning", label: "Reasoning" },
  { value: "chat", label: "Chat" },
  { value: "multimodal", label: "Images and text" },
  { value: "embedding", label: "Embeddings" },
];

// Normal text on the tint: the badge-success/-info text colours miss 4.5:1 there (DESIGN.md).
export const RUN_MODES: Record<RunMode, { label: string; hint: string; tone: string }> = {
  gpu: { label: "GPU", hint: "Fits in the GPU's memory", tone: "bg-success/12 text-foreground" },
  cpu_offload: {
    label: "GPU + RAM",
    hint: "Part runs on the GPU, the rest in system memory: slower",
    tone: "bg-warning/15 text-foreground",
  },
  cpu: { label: "CPU only", hint: "Runs in system memory on the CPU: slowest", tone: "bg-info/12 text-foreground" },
};

/** "12.4 GB", "512 MB" below one GB, "—" when unknown. */
export function gb(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value) || value < 0) return "—";
  if (value < 1) return `${Math.round(value * 1024)} MB`;
  return `${value >= 100 ? Math.round(value) : value.toFixed(1)} GB`;
}

/** How much of the memory a model needs, 0 to 1; null when the memory is unknown. */
export function memoryShare(required: number, available: number | null): number | null {
  if (available == null || !Number.isFinite(available) || available <= 0) return null;
  if (!Number.isFinite(required) || required < 0) return null;
  return Math.min(1, required / available);
}

/** "8B", "0.6B", "1.5T" from billions of parameters. */
export function params(billions: number): string {
  if (!Number.isFinite(billions) || billions <= 0) return "—";
  if (billions >= 1000) return `${(billions / 1000).toFixed(1)}T`;
  return `${billions >= 10 ? Math.round(billions) : Number(billions.toFixed(1))}B`;
}

/** "8K", "128K", "1M" tokens of context. */
export function contextLength(tokens: number): string {
  if (!Number.isFinite(tokens) || tokens <= 0) return "—";
  if (tokens >= 1024 * 1024) return `${Number((tokens / (1024 * 1024)).toFixed(1))}M`;
  return `${Math.round(tokens / 1024)}K`;
}

/** Where a value came from, in words; the reason when it could not be read. */
export function sourceWords(field: Measured<unknown>): string {
  if (!field.available) return field.reason || "could not be read";
  return field.source === "override" ? "set by an administrator" : "measured";
}

/** The engine that judged the models, in words. */
export function engineWords(cookbook: Pick<Cookbook, "engine" | "engine_version" | "llmfit">): string {
  if (cookbook.engine === "llmfit") {
    // `llmfit --version` prints "llmfit 1.1.22"; older builds may print the number alone.
    const version = cookbook.engine_version.trim();
    return /^llmfit\b/i.test(version) ? version : `llmfit ${version}`.trim();
  }
  return `MIZAN's estimate (${cookbook.engine_version})`;
}

export interface PullState {
  status: "idle" | "pulling" | "done" | "failed";
  message: string;
  completed: number | null;
  total: number | null;
}

export const IDLE: PullState = { status: "idle", message: "", completed: null, total: null };

/** One server-sent event of POST /api/cookbook/pull applied to the pull's state. */
export function pullStep(state: PullState, event: Record<string, unknown> & { type: string }): PullState {
  if (event.type === "error") {
    const message = typeof event.message === "string" && event.message ? event.message : "Ollama refused the pull";
    return { ...state, status: "failed", message };
  }
  if (event.type === "done") {
    if (event.status === "success") return { ...state, status: "done", message: "Pulled" };
    return { ...state, status: "failed", message: state.message || "Ollama stopped before it finished" };
  }
  if (event.type !== "progress") return state;
  const total = typeof event.total === "number" && event.total > 0 ? event.total : null;
  const completed = typeof event.completed === "number" && event.completed >= 0 ? event.completed : null;
  return {
    status: "pulling",
    message: typeof event.status === "string" ? event.status : state.message,
    // A step without sizes (verifying, writing the manifest) keeps none, not the last layer's.
    total,
    completed: total === null ? null : completed,
  };
}

/** The share of the current layer downloaded, 0 to 100; null while there is no size. */
export function pullPercent(state: PullState): number | null {
  if (state.total === null || state.completed === null) return null;
  return Math.min(100, Math.round((state.completed / state.total) * 100));
}
