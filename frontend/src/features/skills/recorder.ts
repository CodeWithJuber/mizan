/**
 * Skill Recorder (docs/skill-recorder.md): the draft shapes the server returns, the calls
 * that make, change, save and delete a draft, and the pure helpers the review screen uses
 * to show each step in plain words. A step's arguments name the inputs (`{month}`) and
 * earlier results ("the result of step 1"); text the model wrote is never shown.
 */
import { config } from "../../config";
import { authFetch } from "../../utils/authFetch";

export type Effect = "read" | "write" | "irreversible";

export interface SkillParameter {
  name: string;
  label: string;
  example: string;
  kind: string;
}

/** A parameter as the review screen edits it: `was` is its name before a rename. */
export type EditableParameter = SkillParameter & { was?: string };

export interface SkillStep {
  n: number;
  tool: string;
  arguments: unknown;
  effect: Effect;
  asks_first: boolean;
  /** False when a step's text was written for that run: the loop writes it afresh. */
  replayable: boolean;
}

export interface SkillDraft {
  id: string;
  name: string;
  description: string;
  when_to_use: string;
  source: { kind: "run" | "recording"; run?: string; chat?: string; device?: string };
  request: string;
  parameters: EditableParameter[];
  steps: SkillStep[];
  preview: { description: string; body: string };
  findings: { kind: string; excerpt: string }[];
  /** What the draft says about Arabic text MIZAN could not check against the Quran. */
  notes?: string[];
  created: number;
  updated: number;
}

export interface DraftPage {
  items: SkillDraft[];
  total: number;
  limit: number;
  offset: number;
}

export interface DraftChange {
  name?: string;
  description?: string;
  when_to_use?: string;
  parameters?: { name: string; rename?: string; label?: string; remove?: boolean }[];
  steps?: { n: number; asks_first?: boolean; remove?: boolean }[];
}

export interface Saved {
  name: string;
  digest: string;
  held: boolean;
}

const NAME = /^[a-z0-9](?:[a-z0-9]|-(?!-))*[a-z0-9]$|^[a-z0-9]$/;
const CASES: Record<string, string> = { lower: ", in lower case", upper: ", in capitals", title: ", capitalised" };

type Leaf = { $?: string; [key: string]: unknown };

const isLeaf = (value: unknown): value is Leaf =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** One argument as the review screen shows it (the server's SKILL.md says the same). */
export function shownArgument(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(shownArgument).join(", ")}]`;
  if (!isLeaf(value)) return JSON.stringify(value) ?? "";
  switch (value.$) {
    case "param":
      return `{${String(value.name)}${CASES[String(value.case ?? "")] ?? ""}}`;
    case "text": {
      const parts = Array.isArray(value.parts) ? value.parts : [];
      return JSON.stringify(parts.map((part) => (isLeaf(part) ? shownArgument(part) : String(part))).join(""));
    }
    case "result": {
      const path = (Array.isArray(value.path) ? value.path : [])
        .map((key) => (typeof key === "number" ? `[${key}]` : `.${String(key)}`))
        .join("")
        .replace(/^\./, "");
      return `(the result of step ${String(value.step)}${path ? `: ${path}` : ""})`;
    }
    case "held":
      return `(the requests step ${String(value.step)} held)`;
    case "written":
      return value.unchecked
        ? "(text MIZAN could not check against the Quran: written afresh each time)"
        : "(text written for that run: written afresh)";
    case "from_result":
      return `(taken from step ${String(value.step)}'s result)`;
    case "withheld":
      return "(withheld: it held an instruction aimed at the AI)";
    case "scripture":
      return "(Quran or hadith text: quoted from MIZAN's source each time)";
    case "secret":
      return "(a secret was here: asked for each time, never kept)";
    case "page":
      return `${JSON.stringify(value.value) ?? ""} (words on the page)`;
    case "literal":
      return JSON.stringify(value.value) ?? "";
    case undefined:
      return Object.entries(value)
        .map(([key, item]) => `${key} = ${shownArgument(item)}`)
        .join("; ");
    default:
      return "(unknown)";
  }
}

export function stepArguments(step: SkillStep): string {
  return shownArgument(step.arguments);
}

export function effectWords(effect: Effect): string {
  if (effect === "read") return "Reads";
  if (effect === "write") return "Changes a project file";
  return "Acts outside MIZAN";
}

/** Why the draft cannot be saved yet, or "" when it can. */
export function canSave(draft: SkillDraft): string {
  if (!NAME.test(draft.name) || draft.name.length > 64) {
    return "Name: use lowercase letters, digits and single hyphens (for example weekly-report).";
  }
  if (!draft.description.trim()) return "Add a description: one line saying what the skill does.";
  if (!draft.steps.length) return "A skill needs at least one step.";
  return "";
}

/** The PATCH body for what the person changed between `before` and `after`. */
export function changesFrom(before: SkillDraft, after: SkillDraft): DraftChange {
  const change: DraftChange = {};
  if (after.name !== before.name) change.name = after.name;
  if (after.description !== before.description) change.description = after.description;
  if (after.when_to_use !== before.when_to_use) change.when_to_use = after.when_to_use;
  const parameters: NonNullable<DraftChange["parameters"]> = [];
  for (const old of before.parameters) {
    const now = after.parameters.find((item) => (item.was ?? item.name) === old.name);
    if (!now) {
      parameters.push({ name: old.name, remove: true });
      continue;
    }
    const edit: NonNullable<DraftChange["parameters"]>[number] = { name: old.name };
    if (now.name !== old.name) edit.rename = now.name;
    if (now.label !== old.label) edit.label = now.label;
    if (edit.rename !== undefined || edit.label !== undefined) parameters.push(edit);
  }
  if (parameters.length) change.parameters = parameters;
  const steps: NonNullable<DraftChange["steps"]> = [];
  for (const old of before.steps) {
    const now = after.steps.find((item) => item.n === old.n);
    if (!now) steps.push({ n: old.n, remove: true });
    else if (now.asks_first !== old.asks_first) steps.push({ n: old.n, asks_first: now.asks_first });
  }
  if (steps.length) change.steps = steps;
  return change;
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await authFetch(`${config.API_URL}${path}`, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    // A refusal with a code carries its words under detail.message.
    const said = typeof body.detail === "string" ? body.detail : body.detail?.message;
    throw new Error(typeof said === "string" ? said : `Request failed (${response.status})`);
  }
  return body as T;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const createDraft = (runId: string) => call<SkillDraft>("/skills/drafts", json("POST", { run_id: runId }));
export const listDrafts = (limit: number, offset: number) =>
  call<DraftPage>(`/skills/drafts?limit=${limit}&offset=${offset}`);
export const getDraft = (id: string) => call<SkillDraft>(`/skills/drafts/${encodeURIComponent(id)}`);
export const changeDraft = (id: string, change: DraftChange) =>
  call<SkillDraft>(`/skills/drafts/${encodeURIComponent(id)}`, json("PATCH", change));
export const saveDraft = (id: string) =>
  call<Saved>(`/skills/drafts/${encodeURIComponent(id)}/save`, { method: "POST" });
export const deleteDraft = (id: string) =>
  call<{ deleted: boolean }>(`/skills/drafts/${encodeURIComponent(id)}`, { method: "DELETE" });
