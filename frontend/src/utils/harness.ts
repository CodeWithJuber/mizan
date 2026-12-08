/** Harness profiles per model and the harness A/B test, shaped for display and for
 * the requests that change them (docs/harness.md, docs/imtihan.md). */

export const CURRENT = "current";

export interface HarnessProfile {
  name: string;
  match: string;
  harness?: Record<string, boolean>;
  effort?: string | null;
  sandwich?: { plan?: string | null; verify?: string | null } | null;
  addendum?: string;
  tools_allow?: string[];
  tools_deny?: string[];
  /** SHA-256 of the profile's canonical JSON; the server adds it, never reads it. */
  digest?: string;
}

export interface ProfilesView {
  profiles: HarnessProfile[];
  readable: boolean;
  error: string | null;
  /** The harness toggles a profile may name, and the levels effort and sandwich take. */
  settings: string[];
  levels: string[];
  /** After a save that replaced an unreadable file: the name the server kept it under. */
  backup?: string | null;
}

export interface Choice {
  value: string;
  label: string;
}

/** What an A/B test may compare: today's harness, then each profile in the order runs try them. */
export function profileChoices(profiles: HarnessProfile[]): Choice[] {
  return [
    { value: CURRENT, label: "Current harness (the server's settings)" },
    ...profiles.map((profile) => ({ value: profile.name, label: `${profile.name} (${profile.match})` })),
  ];
}

export function shortDigest(digest: string | null | undefined): string {
  return digest ? digest.slice(0, 12) : "—";
}

// ── The profile editor ────────────────────────────────────────────────────

/** A toggle the profile leaves to the server's setting, or sets on or off. */
export type Toggle = "server" | "on" | "off";

export interface ProfileDraft {
  name: string;
  match: string;
  harness: Record<string, Toggle>;
  effort: string;
  plan: string;
  verify: string;
  addendum: string;
  toolsAllow: string;
  toolsDeny: string;
}

export function draftFrom(profile: HarnessProfile | undefined, settings: string[]): ProfileDraft {
  const harness: Record<string, Toggle> = {};
  for (const key of settings) {
    const value = profile?.harness?.[key];
    harness[key] = value === undefined ? "server" : value ? "on" : "off";
  }
  return {
    name: profile?.name ?? "",
    match: profile?.match ?? "",
    harness,
    effort: profile?.effort ?? "",
    plan: profile?.sandwich?.plan ?? "",
    verify: profile?.sandwich?.verify ?? "",
    addendum: profile?.addendum ?? "",
    toolsAllow: (profile?.tools_allow ?? []).join(", "),
    toolsDeny: (profile?.tools_deny ?? []).join(", "),
  };
}

/** Tool names written one per line or separated by commas. */
export function listWords(text: string): string[] {
  return text
    .split(/[,\n]/)
    .map((word) => word.trim())
    .filter(Boolean);
}

/** The profile a draft describes: only what it sets, so the rest stays the server's. */
export function profileFrom(draft: ProfileDraft): HarnessProfile {
  const harness: Record<string, boolean> = {};
  for (const [key, toggle] of Object.entries(draft.harness)) {
    if (toggle !== "server") harness[key] = toggle === "on";
  }
  const profile: HarnessProfile = {
    name: draft.name.trim(),
    match: draft.match.trim(),
    harness,
    addendum: draft.addendum.trim(),
    tools_allow: listWords(draft.toolsAllow),
    tools_deny: listWords(draft.toolsDeny),
  };
  if (draft.effort) profile.effort = draft.effort;
  if (draft.plan || draft.verify) {
    profile.sandwich = {
      ...(draft.plan ? { plan: draft.plan } : {}),
      ...(draft.verify ? { verify: draft.verify } : {}),
    };
  }
  return profile;
}

function withoutDigest(profile: HarnessProfile): HarnessProfile {
  const { digest: _digest, ...rest } = profile;
  return rest;
}

/** The list to send with one profile added (index null) or replaced; the server refuses digests. */
export function withProfile(list: HarnessProfile[], index: number | null, profile: HarnessProfile): HarnessProfile[] {
  const next = list.map(withoutDigest);
  if (index === null) next.push(withoutDigest(profile));
  else next[index] = withoutDigest(profile);
  return next;
}

export function withoutProfile(list: HarnessProfile[], index: number): HarnessProfile[] {
  return list.filter((_, at) => at !== index).map(withoutDigest);
}

/** The body of PUT /harness/profiles. `replace_unreadable` goes only when the person chose
 * to replace a file the server could not read; the server keeps that file as a backup. */
export function profilesBody(list: HarnessProfile[], options: { replaceUnreadable?: boolean } = {}) {
  const body: { profiles: HarnessProfile[]; replace_unreadable?: true } = { profiles: list.map(withoutDigest) };
  if (options.replaceUnreadable) body.replace_unreadable = true;
  return body;
}

/** The server's message when it refused to replace an unreadable file (409
 * `profiles_unreadable`); null for any other error. */
export function unreadableConflict(error: unknown): string | null {
  if (!error || typeof error !== "object") return null;
  const { status, detail } = error as { status?: unknown; detail?: unknown };
  if (status !== 409 || !detail || typeof detail !== "object") return null;
  const { code, message } = detail as { code?: unknown; message?: unknown };
  return code === "profiles_unreadable" && typeof message === "string" ? message : null;
}

export interface FieldErrors {
  /** The edited profile's errors by field (name, match, harness, effort, plan, verify, addendum, tools_allow, tools_deny). */
  fields: Record<string, string>;
  /** Errors of the whole list, or of another profile. */
  general: string[];
}

/** The server's validation errors (FastAPI's `detail` list), put on the edited profile's fields. */
export function fieldErrors(detail: unknown, index: number): FieldErrors {
  const found: FieldErrors = { fields: {}, general: [] };
  if (!Array.isArray(detail)) return found;
  for (const item of detail) {
    if (!item || typeof item !== "object") continue;
    const { loc, msg } = item as { loc?: unknown; msg?: unknown };
    if (typeof msg !== "string" || !Array.isArray(loc)) continue;
    const text = msg.replace(/^Value error, /, "");
    const path = loc.filter((part) => part !== "body");
    const at = path[1];
    if (path[0] !== "profiles" || typeof at !== "number") {
      found.general.push(text);
      continue;
    }
    const field = path[2] === "sandwich" && typeof path[3] === "string" ? path[3] : path[2];
    if (at !== index) {
      found.general.push(`Profile ${at + 1}${typeof field === "string" ? `, ${field}` : ""}: ${text}`);
    } else if (typeof field === "string") {
      found.fields[field] ??= text;
    } else {
      found.general.push(text);
    }
  }
  return found;
}

// ── The harness A/B test ──────────────────────────────────────────────────

export interface AbChoice {
  a: string;
  b: string;
  repeats: number;
  /** The frozen lite set; otherwise the blocks chosen on the AGI test page. */
  lite: boolean;
  blocks: string[];
}

export function abBody(choice: AbChoice): Record<string, unknown> {
  const body: Record<string, unknown> = { a: choice.a, b: choice.b, repeats: choice.repeats };
  if (!choice.lite) body.blocks = choice.blocks;
  return body;
}

export function estimatePath(choice: Pick<AbChoice, "repeats" | "lite" | "blocks">): string {
  const blocks = choice.lite ? "" : `&blocks=${encodeURIComponent(choice.blocks.join(","))}`;
  return `/imtihan/ab/estimate?repeats=${choice.repeats}${blocks}`;
}

export interface AbEstimate {
  tasks: number;
  repeats: number;
  lite: boolean;
  runs: number;
  cost_usd: number | null;
  model_calls: number | null;
  basis: string | null;
}

function plural(count: number, word: string): string {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

export function estimateText(estimate: AbEstimate): string {
  const runs =
    `${plural(estimate.tasks, "task")} × ${plural(estimate.repeats, "attempt")} × 2 profiles = ` +
    `${estimate.runs} MIZAN runs`;
  if (estimate.cost_usd == null) return `${runs}; no price yet: finish one AGI-test run to price them.`;
  const calls = estimate.model_calls == null ? "" : ` and ${estimate.model_calls} model calls`;
  return `${runs}; about $${estimate.cost_usd.toFixed(2)}${calls}, priced from ${estimate.basis ?? "the latest AGI-test run"}.`;
}

export interface AbDecision {
  decision: "B better" | "A better" | "no difference shown" | string;
  e_b: number;
  e_a: number;
  threshold: number;
  alpha: number;
}

export function formatE(value: number): string {
  if (value < 10) return value.toFixed(2);
  if (value < 100) return value.toFixed(1);
  if (value < 1e4) return String(Math.round(value));
  return value.toExponential(1);
}

export function decisionText(decided: AbDecision): string {
  const threshold = Number.isInteger(decided.threshold) ? String(decided.threshold) : formatE(decided.threshold);
  const needed = `${threshold} needed`;
  if (decided.decision === "B better") return `B did better: e = ${formatE(decided.e_b)} for B, ${needed}.`;
  if (decided.decision === "A better") return `A did better: e = ${formatE(decided.e_a)} for A, ${needed}.`;
  return `No difference shown: e = ${formatE(decided.e_b)} for B and ${formatE(decided.e_a)} for A, ${needed} for either.`;
}

export interface AbArm {
  profile: { name: string; digest: string | null };
  attempts: number;
  passed: number;
  rate: number | null;
  interval: [number, number];
  errors: number;
  pass_at_k: Record<string, number>;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number | null;
  model_calls: number;
}

function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

export function rateText(arm: Pick<AbArm, "rate" | "interval">): string {
  if (arm.rate == null) return "no attempts";
  const [low, high] = arm.interval;
  return `${percent(arm.rate)} (95% interval ${Math.round(low * 100)}–${percent(high)})`;
}

export function passAtText(passAtK: Record<string, number> | undefined): string {
  return Object.entries(passAtK ?? {})
    .sort(([a], [b]) => Number(a) - Number(b))
    .map(([k, value]) => `pass@${k} ${percent(value)}`)
    .join(" · ");
}
