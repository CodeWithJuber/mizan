/** Plain words for the things My knowledge shows. */
import type { KnowledgeUsage } from "./api";

export function scopeWords(scope: string, names: Record<string, string> = {}): string {
  if (scope === "me") return "Every chat";
  const [kind, id = ""] = scope.split(":");
  const name = names[scope];
  if (kind === "agent") return name ? `Agent ${name}` : "One agent";
  if (kind === "project") return name ? `Project ${name}` : "One project";
  return id || scope;
}

export function sizeWords(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function usageWords(usage: KnowledgeUsage): string {
  const mb = usage.bytes / (1024 * 1024);
  return `${usage.files} of ${usage.limits.files} files · ${mb.toFixed(1)} of ${usage.limits.mb} MB`;
}

export function whenWords(seconds: number | null | undefined): string {
  if (!seconds) return "";
  const date = new Date(seconds * 1000);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleDateString(undefined, { dateStyle: "medium" });
}
