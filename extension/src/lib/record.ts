/**
 * Record: the person shows MIZAN a task once in their own browser and it becomes a
 * draft skill (`POST /api/skills/recordings`). What is recorded is where they clicked,
 * which field they typed in and the keys they pressed; what they typed never is, and a
 * field becomes a named parameter MIZAN asks for when the skill runs.
 */

import { KEYS, type Key } from "./protocol";

export const MAX_STEPS = 40;
const URL_LIMIT = 1990;
const PARAMETER = /^[a-z][a-z0-9_]{0,39}$/;

export type RecordedStep =
  | { do: "goto"; url: string }
  | { do: "click"; selector: string; label: string }
  | { do: "fill"; selector: string; label: string; parameter: string }
  | { do: "press"; key: Key };

export interface Seen {
  kind: "click" | "fill" | "press";
  selector?: string;
  label?: string;
  key?: string;
}

/** A parameter name for a field from its label, unique within the recording. */
export function parameterFor(label: string, used: Set<string>): string {
  let base = label
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
  if (!base) base = "field";
  else if (!/^[a-z]/.test(base)) base = `field_${base}`;
  base = base.slice(0, 36).replace(/_+$/, "");
  let name = base;
  for (let n = 2; used.has(name); n++) name = `${base}_${n}`;
  used.add(name);
  return PARAMETER.test(name) ? name : "field";
}

export class Recording {
  steps: RecordedStep[] = [];
  full = false;
  private used = new Set<string>();

  /** Begin at the page the person is on (https only, as the server requires). */
  start(url: string): boolean {
    let parsed: URL;
    try {
      parsed = new URL(url);
    } catch {
      return false;
    }
    if (parsed.protocol !== "https:" || parsed.username || parsed.password || url.length > URL_LIMIT) {
      return false;
    }
    this.steps = [{ do: "goto", url }];
    return true;
  }

  /** One thing the person did; false when it cannot be recorded. */
  add(seen: Seen): boolean {
    if (!this.steps.length) return false;
    if (this.steps.length >= MAX_STEPS) {
      this.full = true;
      return false;
    }
    if (seen.kind === "press") {
      if (!KEYS.includes(seen.key as Key)) return false;
      this.steps.push({ do: "press", key: seen.key as Key });
      return true;
    }
    const selector = String(seen.selector ?? "");
    if (!selector || selector.length > 300) return false;
    const label = String(seen.label ?? "").trim().slice(0, 200) || selector.slice(0, 200);
    if (seen.kind === "click") {
      this.steps.push({ do: "click", selector, label });
      return true;
    }
    const last = this.steps[this.steps.length - 1];
    if (last?.do === "fill" && last.selector === selector) return true;
    this.steps.push({ do: "fill", selector, label, parameter: parameterFor(label, this.used) });
    return true;
  }

  body(deviceId: string, name: string): { device_id: string; name?: string; steps: RecordedStep[] } {
    const kept = name.trim().slice(0, 80);
    return { device_id: deviceId, ...(kept ? { name: kept } : {}), steps: this.steps };
  }
}
