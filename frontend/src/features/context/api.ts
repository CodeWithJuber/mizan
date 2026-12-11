/**
 * Your own context (docs/my-knowledge.md): files you gave MIZAN once, your custom
 * instructions, saved prompts, and an agent's preview and edit history. Every call
 * is made as you; the server checks the owner on each and answers 404 for anything
 * that is not yours.
 */
import { config } from "../../config";
import { apiErrorMessage } from "../../hooks/useApi";
import { authFetch } from "../../utils/authFetch";

/** `me`, `agent:<id>` or `project:<id>`. */
export type Scope = string;

export interface KnowledgeFile {
  id: string;
  scope: Scope;
  name: string;
  kind: string;
  size: number;
  chars: number;
  chunks: number;
  truncated: boolean;
  status: "ready" | "failed";
  error: string | null;
  created: number;
  updated: number;
}

export interface KnowledgeUsage {
  files: number;
  bytes: number;
  chars: number;
  limits: { files: number; mb: number; chars: number };
}

export interface KnowledgeList {
  files: KnowledgeFile[];
  total: number;
  limit: number;
  offset: number;
  usage: KnowledgeUsage;
}

export interface Instructions {
  about: string;
  style: string;
  enabled: boolean;
  updated: number | null;
  max_chars: number;
}

export interface SavedPrompt {
  id: string;
  name: string;
  text: string;
  variables: string[];
  created: number;
  updated: number;
}

export interface PromptList {
  prompts: SavedPrompt[];
  total: number;
  limit: number;
  offset: number;
}

export interface AgentChange {
  field: string;
  before: unknown;
  after: unknown;
}

export interface AgentVersion {
  version: number;
  at: number;
  by: string | null;
  action: string;
  fields: Record<string, unknown>;
  diff: AgentChange[];
  restored_from: number | null;
}

export interface AgentVersionList {
  versions: AgentVersion[];
  total: number;
  limit: number;
  offset: number;
}

/** An agent as the preview takes it: start from `agent_id`, change any field. */
export interface PreviewDefinition {
  agent_id?: string;
  name?: string;
  type?: string;
  provider?: string;
  model?: string;
  system_prompt?: string;
  settings?: Record<string, unknown>;
}

export interface PreviewAnswer {
  answer: string;
  success: boolean;
  error_code: string | null;
  usage: Record<string, unknown>;
}

/** A refusal with the server's code (`knowledge_full`, `instructions_refused`, …). */
export class ContextError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ContextError";
    this.status = status;
    this.code = code;
  }
}

export function contextError(status: number, body: unknown): ContextError {
  const data = body && typeof body === "object" ? (body as Record<string, unknown>) : {};
  const detail = data.detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const { code, message } = detail as Record<string, unknown>;
    return new ContextError(
      status,
      typeof code === "string" ? code : "error",
      typeof message === "string" && message ? message : `Request failed (${status})`,
    );
  }
  const error = data.error && typeof data.error === "object" ? (data.error as Record<string, unknown>) : {};
  return new ContextError(
    status,
    typeof error.code === "string" ? error.code : "error",
    apiErrorMessage(data) || `Request failed (${status})`,
  );
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await authFetch(`${config.API_URL}${path}`, init);
  const body: unknown = await response.json().catch(() => ({}));
  if (!response.ok) throw contextError(response.status, body);
  return body as T;
}

function json(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

export const knowledgeApi = {
  list: (scope: Scope | null, limit = 20, offset = 0) => {
    const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (scope) params.set("scope", scope);
    return call<KnowledgeList>(`/my/knowledge?${params}`);
  },
  upload: (file: File, scope: Scope) => {
    const form = new FormData();
    form.append("file", file);
    form.append("scope", scope);
    return call<{ file: KnowledgeFile; duplicate: boolean }>("/my/knowledge", { method: "POST", body: form });
  },
  reindex: (id: string) => call<KnowledgeFile>(`/my/knowledge/${encodeURIComponent(id)}/reindex`, { method: "POST" }),
  remove: (id: string) => call<{ deleted: string }>(`/my/knowledge/${encodeURIComponent(id)}`, { method: "DELETE" }),
  passage: (id: string) =>
    call<{ id: string; file: string; page: number | null; text: string }>(
      `/my/knowledge/passages/${encodeURIComponent(id)}`,
    ),
};

export const instructionsApi = {
  get: () => call<Instructions>("/my/instructions"),
  save: (change: { about: string; style: string; enabled: boolean }) =>
    call<Instructions>("/my/instructions", json("PUT", change)),
};

export const promptsApi = {
  list: (limit = 50, offset = 0) => call<PromptList>(`/my/prompts?limit=${limit}&offset=${offset}`),
  create: (name: string, text: string) => call<SavedPrompt>("/my/prompts", json("POST", { name, text })),
  update: (id: string, change: { name?: string; text?: string }) =>
    call<SavedPrompt>(`/my/prompts/${encodeURIComponent(id)}`, json("PUT", change)),
  remove: (id: string) => call<{ deleted: string }>(`/my/prompts/${encodeURIComponent(id)}`, { method: "DELETE" }),
  fill: (id: string, values: Record<string, string>) =>
    call<{ text: string }>(`/my/prompts/${encodeURIComponent(id)}/fill`, json("POST", { values })),
};

export const agentContextApi = {
  preview: (definition: PreviewDefinition, message: string, timezone?: string) =>
    call<PreviewAnswer>("/agents/preview", json("POST", { ...definition, message, ...(timezone ? { timezone } : {}) })),
  versions: (agentId: string, limit = 20, offset = 0) =>
    call<AgentVersionList>(`/agents/${encodeURIComponent(agentId)}/versions?limit=${limit}&offset=${offset}`),
  restore: (agentId: string, version: number) =>
    call<{ agent: unknown; version: AgentVersion | null; model_kept: boolean }>(
      `/agents/${encodeURIComponent(agentId)}/versions/${version}/restore`,
      { method: "POST" },
    ),
};
