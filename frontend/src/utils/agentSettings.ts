import type { AgentEffort, AgentOrchestration, AgentSettings, ApiClient, ProviderModel } from "../types";
import { PERMISSION_MODES, type PermissionMode } from "./agentActivity.ts";

export interface AgentSettingsSource {
  id: string;
  name: string;
  role: string;
  model?: string;
  provider?: string;
  system_prompt?: string;
  settings?: unknown;
  shared?: boolean;
  /** It has no model of its own: it uses MIZAN's default model (older servers: absent, read as pinned). */
  follows_default?: boolean;
}

export interface AgentFormData {
  name: string;
  type: string;
  /** Use MIZAN's default model and move with it; `model`/`provider` are then not sent. */
  followDefault: boolean;
  model: string;
  provider: string;
  system_prompt: string;
  settings: AgentSettings;
  /** Share with everyone on the server (admins only, when creating). */
  shared: boolean;
}

// Limits the form checks before asking the server (the server checks again).
export const AGENT_NAME_MAX = 100;
export const AGENT_PROMPT_MAX = 10_000;
export const AGENT_AVATAR_MAX = 8;
export const STARTER_PROMPTS_MAX = 6;
export const STARTER_PROMPT_MAX = 500;
// The server's own ranges for the behaviour settings.
export const TEMPERATURE_MAX = 1;
export const MAX_STEPS_MAX = 1000;
export const MAX_OUTPUT_TOKENS_MIN = 256;
export const MAX_OUTPUT_TOKENS_MAX = 128_000;
export const MAX_RUN_TOKENS_MIN = 1_000;
export const MAX_RUN_TOKENS_MAX = 100_000_000;
export const MAX_RUN_USD_MAX = 1_000;

export const AGENT_EFFORTS: readonly AgentEffort[] = ["low", "medium", "high", "xhigh", "max"];
export const AGENT_ORCHESTRATIONS: readonly AgentOrchestration[] = ["mizan", "hybrid", "llm"];

export const ORCHESTRATION_LABELS: Record<AgentOrchestration, { title: string; hint: string }> = {
  mizan: {
    title: "MIZAN decides (mizan)",
    hint: "MIZAN plans and runs every tool; the model only words the answer. Requests MIZAN has no recipe for are answered in words.",
  },
  hybrid: {
    title: "Hybrid — MIZAN recipes first, then the model acts with tools (recommended)",
    hint: "MIZAN's checked recipes (Quran, hadith, compute, code) run first; anything else the model does itself with this agent's tools.",
  },
  llm: {
    title: "Model drives (llm)",
    hint: "The model chooses and calls the tools itself, like a plain agent. MIZAN's checks still run on the answer.",
  },
};

/** Every key present: null = the server's default, an empty list = no restriction. */
export const DEFAULT_AGENT_SETTINGS: AgentSettings = {
  temperature: null, effort: null, max_steps: null, max_output_tokens: null, max_run_tokens: null,
  max_run_usd: null, orchestration: null,
  permission_mode: null, tools_allow: [], tools_deny: [], connectors: [], skills: [], starter_prompts: [],
  avatar: null, learn_skills: true,
};

const finite = (value: unknown): number | null => (typeof value === "number" && Number.isFinite(value) ? value : null);
const strings = (value: unknown): string[] =>
  Array.isArray(value) ? [...new Set(value.filter((item): item is string => typeof item === "string" && item.trim() !== ""))] : [];
const oneOf = <T extends string>(choices: readonly T[], value: unknown): T | null =>
  typeof value === "string" && (choices as readonly string[]).includes(value) ? (value as T) : null;

/** An agent's settings as the server sent them; an older server sends none, so every key falls back to its default. */
export function agentSettingsFrom(value: unknown): AgentSettings {
  const raw = object(value) ? value : {};
  const avatar = typeof raw.avatar === "string" && raw.avatar.trim() ? raw.avatar.trim() : null;
  return {
    temperature: finite(raw.temperature),
    effort: oneOf(AGENT_EFFORTS, raw.effort),
    max_steps: finite(raw.max_steps),
    max_output_tokens: finite(raw.max_output_tokens),
    max_run_tokens: finite(raw.max_run_tokens),
    max_run_usd: finite(raw.max_run_usd),
    orchestration: oneOf(AGENT_ORCHESTRATIONS, raw.orchestration),
    permission_mode: oneOf<PermissionMode>(PERMISSION_MODES, raw.permission_mode),
    tools_allow: strings(raw.tools_allow),
    tools_deny: strings(raw.tools_deny),
    connectors: strings(raw.connectors),
    skills: strings(raw.skills),
    starter_prompts: Array.isArray(raw.starter_prompts)
      ? raw.starter_prompts.filter((item): item is string => typeof item === "string" && item.trim() !== "").slice(0, STARTER_PROMPTS_MAX)
      : [],
    avatar,
    learn_skills: typeof raw.learn_skills === "boolean" ? raw.learn_skills : DEFAULT_AGENT_SETTINGS.learn_skills,
  };
}

const sameValue = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** Only the keys that changed (the server merges them; null resets one to its default). */
export function agentSettingsChanges(before: AgentSettings, after: AgentSettings): Partial<AgentSettings> {
  const changes: Record<string, unknown> = {};
  for (const key of Object.keys(DEFAULT_AGENT_SETTINGS) as (keyof AgentSettings)[]) {
    if (!sameValue(before[key], after[key])) changes[key] = after[key];
  }
  return changes as Partial<AgentSettings>;
}

/** Code points, so an emoji counts once (as the server counts it). */
export const textLength = (value: string): number => Array.from(value).length;

export interface AgentSettingsProblem {
  field: keyof AgentSettings;
  message: string;
}

/**
 * The first problem with the settings, in words for the person, or null.
 * Given `before` (an agent's saved settings), only the keys that changed are
 * checked: a value the server already holds is never refused here.
 */
export function agentSettingsProblem(settings: AgentSettings, before?: AgentSettings): AgentSettingsProblem | null {
  const checked = before ? { ...DEFAULT_AGENT_SETTINGS, ...agentSettingsChanges(before, settings) } : settings;
  const { temperature, max_steps, max_output_tokens, max_run_tokens, max_run_usd, avatar, starter_prompts } = checked;
  if (avatar !== null && textLength(avatar) > AGENT_AVATAR_MAX) {
    return { field: "avatar", message: `The avatar can be at most ${AGENT_AVATAR_MAX} characters.` };
  }
  if (temperature !== null && (temperature < 0 || temperature > TEMPERATURE_MAX)) {
    return { field: "temperature", message: `Temperature must be between 0 and ${TEMPERATURE_MAX}.` };
  }
  if (max_steps !== null && (!Number.isInteger(max_steps) || max_steps < 1 || max_steps > MAX_STEPS_MAX)) {
    return { field: "max_steps", message: `Max steps must be a whole number from 1 to ${MAX_STEPS_MAX.toLocaleString("en")}.` };
  }
  if (max_output_tokens !== null && (!Number.isInteger(max_output_tokens) || max_output_tokens < MAX_OUTPUT_TOKENS_MIN
    || max_output_tokens > MAX_OUTPUT_TOKENS_MAX)) {
    return {
      field: "max_output_tokens",
      message: `Max output tokens must be a whole number from ${MAX_OUTPUT_TOKENS_MIN} to ${MAX_OUTPUT_TOKENS_MAX.toLocaleString("en")}.`,
    };
  }
  if (max_run_tokens !== null && (!Number.isInteger(max_run_tokens) || max_run_tokens < MAX_RUN_TOKENS_MIN
    || max_run_tokens > MAX_RUN_TOKENS_MAX)) {
    return {
      field: "max_run_tokens",
      message: `Tokens per run must be a whole number from ${MAX_RUN_TOKENS_MIN.toLocaleString("en")} to ${MAX_RUN_TOKENS_MAX.toLocaleString("en")}.`,
    };
  }
  if (max_run_usd !== null && (max_run_usd <= 0 || max_run_usd > MAX_RUN_USD_MAX)) {
    return { field: "max_run_usd", message: `Cost per run must be more than $0 and at most $${MAX_RUN_USD_MAX.toLocaleString("en")}.` };
  }
  if (starter_prompts.length > STARTER_PROMPTS_MAX) {
    return { field: "starter_prompts", message: `At most ${STARTER_PROMPTS_MAX} starter prompts.` };
  }
  if (starter_prompts.some((prompt) => prompt.length > STARTER_PROMPT_MAX || /[\r\n]/.test(prompt))) {
    return { field: "starter_prompts", message: `Each starter prompt is one line of at most ${STARTER_PROMPT_MAX} characters.` };
  }
  return null;
}

/** A number field: empty = the server's default (null); anything else must be a number. */
export function parseSettingNumber(raw: string): { value: number | null; valid: boolean } {
  const text = raw.trim();
  if (!text) return { value: null, valid: true };
  const value = Number(text);
  return Number.isFinite(value) ? { value, valid: true } : { value: null, valid: false };
}

/** Claude models take no temperature (the API rejects it): effort sets how hard they think. */
export function isClaudeModel(provider: string, model: string): boolean {
  return provider === "anthropic" || /claude/i.test(model);
}

export type ToolChoice = "default" | "allow" | "deny";

export function toolChoice(settings: Pick<AgentSettings, "tools_allow" | "tools_deny">, tool: string): ToolChoice {
  if (settings.tools_deny.includes(tool)) return "deny";
  if (settings.tools_allow.includes(tool)) return "allow";
  return "default";
}

/** One click on a tool: default → only these (allow) → never (deny) → default. */
export function cycleTool<T extends Pick<AgentSettings, "tools_allow" | "tools_deny">>(settings: T, tool: string): T {
  const without = (list: string[]) => list.filter((item) => item !== tool);
  const next = { ...settings, tools_allow: without(settings.tools_allow), tools_deny: without(settings.tools_deny) };
  const choice = toolChoice(settings, tool);
  if (choice === "default") next.tools_allow = [...next.tools_allow, tool];
  else if (choice === "allow") next.tools_deny = [...next.tools_deny, tool];
  return next;
}

/** The tools an agent may use: the server's list after allow/deny, else its whole tool table (older servers). */
export function agentTools(agent: { tools?: unknown; effective_tools?: unknown }): string[] {
  const effective = strings(agent.effective_tools);
  return effective.length || Array.isArray(agent.effective_tools) ? effective : strings(agent.tools);
}

/** Tools the builder can offer: every tool the person's agents have, plus any the settings name. */
export function agentToolCatalog(
  agents: { tools?: unknown; effective_tools?: unknown }[],
  settings?: Pick<AgentSettings, "tools_allow" | "tools_deny">,
): string[] {
  const all = new Set<string>();
  for (const agent of agents) for (const tool of [...strings(agent.tools), ...strings(agent.effective_tools)]) all.add(tool);
  for (const tool of [...(settings?.tools_allow ?? []), ...(settings?.tools_deny ?? [])]) all.add(tool);
  return [...all].sort((a, b) => a.localeCompare(b));
}

/**
 * Tools in groups a person can switch on or off, each with a plain sentence. A group is
 * saved as names (and `*` patterns, matched like the server's fnmatch) in the same
 * `tools_deny`/`tools_allow` lists: the server has no group of its own (D-0089). Tools in
 * no group (the harness's own, such as `read_result`) are only in "Choose single tools".
 */
export interface ToolGroup {
  id: string;
  title: string;
  sentence: string;
  tools: readonly string[];
}

export const TOOL_GROUPS: readonly ToolGroup[] = [
  {
    id: "web", title: "Search and read the web", sentence: "Looks things up and reads pages, without sending anything.",
    tools: ["web_search", "search_web", "web_browse", "browse_url", "navigate", "extract_content", "take_screenshot", "http_get",
      "shahid_read", "arxiv_search", "fact_check", "synthesize_sources", "hf_repos", "hf_files", "hf_preview"],
  },
  {
    id: "send", title: "Send and submit", sentence: "Sends requests, fills in forms, posts notices and opens pull requests for you.",
    tools: ["http_post", "fill_form", "click_element", "shahid_submit", "send_webhook", "send_notification", "workspace_pull_request"],
  },
  {
    id: "files", title: "Read and change files", sentence: "Reads and edits the files of your project.",
    tools: ["read_file", "list_files", "write_file", "workspace_read", "workspace_edit", "workspace_write", "workspace_glob",
      "workspace_grep", "workspace_lsp", "workspace_impact", "workspace_docs_check", "hf_import"],
  },
  {
    id: "code", title: "Run code and commands", sentence: "Runs programs, tests and shell commands in your own sandbox.",
    tools: ["bash", "python_exec", "workspace_run", "workspace_verify", "workspace_sandbox", "run_tests", "lint_code",
      "install_package", "git_operation"],
  },
  {
    id: "memory", title: "Remember", sentence: "Recalls what you told it before and keeps your decisions.",
    tools: ["recall_memory", "query_knowledge", "record_decision"],
  },
  {
    id: "helpers", title: "Helper agents", sentence: "Hands parts of a task to helper agents, and may make a new agent.",
    tools: ["subtask", "delegate_task", "create_agent"],
  },
  {
    id: "skills", title: "Skills", sentence: "Uses your skills, and may save a new one when learning skills is on.",
    tools: ["activate_skill", "read_skill_file", "skill_write"],
  },
  {
    id: "calendar", title: "Calendar, to-dos and email", sentence: "Reads your calendar and mail; adds an event or a to-do only after you say yes.",
    tools: ["calendar_*", "todo_add", "check_email"],
  },
  {
    id: "apps", title: "Connected apps", sentence: "Uses the apps you connected, such as GitHub or Google Drive.",
    tools: ["mcp__*"],
  },
];

const globCache = new Map<string, RegExp>();
/** fnmatchcase over the names the server accepts (letters, digits, _ - . and the wildcards * ?). */
function globMatch(name: string, pattern: string): boolean {
  let regex = globCache.get(pattern);
  if (!regex) {
    const body = Array.from(pattern, (char) => (char === "*" ? ".*" : char === "?" ? "." : char.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))).join("");
    regex = new RegExp(`^${body}$`);
    globCache.set(pattern, regex);
  }
  return regex.test(name);
}

const matchesAny = (name: string, patterns: readonly string[]) => patterns.some((pattern) => globMatch(name, pattern));

/** The group a tool belongs to (the first that names it), if any. */
export function toolGroupOf(tool: string): ToolGroup | undefined {
  return TOOL_GROUPS.find((group) => matchesAny(tool, group.tools));
}

export type ToolGroupState = "on" | "off" | "some";

/** A connector's tools (`mcp__<server>__…`) are chosen by the agent's `connectors`, never by `tools_allow`. */
const isConnectorTool = (name: string) => name.startsWith("mcp__");

/** Whether the group's tools (those in `catalog`) are usable, as the server's `tool_allowed` reads them. */
export function toolGroupState(
  settings: Pick<AgentSettings, "tools_allow" | "tools_deny"> & { connectors?: readonly string[] },
  group: ToolGroup, catalog: readonly string[],
): ToolGroupState {
  const { tools_allow: allow, tools_deny: deny } = settings;
  const connectors = settings.connectors ?? [];
  if (group.tools.every((name) => deny.includes(name))) return "off";
  const usable = (tool: string) => {
    if (matchesAny(tool, deny)) return false;
    // With connectors chosen, only theirs; with none, every connector of the person's (D-0093).
    if (isConnectorTool(tool)) return !connectors.length || connectors.includes(tool.slice(5).split("__")[0] ?? "");
    return !allow.length || matchesAny(tool, allow);
  };
  const members = catalog.filter((tool) => matchesAny(tool, group.tools));
  if (!members.length) {
    if (allow.length && group.id !== "apps" && !group.tools.some((name) => allow.includes(name))) return "off";
    return deny.some((entry) => matchesAny(entry, group.tools)) ? "some" : "on";
  }
  const count = members.filter(usable).length;
  return count === members.length ? "on" : count === 0 ? "off" : "some";
}

/** Switch a whole group on or off: its names replace any single tools of it in the lists. */
export function setToolGroup<T extends Pick<AgentSettings, "tools_allow" | "tools_deny">>(settings: T, group: ToolGroup, on: boolean): T {
  const ofGroup = (entry: string) => group.tools.includes(entry) || matchesAny(entry, group.tools);
  const deny = settings.tools_deny.filter((entry) => !ofGroup(entry));
  let allow = settings.tools_allow;
  if (on) {
    // With an "only these" list the group must be in it; with none, every tool is already allowed.
    // Connector tools never go in it: the agent's `connectors` choose them, and a wildcard here
    // once reached past that choice (D-0093).
    const listed = group.tools.filter((name) => !isConnectorTool(name));
    if (allow.length && listed.length) allow = [...new Set([...allow.filter((entry) => !ofGroup(entry)), ...listed])];
  } else {
    // Denial wins on the server, so an "only these" list is left as it is.
    deny.push(...group.tools);
  }
  return { ...settings, tools_allow: allow, tools_deny: [...new Set(deny)] };
}

/** Toggle one item in a list setting (connectors, skills). */
export const toggled = (list: string[], item: string): string[] =>
  list.includes(item) ? list.filter((entry) => entry !== item) : [...list, item];

/** The agent's starter prompts, for a new chat. */
export function agentStarterPrompts(agent: { settings?: unknown } | null | undefined): string[] {
  return agent ? agentSettingsFrom(agent.settings).starter_prompts : [];
}

export const AGENT_EXPORT_FORMAT = "mizan-agent/1";

/** A file name for an exported agent: `<name>.mizan-agent.json`. */
export function agentExportFilename(name: string): string {
  const cleaned = Array.from(name.normalize("NFKC"))
    .map((char) => (char.charCodeAt(0) < 32 || '\\/:*?"<>|'.includes(char) ? " " : char))
    .join("");
  const safe = cleaned.replace(/\s+/g, " ").trim().slice(0, 80) || "agent";
  return `${safe}.mizan-agent.json`;
}

/** Read an exported agent file; throws a message for the person when it is not one. */
export function parseAgentImport(text: string): { format: string; agent: Record<string, unknown> } {
  let data: unknown;
  try {
    data = JSON.parse(text);
  } catch {
    throw new Error("This file is not JSON. Choose a .mizan-agent.json file exported from MIZAN.");
  }
  if (!object(data) || data.format !== AGENT_EXPORT_FORMAT || !object(data.agent)) {
    throw new Error(`This is not a MIZAN agent file (expected format "${AGENT_EXPORT_FORMAT}").`);
  }
  if (typeof data.agent.name !== "string" || !data.agent.name.trim()) throw new Error("The agent in this file has no name.");
  return { format: AGENT_EXPORT_FORMAT, agent: data.agent };
}

/** Bind an editor/read operation to the account that started it. The epoch
 * also invalidates work if a user switches away and back to the same token. */
export function agentSettingsScope(readToken: () => string | null, readEpoch: () => number): () => boolean {
  const token = readToken();
  const epoch = readEpoch();
  return () => !!token && readToken() === token && readEpoch() === epoch;
}

// These canonical creation types are accepted by AgentCreate and the agent
// factory. There is no runtime type-catalog endpoint; edit displays the actual
// stored role, including aliases and roles absent from this creation menu.
export const AGENT_CREATION_TYPES = [
  { id: "super", label: "Khalifah / General Agent" },
  { id: "general", label: "General Purpose" },
  { id: "browser", label: "Browser / Web Research" },
  { id: "research", label: "Deep Research" },
  { id: "code", label: "Code Generation" },
  { id: "communication", label: "Communication" },
];

export function agentFormData(agent?: AgentSettingsSource | null): AgentFormData {
  return {
    name: agent?.name ?? "", type: agent?.role ?? "general",
    // A new agent uses MIZAN's default model until a model is chosen.
    followDefault: agent ? agent.follows_default === true : true,
    model: agent?.model ?? "", provider: agent?.provider ?? "",
    system_prompt: agent?.system_prompt ?? "",
    settings: agentSettingsFrom(agent?.settings),
    shared: agent?.shared === true,
  };
}

function object(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

export interface AgentCatalogSource {
  provider: string;
  display: string;
  configured: boolean;
  defaultModel: string;
}

export function agentCatalogSource(value: unknown, currentProvider = ""): AgentCatalogSource | null {
  if (!object(value) || !Array.isArray(value.providers)) return null;
  const name = currentProvider || (typeof value.active === "string" ? value.active : "");
  const provider = value.providers.find((entry) => object(entry) && entry.name === name);
  if (!object(provider) || !name) return null;
  return {
    provider: name,
    display: typeof provider.display === "string" ? provider.display : name,
    configured: provider.configured === true,
    // Only the active runtime default is authoritative. Per-provider defaults
    // can be examples; never silently select either one in the form.
    defaultModel: value.active === name && provider.configured === true && typeof value.default_model === "string"
      ? value.default_model : "",
  };
}

export function agentCatalogSources(value: unknown): AgentCatalogSource[] {
  if (!object(value) || !Array.isArray(value.providers)) return [];
  return value.providers.flatMap((provider) => {
    const source = object(provider) && typeof provider.name === "string" ? agentCatalogSource(value, provider.name) : null;
    return source ? [source] : [];
  });
}

export const agentModelValue = (provider: string, model: string): string => model ? JSON.stringify([provider, model]) : "";

export function agentModelOptions(options: {
  currentModel: string;
  currentProvider: string;
  selectedModel: string;
  selectedProvider: string;
  catalogProvider: string;
  defaultModel?: string;
  models: ProviderModel[];
}): { id: string; provider: string; value: string; label: string }[] {
  const models = new Map<string, { id: string; provider: string; value: string; label: string }>();
  const add = (provider: string, model: string, label: string) => {
    const value = agentModelValue(provider, model);
    if (model && !models.has(value)) models.set(value, { id: model, provider, value, label });
  };
  // Models are listed by name; an id is shown only for a model the catalog gives no name.
  const names = new Map(options.models.map((model) => [model.id, model.name?.trim() || model.id]));
  const nameOf = (provider: string, model: string) => (provider === options.catalogProvider && names.get(model)) || model;
  add(options.currentProvider, options.currentModel, `${nameOf(options.currentProvider, options.currentModel)} (current)`);
  add(options.selectedProvider, options.selectedModel, `${nameOf(options.selectedProvider, options.selectedModel)} (selected)`);
  add(options.catalogProvider, options.defaultModel ?? "", nameOf(options.catalogProvider, options.defaultModel ?? ""));
  for (const model of options.models) add(options.catalogProvider, model.id, nameOf(options.catalogProvider, model.id));
  return [...models.values()];
}

export async function loadAgentModels(
  get: ApiClient["get"], provider: string, search = "", offset = 0,
): Promise<{ models: ProviderModel[]; total: number }> {
  const query = new URLSearchParams({ limit: "50", offset: String(offset) });
  if (search) query.set("search", search);
  const data = await get(`/providers/${encodeURIComponent(provider)}/models?${query}`);
  if (!Array.isArray(data.models)) throw new Error("The model catalog is unavailable.");
  const models = data.models.filter((model): model is ProviderModel => object(model) &&
    typeof model.id === "string" && model.id.length > 0);
  return { models, total: typeof data.total === "number" && Number.isFinite(data.total) && data.total >= 0
    ? data.total : models.length };
}

export function agentProfileChanges(agent: AgentSettingsSource, data: AgentFormData): Record<string, unknown> {
  const changes: Record<string, unknown> = {};
  if (data.name !== agent.name) changes.name = data.name;
  if (data.system_prompt !== (agent.system_prompt ?? "")) changes.system_prompt = data.system_prompt;
  const settings = agentSettingsChanges(agentSettingsFrom(agent.settings), data.settings);
  if (Object.keys(settings).length) changes.settings = settings;
  return changes;
}

export function agentModelChange(agent: AgentSettingsSource, data: AgentFormData): { provider: string; model: string } | null {
  if (data.followDefault) return null;
  // A follower pinned to the model it already uses is still a change: it stops following.
  const pinned = agent.follows_default !== true;
  if (pinned && data.model === (agent.model ?? "") && data.provider === (agent.provider ?? "")) return null;
  if (!data.model || !data.provider) throw new Error("Choose a model from a configured provider before changing it.");
  return { provider: data.provider, model: data.model };
}

/** Only explicit model changes use the existing provider-aware endpoint; going back to MIZAN's default model is a DELETE. */
export async function saveAgentEdits(api: Pick<ApiClient, "put" | "post" | "del">, agent: AgentSettingsSource, data: AgentFormData, isCurrent: () => boolean): Promise<boolean> {
  if (!isCurrent()) return false;
  const problem = agentSettingsProblem(data.settings, agentSettingsFrom(agent.settings));
  if (problem) throw new Error(problem.message);
  const model = agentModelChange(agent, data);
  const unpin = data.followDefault && agent.follows_default !== true;
  const profile = agentProfileChanges(agent, data);
  let modelSaved = false;
  try {
    if (unpin) {
      await api.del(`/agents/${encodeURIComponent(agent.id)}/model`);
      modelSaved = true;
      if (!isCurrent()) return false;
    } else if (model) {
      await api.post(`/agents/${encodeURIComponent(agent.id)}/model`, model);
      modelSaved = true;
      if (!isCurrent()) return false;
    }
    if (Object.keys(profile).length) await api.put(`/agents/${encodeURIComponent(agent.id)}`, profile);
    return isCurrent();
  } catch (error) {
    if (!isCurrent()) return false;
    if (modelSaved) throw new Error(`The model changed, but the other agent changes were not saved. ${error instanceof Error ? error.message : "Try saving again."}`);
    throw error;
  }
}

export function agentCreatePayload(data: AgentFormData): Record<string, unknown> {
  if (!data.followDefault) {
    if (!data.model || !data.provider) throw new Error("Choose a model from a configured provider, or keep MIZAN's default model.");
    if (data.model.length > 200) throw new Error("Model IDs must be 200 characters or fewer.");
  }
  const problem = agentSettingsProblem(data.settings);
  if (problem) throw new Error(problem.message);
  return {
    name: data.name, type: data.type,
    ...(data.followDefault ? { follow_default: true } : { provider: data.provider, model: data.model }),
    system_prompt: data.system_prompt || undefined,
    // What the form shows is what is saved: every key, nulls meaning the server's default.
    settings: data.settings,
    // Always said: an admin's agent is shared unless this is false (others' never are).
    shared: data.shared,
  };
}
